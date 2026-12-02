"""CLI descriptors: Argument, SubParser, MetaSetting, docstring helpers.

Descriptors are class attributes of a Parser; ParserNode attaches them to
argparse at build time. Public names are re-exported from ``clak``.
"""

import argparse
import copy
import inspect
import logging
from argparse import SUPPRESS
from typing import TYPE_CHECKING, Any

from clak.common import CleandocProxy, deindent_docstring
from clak.core.help_render import HelpArg
from clak.core.nodes import query_cfg

if TYPE_CHECKING:
    from clak.core.parser import ParserNode

logger = logging.getLogger(__name__)


def _kwargs_for_add_argument(kwargs: dict, parser) -> dict:
    """Drop kwargs the resolved action class does not accept."""
    action = kwargs.get("action")
    if action is None:
        return kwargs
    action_cls = action
    if isinstance(action, str):
        getter = getattr(parser, "_registry_get", None)
        if getter is not None:
            action_cls = getter("action", action, action)
    if not isinstance(action_cls, type):
        return kwargs
    try:
        params = inspect.signature(action_cls.__init__).parameters
    except (TypeError, ValueError):
        return kwargs
    accepts_kwargs = any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
    )
    if "required" not in params and not accepts_kwargs:
        kwargs.pop("required", None)
    return kwargs


def _help_group_title_from_kwargs(key: str, kwargs: dict):
    """Pop help-section titles; at most one of argument_group / option_group."""
    argument_group_title = kwargs.pop("argument_group", None)
    option_group_title = kwargs.pop("option_group", None)
    if argument_group_title is not None and option_group_title is not None:
        raise ValueError(
            f"Argument {key!r} cannot set both argument_group and "
            f"option_group (got {argument_group_title!r} and "
            f"{option_group_title!r})"
        )
    if argument_group_title is not None:
        return argument_group_title
    return option_group_title


def _flag_for(dest: str) -> str:
    """Option string for a destination: ``-x`` when short, else ``--name``."""
    return f"-{dest}" if len(dest) <= 2 else f"--{dest}"


def _cached_group(parser, attr: str, key, factory):
    """Get or create the group stored under *key* in ``parser.<attr>``."""
    cache = getattr(parser, attr, None)
    if cache is None:
        cache = {}
        setattr(parser, attr, cache)
    if key not in cache:
        cache[key] = factory()
    return cache[key]


def _parser_add_target(parser, help_group_title, exclusive_key):
    """Parser, help group, or exclusive group that receives add_argument."""
    target = parser
    if help_group_title is not None:
        target = _cached_group(
            parser,
            "_clak_argument_groups",
            help_group_title,
            lambda: parser.add_argument_group(help_group_title),
        )
    if exclusive_key is not None:
        # Nest under the help section when present; key by (parent id, name)
        # so the same exclusive name can exist under different help titles.
        parent = target
        target = _cached_group(
            parser,
            "_clak_exclusive_groups",
            (id(parent), exclusive_key),
            parent.add_mutually_exclusive_group,
        )
    return target


class _Fn:
    """Keep the ``*args`` / ``**kwargs`` a descriptor was declared with."""

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs


class ArgParseItem(_Fn):
    """Base class for argument parser items.

    This class represents a generic argument parser item that can be added to an argument parser.
    It provides common functionality for handling destinations and building parameter dictionaries.

    Attributes:
        _destination (str): The destination name for the argument value
    """

    _destination: str | None = None

    @property
    def destination(self) -> str | None:
        """Get the destination name for this argument.

        Returns:
            str: The destination name, derived from the argument name if not explicitly set
            None: If no destination can be determined
        """
        return self._get_best_dest()

    @destination.setter
    def destination(self, value):
        self._destination = value

    def _get_best_dest(self) -> str | None:
        "Get the best destination name for this argument"
        if self._destination is not None:
            return self._destination

        # If no arguments, return None
        if not self.args:
            return None

        # Get first argument which should be the flag name
        arg = self.args[0]

        # Remove leading dashes and convert remaining dashes to underscores
        if arg.startswith("--"):
            key = arg[2:].replace("-", "_")
        elif arg.startswith("-"):
            # For short flags like -v, use the longer version if available
            if len(self.args) > 1 and self.args[1].startswith("--"):
                key = self.args[1][2:].replace("-", "_")
            else:
                key = arg[1:]
        else:
            key = arg.replace("-", "_")

        return key

    def build_params(self, dest: str) -> tuple[tuple, dict]:
        """Build parameter dictionary for argument parser.

        Args:
            dest (str): Destination name for the argument

        Returns:
            tuple: A tuple containing (args, kwargs) for argument parser

        Raises:
            ValueError: If no arguments are found
        """
        # Copy: descriptors are shared class attributes, never mutate them.
        kwargs = dict(self.kwargs)

        if len(self.args) > 0:
            if len(self.args) > 2:
                raise ValueError(
                    f"Too many arguments found for {self.__class__.__name__}: {self.args}"
                )

            args = self.args

            arg1 = args[0]
            if not arg1.startswith("-"):
                # Remove first position arg to avoid argparse error:
                # ValueError: dest supplied twice for positional argument
                kwargs["metavar"] = args[0]
                args = ()

        elif dest:
            args = (_flag_for(dest),)
        else:
            raise ValueError(
                f"No arguments found for {self.__class__.__name__}: {self.__dict__}"
            )

        # Update dest if forced
        if dest:
            kwargs["dest"] = dest

        return args, kwargs


# Developper objects


class Argument(ArgParseItem):
    """Represents an argument that can be added to an argument parser.

    Handles both positional arguments and optional flags, choosing the
    appropriate argparse form from the flag names. Optional helpers
    :class:`Arg` (positionals) and :class:`Opt` (flags) reject mixed names.

    Most keyword arguments are passed through to
    :meth:`argparse.ArgumentParser.add_argument`. Clak-only kwargs (stripped
    before argparse):

    - ``argument_group`` / ``option_group``: Optional title for a help section
      (``parser.add_argument_group``). Same title reuses one section; pick the
      name that matches what you are grouping. Do not set both on one Argument.
    - ``exclusive_group``: Shared key for argparse mutual exclusion
      (``add_mutually_exclusive_group``). Same key reuses one XOR set
      (``required=False``). May nest under a help section when a help-group
      kwarg is also set.
    - ``help_level``: ``"main"`` (default) or ``"advanced"``. Advanced flags are
      summarized in short ``--help`` and listed by ``--help-all``.
    - ``propagate``: Copy this flag onto descendant parsers (default True).
      Set False to keep it on this parser only.
    - ``api``: Placement in the HTTP API (see ``clak.comp.api``): ``None``
      (default rules), ``"path"``, ``"query"``, ``"body"``, or ``False`` (not
      part of the API). Stored on the argparse action as ``clak_api``.
    """

    def with_kwargs(self, **overrides) -> "Argument":
        """Return a shallow copy with ``overrides`` merged into ``kwargs``.

        Keeps ``args`` and the destination; the original is left untouched.
        """
        clone = copy.copy(self)
        clone.kwargs = {**self.kwargs, **overrides}
        return clone

    def propagates(self) -> bool:
        """True when this flag should be copied onto descendant parsers."""
        return bool(self.kwargs.get("propagate", True))

    def flag_strings(self, dest: str) -> tuple[str, ...]:
        """Option strings for a flag Argument, or empty if it is positional."""
        if dest.startswith("__"):
            return ()
        if self.args:
            if str(self.args[0]).startswith("-"):
                return tuple(str(name) for name in self.args)
            return ()
        if not dest:
            return ()
        return (_flag_for(dest),)

    def suppress_attach_overrides(self, extra: dict | None = None) -> dict:
        """Attach-time overrides so a copy does not overwrite an outer dest.

        Do not set required unless the source flag is required: some argparse
        actions reject the required= keyword.
        """
        overrides = {"default": argparse.SUPPRESS}
        if self.kwargs.get("required"):
            overrides["required"] = False
        if extra:
            overrides.update(extra)
        return overrides

    def attach_arg_to_parser(
        self,
        key: str,
        config: "ParserNode",
        attach_overrides: dict | None = None,
    ) -> argparse.Action:
        """Create and add an argument to the parser.

        Args:
            key (str): The argument key/name
            config (ParserNode): The parser configuration object
            attach_overrides (dict): Kwargs applied only to this attach
                (not stored on the shared Argument descriptor).

        Returns:
            argparse.Action: The created argument parser action
        """
        parser = config.parser
        args, kwargs = self.build_params(key)
        if attach_overrides:
            kwargs.update(attach_overrides)
        help_group_title = _help_group_title_from_kwargs(key, kwargs)
        exclusive_key = kwargs.pop("exclusive_group", None)
        kwargs.pop("propagate", None)
        api = kwargs.pop("api", None)
        advanced = kwargs.pop("help_level", "main") == "advanced"

        # Create argument
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "Create new argument %s.%s: %s",
                config.get_fname(attr="key"),
                key,
                self.kwargs,
            )

        target = _parser_add_target(parser, help_group_title, exclusive_key)
        action = target.add_argument(*args, **_kwargs_for_add_argument(kwargs, parser))
        action.clak_api = api
        help_args = getattr(config, "help_args", None)
        if help_args is not None:
            help_args.append(
                HelpArg.from_action(
                    action,
                    group=help_group_title,
                    advanced=advanced,
                    exclusive=(
                        None
                        if exclusive_key is None
                        else (help_group_title, exclusive_key)
                    ),
                )
            )
        return action


def _check_arg_opt_names(args, expect_option: bool, cls_name: str) -> None:
    """Reject mixed positional names and option flags on Arg/Opt."""
    if not expect_option and not args:
        raise ValueError(
            f"{cls_name}() requires a positional name. "
            "Use Opt() or Argument() for dest-derived flags."
        )
    for arg in args:
        is_flag = str(arg).startswith("-")
        if expect_option and not is_flag:
            raise ValueError(
                f"{cls_name}() is for option flags, got positional {arg!r}. "
                "Use Arg() or Argument() for positionals."
            )
        if not expect_option and is_flag:
            raise ValueError(
                f"{cls_name}() is for positional arguments, got option flag "
                f"{arg!r}. Use Opt() or Argument() for flags."
            )


class Arg(Argument):
    """Optional sugar for a positional argument.

    Same ``*args`` / ``**kwargs`` as :class:`Argument`, but at least one
    positional name is required (no leading ``-``). Empty ``Arg()`` is
    rejected; dest-derived flags belong on ``Opt`` / ``Argument``.
    ``Argument`` still accepts both positionals and flags.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _check_arg_opt_names(self.args, expect_option=False, cls_name="Arg")


class Opt(Argument):
    """Optional sugar for an option flag.

    Same ``*args`` / ``**kwargs`` as :class:`Argument`. When names are
    given, every name must start with ``-`` / ``--``. Empty ``Opt()`` is
    allowed: the attribute name becomes a dest-derived flag (``--attr``
    or ``-x``). ``Argument`` still accepts both positionals and flags.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _check_arg_opt_names(self.args, expect_option=True, cls_name="Opt")


class SubParser(ArgParseItem):
    """Represents a subcommand parser that can be added to a parent parser.

    This class handles creation of nested command structures, allowing for hierarchical
    command-line interfaces via argparse ``add_subparsers``.

    Most keyword arguments are passed through to
    :meth:`argparse._SubParsersAction.add_parser`. Clak-only kwargs (stripped
    before argparse):

    - ``command_group``: Optional key for a subcommand help section. Pair with
      ``Meta.command_groups`` on the parent Parser. Formatter metadata only;
      not a second ``add_subparsers``. Commands with no key stay under
      leftover ``subcommands:``.
    """

    def __init__(self, cls, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cls = cls

    def attach_sub_to_parser(self, key: str, config: "ParserNode") -> "ParserNode":
        """Create a subcommand parser for this command.

        Creates a new subparser for the command and configures it with the appropriate
        help text and options. Validates that the command name is valid.

        Args:
            key (str): Name of the subcommand
            config (ParserNode): Parent parser configuration object

        Raises:
            ValueError: If command name contains spaces

        Returns:
            ParserNode: The created child parser instance
        """

        if " " in key:
            raise ValueError(
                f"Command name '{key}' contains spaces. Command names must not contain spaces."
            )

        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "Create new subparser %s.%s",
                config.get_fname(attr="key"),
                key,
            )

        # Fetch help from class
        parser_help = self.kwargs.get(
            "help",
            query_cfg(self.cls, "help_description", default=self.cls.__doc__),
        )
        parser_help_enabled = self.kwargs.get(
            "help_flags",
            query_cfg(self.cls, "help_flags", default=True),
        )

        # Create a new subparser for this command (flat structure)
        parser_help = prepare_docstring(
            first_doc_line(parser_help), variables={"key": key, "self": config}
        )
        parser_kwargs = dict(self.kwargs)
        # Clak-only kwarg (read above): argparse.ArgumentParser rejects it.
        parser_kwargs.pop("help_flags", None)
        parser_kwargs.update(
            {
                "add_help": False,  # help flags are installed by the child ParserNode
                "exit_on_error": False,
                "help": parser_help,
            }
        )
        command_group = parser_kwargs.pop("command_group", None)

        # Create parser
        subparser = config.subparsers.add_parser(
            key,
            **parser_kwargs,
        )

        # Create an instance of the command class with the subparser
        child = self.cls(
            parent=config, parser=subparser, key=key, add_help=parser_help_enabled
        )
        child.command_group = command_group
        child.command_help = parser_help

        # Reconfigure subparser
        child_usage, child_desc, child_epilog = child.help_texts(
            {"key": key, "self": child}, first_line=True
        )
        subparser.usage = child_usage
        subparser.description = child_desc
        subparser.epilog = child_epilog

        return child


def first_doc_line(text: str | None) -> str:
    """Get the first non-empty line from a text string.

    Args:
        text: The text to extract the first line from (None treated as empty)

    Returns:
        str: The first non-empty line, or empty string if no non-empty lines found

    Raises:
        ValueError: If first non-empty line starts with spaces
    """
    if not text:
        return ""
    lines = text.split("\n")
    for line in lines:
        if line.strip():
            if line.startswith(" "):
                raise ValueError(
                    f"First line of docstring should not start with spaces: {line}"
                )
            return line
    return ""


def prepare_docstring(
    text: str | None, variables: dict[str, Any] | None = None, reindent: str = ""
) -> str | None:
    """Prepare a docstring by deindenting and formatting with variables.

    Args:
        text (str): The docstring text to prepare
        variables (dict, optional): Variables to format into the docstring;
            ``self`` is wrapped so ``{self.__doc__}`` is version-stable
        reindent (str, optional): String to use for reindenting

    Returns:
        str: The prepared docstring, or None/SUPPRESS if input was None/SUPPRESS

    Raises:
        KeyError: If formatting fails due to missing variables
        TypeError: If variables arg is not a dict
    """

    variables = dict(variables or {})
    if variables.get("self") is not None:
        variables["self"] = CleandocProxy(variables["self"])

    if text is None:
        return None
    if text == SUPPRESS:
        return SUPPRESS

    text = deindent_docstring(text, reindent=reindent)
    try:
        text = text.format(**variables)
    except KeyError as err:
        logger.exception(
            "Error formatting docstring: %s; variables=%s; text=%s",
            err,
            variables,
            text,
        )
        raise

    return text


class MetaSetting(_Fn):
    "A setting that is used to configure a node"
