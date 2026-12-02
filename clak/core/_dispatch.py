"""Parse, dispatch, and execute for ParserNode."""

import argparse
import logging
import shlex
import sys
import traceback
from typing import Any

from clak import exception
from clak.core.argp import format_argument_error
from clak.core.context import ClakContext, CliArgs
from clak.runtime.runtime import detect_runtime
from clak.runtime.settings import ClakSettings, apply_debug_logging

logger = logging.getLogger(__name__)

# Trace switch contract shared with LoggingOptMixin (``--trace``): dispatch
# reads the parsed dest, or sniffs the raw flag when parsing failed.
TRACE_DEST = "app_trace_mode"
TRACE_FLAG = "--trace"


class Dispatcher:
    """Argv parse, hook walk, and view render. Owned by a ParserNode."""

    def __init__(self, node):
        self.node = node
        self.ctx = None

    def parse_args(
        self, args: str | list[str] | dict[str, Any] | None = None
    ) -> argparse.Namespace | dict[str, Any]:
        """Parse command line arguments.

        Args:
            args: Arguments to parse, can be:
                - None: Use sys.argv[1:]
                - str: Shell-style split via ``shlex.split``
                - list: Use directly
                - dict: Return as-is

        Returns:
            Namespace: Parsed argument namespace

        Raises:
            ValueError: If args is invalid type
        """
        parser = self.node.parser

        if args is None:
            args = sys.argv[1:]
        elif isinstance(args, str):
            args = shlex.split(args)
        elif isinstance(args, list):
            pass
        elif isinstance(args, dict):
            return args
        else:
            raise ValueError(f"Invalid args type: {type(args)}")

        return parser.parse_args(args)

    def dispatch(
        self,
        args: str | list[str] | dict[str, Any] | None = None,
        trace: bool = False,
        **_: Any,
    ) -> Any:
        """Main dispatch function for command execution.

        Args:
            args: Arguments to parse
            trace: Log the traceback of any error before handling it
            **_: Unused keyword arguments
        """
        apply_debug_logging()
        settings = ClakSettings.current()

        parsed, error = self._parse(args)
        if error is None:
            trace = bool(parsed.get(TRACE_DEST, trace)) or settings.debug
            try:
                return self._execute_and_render(parsed, settings)
            except (Exception, KeyboardInterrupt) as err:
                # KeyboardInterrupt is handled by clean_terminate (rc 130)
                error = err
        elif TRACE_FLAG in self._raw_argv(args):
            trace = True

        self._terminate(error, trace)
        return None  # unreachable: _terminate always exits

    @staticmethod
    def _raw_argv(args: Any) -> list:
        "Raw argv, used to sniff flags when parsing failed."
        return args if isinstance(args, list) else sys.argv[1:]

    def _parse(self, args: Any) -> tuple[dict[str, Any], BaseException | None]:
        "Parse *args* into a dict, or return the parse error."
        try:
            parsed = self.parse_args(args)
        except argparse.ArgumentError as err:
            return {}, exception.ClakParseError(
                format_argument_error(err),
                parser=getattr(err, "clak_parser", None),
            )
        except KeyboardInterrupt as err:
            return {}, err
        return (parsed if isinstance(parsed, dict) else parsed.__dict__), None

    def _execute_and_render(self, args: dict[str, Any], settings: ClakSettings) -> Any:
        "Run the command hierarchy, then render the result with the leaf's view."
        # Leaf command (may carry Meta.cli_view / view mixins on nested cmds)
        cli_leaf = args.get("__cli_self__", self.node)

        # Pipe breaks during print hit clean_terminate
        data = self.cli_execute(args=args, settings=settings)

        # A ClakView result or Meta.cli_view needs clak.views.base, so with
        # the module not loaded and no cli_view set, nothing can render: skip
        # the import (about 20 ms of prettytable/formatters on a plain command).
        if (
            "clak.views.base" not in sys.modules
            and cli_leaf.query_cfg_parents("cli_view", default=None) is None
        ):
            return data

        # Imported here: core does not depend on views at import time.
        from clak.views.base import render_result

        view_settings = self.ctx.view_settings if self.ctx is not None else {}
        render_result(data, cli_leaf, view_settings)
        return data

    def _terminate(self, error: BaseException, trace: bool) -> None:
        "Report *error* and exit; never returns."
        if trace:
            logger.error("".join(traceback.format_exception(error)))

        known_exceptions = self.node.query_cfg_parents("known_exceptions", default=[])
        self.node.clean_terminate(error, known_exceptions)

        # Not a known error: always show the traceback, then report a bug.
        if not trace:
            logger.error("".join(traceback.format_exception(error)))
        logger.critical(
            "Uncaught error %s; this may be a bug! Please report to the developer.",
            error.__class__.__name__,
        )
        logger.critical("Error: %s", error)
        sys.exit(1)

    def cli_execute(
        self,
        args: dict[str, Any] | None = None,
        settings: ClakSettings | None = None,
        plugins: dict[str, Any] | None = None,
    ) -> Any:
        """Execute the command with given arguments.

        Args:
            args: Arguments to parse
            settings: Process settings (defaults to ``ClakSettings.current()``)
            plugins: Initial ``ctx.plugins`` (copied), set before any hook runs

        Raises:
            ClakParseError: If argument parsing fails
            NotImplementedError: If command has no implementation
        """
        if not isinstance(args, dict):
            raise TypeError(
                f"cli_execute args must be a dict, got {type(args).__name__}"
            )

        node = self.node
        hook_list = {}

        cli_command_hier = [
            value
            for key, value in sorted(args.items())
            if key.startswith("__cli_cmd__")
        ]
        args = {
            key: value
            for key, value in args.items()
            if not key.startswith("__cli_cmd__")
        }

        cli_self = node
        if "__cli_self__" in args:
            cli_self = args.pop("__cli_self__")

        fn_group_name = "cli_group"
        fn_exec_name = "cli_run"
        name = node.name
        hierarchy = cli_self.get_hierarchy()
        node_count = len(hierarchy)

        logger.debug("Run instance %s", cli_self)

        if settings is None:
            settings = ClakSettings.current()

        narrow_width = node.query_cfg_parents("runtime_narrow_width", default=None)
        ctx = ClakContext(
            registry=node.registry,
            name=name,
            app_name=node.query_cfg_parents("app_name", default=name),
            app_proc_name=node.query_cfg_parents(
                "app_proc_name", default=node.proc_name
            ),
            cli_self=cli_self,
            cli_root=node,
            cli_depth=node_count,
            cli_commands=cli_command_hier,
            args=CliArgs(**args),
            runtime=detect_runtime(narrow_width=narrow_width),
            settings=settings,
            plugins=dict(plugins or {}),
        )
        self.ctx = ctx

        ret = None
        for idx, walk_node in enumerate(hierarchy):
            last_node = idx == (node_count - 1)

            logger.info("Processing node %d:%s.%s", idx, walk_node, fn_group_name)

            hook_list.update(walk_node._cli_hooks)

            ctx.cli_parent = hierarchy[idx - 1] if idx > 0 else None
            ctx.cli_parents = hierarchy[:idx]
            ctx.cli_children = dict(walk_node.children)
            ctx.cli_last = last_node
            ctx.cli_hooks = hook_list
            ctx.cli_index = idx
            ctx.cli_state = "run_hooks"

            for hook_name, hook_fn in hook_list.items():
                logger.info("Run hook %d:%s.%s", idx, walk_node, hook_name)
                hook_fn(walk_node, ctx)

            ctx.cli_state = "run_groups"

            group_fn = getattr(walk_node, fn_group_name, None)
            if group_fn is not None:
                logger.info(
                    "Group function execute: %d:%s.%s", idx, walk_node, fn_group_name
                )
                group_fn(ctx=ctx, **ctx.as_kwargs())

            ctx.cli_state = "run_exec"
            if last_node is True:
                run_fn = getattr(walk_node, fn_exec_name)

                logger.info(
                    "Run function execute: %d:%s.%s", idx, walk_node, fn_exec_name
                )
                if "ctx" in ctx.args.__dict__:
                    raise TypeError(
                        "Argument name 'ctx' is reserved for the execution "
                        f"context; rename it in {walk_node}"
                    )
                ret = run_fn(ctx=ctx, **ctx.args.__dict__)

            ctx.cli_first = False

        return ret
