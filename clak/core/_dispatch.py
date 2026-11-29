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
            **_: Unused keyword arguments
        """
        node = self.node

        apply_debug_logging()
        settings = ClakSettings.current()

        error = None
        try:
            parsed = self.parse_args(args)
            args = parsed if isinstance(parsed, dict) else parsed.__dict__
        except argparse.ArgumentError as err:
            # Parsing failed: args dict is unavailable, so sniff raw argv
            raw = args if isinstance(args, list) else sys.argv[1:]
            if isinstance(raw, list) and TRACE_FLAG in raw:
                trace = True
            error = exception.ClakParseError(
                format_argument_error(err),
                parser=getattr(err, "clak_parser", None),
            )

        if not error:
            if not isinstance(args, dict):
                raise TypeError(
                    f"Parsed args must be a dict, got {type(args).__name__}"
                )

            # Check for trace mode
            if TRACE_DEST in args:
                trace = args[TRACE_DEST]
            if settings.debug:
                trace = True

            # Leaf command (may carry Meta.cli_view / view mixins on nested cmds)
            cli_leaf = args.get("__cli_self__", node)

            # Run app command + view render (pipe breaks during print hit clean_terminate)
            try:
                data = self.cli_execute(args=args, settings=settings)

                # Imported here: core does not depend on views at import time.
                from clak.views.base import render_result

                assert self.ctx is not None  # set by cli_execute
                render_result(data, cli_leaf, self.ctx.view_settings)

                return data

            except Exception as err:
                error = err
            except KeyboardInterrupt as err:
                if trace is True:
                    logger.error("".join(traceback.format_exception(err)))
                raise

        if trace is True:
            logger.error("".join(traceback.format_exception(error)))

        known_exceptions = node.query_cfg_parents("known_exceptions", default=[])
        node.clean_terminate(error, known_exceptions)

        if trace is False:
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
    ) -> Any:
        """Execute the command with given arguments.

        Args:
            args: Arguments to parse
            settings: Process settings (defaults to ``ClakSettings.current()``)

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
        )
        self.ctx = ctx

        ret = None
        for idx, walk_node in enumerate(hierarchy):
            last_node = idx == (node_count - 1)

            logger.info("Processing node %d:%s.%s", idx, walk_node, fn_group_name)

            hook_list.update(walk_node._cli_hooks)

            ctx.cli_parent = hierarchy[-2] if len(hierarchy) > 1 else None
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
