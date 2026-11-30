"""Clak-owned --help layout and coloring (not an argparse HelpFormatter).

Walks ParserNode / HelpArg records. Does not regex argparse output.
Color is on by default (``Meta.help_color``; the legacy
``Meta.help_formatter`` markers still select it) and follows ``NO_COLOR``, ``CLAK_COLORS``, ``CLAK_COLOR_BACKEND``, TTY stdout, and
whether Rich is importable; otherwise the plain layout is printed.
"""

from __future__ import annotations

import re
import sys
import textwrap
from argparse import OPTIONAL, SUPPRESS, ZERO_OR_MORE
from dataclasses import dataclass, field
from typing import Any, Callable

from clak._optional import optional
from clak.runtime.rich_style import make_rich_console, render_markup_text
from clak.runtime.runtime import terminal_size
from clak.runtime.settings import (
    color_backend_uses_rich,
    colors_enabled,
    stream_isatty,
)

HELP_SUBCOMMANDS_TOP = "top"
HELP_SUBCOMMANDS_ALL = "all"
HELP_SUBCOMMANDS_CHOICES = frozenset({HELP_SUBCOMMANDS_TOP, HELP_SUBCOMMANDS_ALL})
HELP_NESTED_INDENT = "  "
MAX_HELP_POSITION = 30


def strip_rst_literals(text: str | None) -> str:
    """Drop RST double-backticks from a Clak-owned help field."""
    if not text:
        return ""
    return text.replace("``", "")


@dataclass(frozen=True)
class HelpStrings:
    """Every fixed English string of a --help page (defaults = current text)."""

    usage: str = "usage:"
    positional: str = "positional arguments:"
    options: str = "options:"
    subcommands: str = "subcommands:"
    more_help: str = "more help:"
    help_short_flag: str = "show this help message and exit"
    help_split_short_flag: str = "show the short help and exit"
    help_split_full_flag: str = "show the full help, including all options, and exit"
    help_all_flag: str = "show all options, including output and parent options"
    help_all_row: str = "Show every option, all sections"


@dataclass
class HelpLayout:
    """Listing policy for subcommands on one ParserNode."""

    subcommands: str = HELP_SUBCOMMANDS_ALL
    hide_parent: bool = True
    command_groups: tuple = ()
    collapsed_groups: tuple = ()  # option groups summarized in short --help
    help_all_flag: str | None = None  # flag printing the full help
    help_split: bool = False  # -h short, --help full; no topic flags
    strings: HelpStrings = field(default_factory=HelpStrings)

    def __post_init__(self):
        if self.subcommands not in HELP_SUBCOMMANDS_CHOICES:
            raise ValueError(
                f"help_subcommands must be 'top' or 'all', got {self.subcommands!r}"
            )
        if not isinstance(self.hide_parent, bool):
            raise ValueError(
                f"help_hide_parent must be True or False, got {self.hide_parent!r}"
            )
        if not isinstance(self.command_groups, tuple):
            self.command_groups = tuple(self.command_groups or ())


@dataclass(frozen=True)
class _HelpWidths:
    """Column widths for one --help listing."""

    action_width: int
    help_position: int
    help_width: int


@dataclass
class HelpArg:
    """One attached argument, recorded at add_argument time."""

    dest: str
    option_strings: tuple
    help: str | None = None
    default: Any = None
    nargs: Any = None
    metavar: Any = None
    required: bool = False
    choices: Any = None
    group: str | None = None
    suppress: bool = False
    advanced: bool = False  # collapsed in short --help (help_level="advanced")
    exclusive: Any = None  # mutually exclusive set key (usage ``[a | b]``)
    help_flag: bool = False  # the -h / --help entry installed by ParserNode

    @classmethod
    def from_action(cls, action, group=None, advanced=False, exclusive=None) -> HelpArg:
        """Build a HelpArg from an argparse Action."""
        help_msg = action.help
        suppress = help_msg == SUPPRESS
        return cls(
            dest=action.dest,
            option_strings=tuple(action.option_strings or ()),
            help=None if suppress else help_msg,
            default=action.default,
            nargs=action.nargs,
            metavar=action.metavar,
            required=bool(getattr(action, "required", False)),
            choices=getattr(action, "choices", None),
            group=group,
            suppress=suppress,
            advanced=advanced,
            exclusive=exclusive,
        )

    def is_positional(self) -> bool:
        """True when this argument has no option strings."""
        return not self.option_strings

    def is_hidden(self) -> bool:
        """True when help is suppressed or dest is a private name."""
        return self.suppress or (self.dest or "").startswith("__")


@dataclass
class HelpLine:
    """One output line as typed parts (kind, text)."""

    parts: list[tuple[str, str]] = field(default_factory=list)

    def append(self, kind: str, text: str) -> None:
        """Append a typed part when text is non-empty."""
        if text:
            self.parts.append((kind, text))


@dataclass
class HelpDocument:
    """Structured help: lines of typed parts, rendered plain or styled."""

    lines: list[HelpLine] = field(default_factory=list)

    def to_plain(self) -> str:
        """Render lines as a string."""
        return "".join(
            "".join(text for _kind, text in line.parts) + "\n" for line in self.lines
        )

    def add(self, *parts: tuple[str, str]) -> None:
        """Append one line made of ``(kind, text)`` parts (none: blank line)."""
        line = HelpLine()
        for kind, text in parts:
            line.append(kind, text)
        self.lines.append(line)


class RecursiveHelpFormatter:
    """Value for ``Meta.help_formatter`` selecting the plain (no color) layout.

    Kept for compatibility: layout is produced by HelpRenderer and argparse
    never sees this class. Prefer ``Meta.help_color = False``.
    """


class RichRecursiveHelpFormatter(RecursiveHelpFormatter):
    """Value for ``Meta.help_formatter`` selecting Rich-colored help (default)."""


class HelpRenderer:
    """Build and render --help from a ParserNode."""

    def __init__(self, node, colorizer: Callable | None = None):
        self.node = node
        self.colorizer = colorizer

    def format_help(self, full: bool = False, topic: str | None = None) -> str:
        """Help text, colorized when a colorizer is set.

        Short by default (collapsed groups summarized); ``full`` lists all.
        """
        doc = self.build(full=full, topic=topic)
        if self.colorizer is not None:
            return self.colorizer(doc)
        return doc.to_plain()

    def build(self, full: bool = True, topic: str | None = None) -> HelpDocument:
        """Assemble the HelpDocument for this node."""
        layout = self.node.help_layout
        args = list(getattr(self.node, "help_args", None) or [])
        collapsed_titles = set(layout.collapsed_groups)
        hidden_items = self._hidden_items(args, collapsed_titles, full)
        if topic is not None:  # one group only: --help-<topic>
            hidden_items = []
        args = self._select_args(args, layout, full, topic)
        visible = [
            item
            for item in args
            if not item.is_hidden() and not any(item is h for h in hidden_items)
        ]
        sections = self._sections_for(visible, layout, topic)
        widths = self._widths_for(sections)

        doc = HelpDocument()
        self._usage_section(doc, visible, hidden_items)
        self._description_section(doc)
        for title, rows, kind in sections:
            if rows:
                doc.add(("group", title))
                for label, help_msg in rows:
                    _append_entry_lines(doc, label, help_msg, widths, name_kind=kind)
                doc.add()
        if hidden_items:
            self._more_help_section(doc, hidden_items, collapsed_titles)
        self._epilog_section(doc)

        # One newline per line is added by to_plain: drop trailing blanks.
        while doc.lines and not doc.lines[-1].parts:
            doc.lines.pop()
        return doc

    def _hidden_items(self, args, collapsed_titles, full: bool) -> list:
        """Args summarized under ``more help:`` (short help only)."""
        hidden = [item for item in args if _is_collapsible(item, collapsed_titles)]
        return [] if full else hidden

    def _select_args(self, args, layout: HelpLayout, full: bool, topic) -> list:
        """Add the ``--help-all`` row, or narrow to one topic group."""
        if topic is not None:
            return [item for item in args if item.group == topic]
        flag = layout.help_all_flag
        if flag and full and _has_collapsible(args, layout):
            n_flags = sum(1 for item in args if item.help_flag)
            args = list(args)
            args.insert(n_flags, _help_all_arg(flag, layout.strings))
        return args

    def _sections_for(self, visible, layout: HelpLayout, topic) -> list:
        """``(title, rows, kind)`` listing sections, in display order."""
        strings = layout.strings

        def arg_rows(items):
            return [(_format_invocation(item), _help_text_for(item)) for item in items]

        positionals = [i for i in visible if i.is_positional() and i.group is None]
        options = [i for i in visible if not i.is_positional() and i.group is None]
        groups: dict[str, list] = {}
        for item in visible:
            if item.group is not None:
                groups.setdefault(item.group, []).append(item)
        command_sections = []
        if topic is None:
            command_sections = [
                (title, _command_rows(members, layout))
                for title, members in _command_sections(self.node, layout)
            ]
        return [
            (strings.positional, arg_rows(positionals), "cmds"),
            *((title, rows, "cmds") for title, rows in command_sections),
            (strings.options, arg_rows(options), "args"),
            *(
                (f"{title}:", arg_rows(items), "args")
                for title, items in groups.items()
            ),
        ]

    def _widths_for(self, sections) -> _HelpWidths:
        labels = [label for _title, rows, _kind in sections for label, _help in rows]
        if self.node.children:
            labels.append("{" + ",".join(self.node.children) + "}")
        return _help_widths(max((len(label) for label in labels), default=0))

    def _usage_section(self, doc: HelpDocument, visible, hidden_items) -> None:
        head = self.node.help_layout.strings.usage
        usage = usage_text(self.node, visible, hidden_items)
        for raw in usage.rstrip("\n").splitlines() or [""]:
            if raw.startswith(head):
                doc.add(("group", head), ("plain", raw[len(head) :]))
            else:
                doc.add(("plain", raw))

    def _description_section(self, doc: HelpDocument) -> None:
        description = strip_rst_literals(self.node.parser.description).rstrip("\n")
        if description:
            desc_lines = description.splitlines()
            if desc_lines[0] != "":
                doc.add()
            for raw in desc_lines:
                doc.add(("markup", raw))
        doc.add()

    def _more_help_section(self, doc: HelpDocument, hidden_items, collapsed) -> None:
        layout = self.node.help_layout
        doc.add(("group", layout.strings.more_help))
        split = layout.help_split
        rows = _more_help_rows(
            hidden_items,
            set() if split else collapsed,
            None if split else layout.help_all_flag,
            layout.strings,
        )
        widths = _help_widths(max(len(label) for label, _ in rows))
        for label, help_msg in rows:
            _append_entry_lines(doc, label, help_msg, widths, name_kind="args")
        doc.add()

    def _epilog_section(self, doc: HelpDocument) -> None:
        epilog = strip_rst_literals(self.node.parser.epilog).rstrip("\n")
        for raw in epilog.splitlines() if epilog else ():
            doc.add(("markup", raw))


def _help_widths(max_label: int) -> _HelpWidths:
    indent = 2
    action_width = min(max_label + indent + 2, MAX_HELP_POSITION) - indent - 2
    if action_width < 1:
        action_width = max(max_label, 1)
    help_position = action_width + indent + 2
    return _HelpWidths(
        action_width=action_width,
        help_position=help_position,
        help_width=max(_help_width() - help_position, 11),
    )


def _term_width(floor: int) -> int:
    """Terminal width minus a 2-column margin, at least *floor*."""
    width, _height = terminal_size()
    return max(width - 2, floor)


def _help_width() -> int:
    return _term_width(40)


HELP_TOPIC_PREFIX = "--help-"


def topic_flag(title: str) -> str:
    """``--help-<slug>`` flag for an option group title."""
    slug = title.lower().removesuffix(" options").strip()
    slug = "".join(ch if ch.isalnum() else "-" for ch in slug).strip("-")
    return f"{HELP_TOPIC_PREFIX}{slug}"


def _is_collapsible(item: HelpArg, collapsed_titles) -> bool:
    """True when *item* is folded under ``more help:`` in short help."""
    return not item.is_hidden() and bool(
        item.advanced or item.group in collapsed_titles
    )


def _has_collapsible(args, layout: HelpLayout) -> bool:
    titles = set(layout.collapsed_groups)
    return any(_is_collapsible(item, titles) for item in args)


def _help_all_arg(flag: str, strings: HelpStrings) -> HelpArg:
    return HelpArg(
        dest="help_all",
        option_strings=(flag,),
        help=strings.help_all_flag,
        default=SUPPRESS,
        nargs=0,
    )


SUMMARY_NAMES = 4


def _more_help_rows(hidden_items, collapsed_titles, all_flag, strings) -> list:
    """``(flag, text)`` rows: one per collapsed group, then ``--help-all``."""
    groups: dict[str, list] = {}
    for item in hidden_items:
        groups.setdefault(item.group or "advanced", []).append(item)
    rows = []
    for title, items in groups.items():
        names = [
            next((o for o in i.option_strings if o.startswith("--")), None)
            or (i.option_strings[0] if i.option_strings else i.dest)
            for i in items
        ]
        shown = ", ".join(names[:SUMMARY_NAMES])
        more = ", ..." if len(names) > SUMMARY_NAMES else ""
        text = f"{title} ({len(names)}): {shown}{more}"
        flag = topic_flag(title) if title in collapsed_titles else None
        rows.append((flag or "", text))
    rows = [(flag, text) for flag, text in rows if flag] + [
        ("", text) for flag, text in rows if not flag
    ]
    if all_flag:
        rows.append((all_flag, strings.help_all_row))
    return rows


_USAGE_TOKEN = re.compile(r"\(.*?\)+(?=\s|$)|\[.*?\]+(?=\s|$)|\S+")


def _usage_width() -> int:
    return _term_width(11)


def _metavar(item: HelpArg, *, plain_positional=False, choices=True):
    """Placeholder for the value of *item* (a string, or a tuple if declared so).

    Explicit ``metavar``, else ``{a,b}`` for *choices*, else the upper-cased
    dest (kept as-is for a positional when *plain_positional*).
    """
    if item.metavar is not None:
        return item.metavar
    if choices and item.choices:
        return "{" + ",".join(str(choice) for choice in item.choices) + "}"
    dest = item.dest or ""
    return dest if plain_positional and not item.option_strings else dest.upper()


def _usage_args(item: HelpArg) -> str:
    """Metavar part of a usage token (argparse >= 3.9 wording)."""
    metavar = _metavar(item, plain_positional=True)
    parts = list(metavar) if isinstance(metavar, tuple) else None
    one = str(metavar) if parts is None else str(parts[0])
    nargs = item.nargs
    if nargs == OPTIONAL:
        return f"[{one}]"
    if nargs in (ZERO_OR_MORE, "*"):
        return f"[{one} ...]"
    if nargs == "+":
        return f"{one} [{one} ...]"
    if nargs == "...":
        return "..."
    if isinstance(nargs, int) and nargs > 1:
        if parts is not None:
            return " ".join(str(p) for p in parts)
        return " ".join([one] * nargs)
    return one


def _usage_part(item: HelpArg) -> str:
    """One argparse-style usage token for an argument."""
    if not item.option_strings:
        return _usage_args(item)
    flag = item.option_strings[0]
    if item.nargs == 0 and len(item.option_strings) == 2:
        pair = item.option_strings  # BooleanOptionalAction: --x / --no-x
        if flag.startswith("--") and pair[1] == "--no-" + flag[2:]:
            return f"[{flag} | {pair[1]}]"
    text = flag if item.nargs == 0 else f"{flag} {_usage_args(item)}"
    return text if item.required else f"[{text}]"


def _usage_parts(items) -> list:
    """Tokens for ``items``; mutually exclusive neighbours become ``[a | b]``."""
    parts: list = []
    done: set = set()
    for item in items:
        if item.exclusive is None:
            parts.append(_usage_part(item))
        elif item.exclusive not in done:
            done.add(item.exclusive)
            members = [i for i in items if i.exclusive == item.exclusive]
            if len(members) == 1:
                parts.append(_usage_part(item))
                continue
            inner = " | ".join(
                _usage_part(m).removeprefix("[").removesuffix("]") for m in members
            )
            parts.append(f"[{inner}]")
    return parts


def _wrap_usage(prog: str, opt_parts: list, pos_parts: list) -> str:
    """argparse-compatible wrapping of the usage tokens (after ``usage: ``)."""
    prefix = "usage: "
    text_width = _usage_width()
    flat = " ".join([prog, *opt_parts, *pos_parts])
    if len(prefix) + len(flat) <= text_width:
        return flat
    # Wrap on argparse's tokens: "[A [A ...]]" stays whole, "NAME ..." splits.
    opt_parts = _USAGE_TOKEN.findall(" ".join(opt_parts))
    pos_parts = _USAGE_TOKEN.findall(" ".join(pos_parts))

    def get_lines(parts, indent, lead=None):
        lines, line = [], []
        line_len = len(lead) - 1 if lead is not None else len(indent) - 1
        for part in parts:
            if line_len + 1 + len(part) > text_width and line:
                lines.append(indent + " ".join(line))
                line, line_len = [], len(indent) - 1
            line.append(part)
            line_len += len(part) + 1
        if line:
            lines.append(indent + " ".join(line))
        if lead is not None and lines:
            lines[0] = lines[0][len(indent) :]
        return lines

    if len(prefix) + len(prog) <= 0.75 * text_width:
        indent = " " * (len(prefix) + len(prog) + 1)
        if opt_parts:
            lines = get_lines([prog, *opt_parts], indent, prefix)
            lines.extend(get_lines(pos_parts, indent))
        elif pos_parts:
            lines = get_lines([prog, *pos_parts], indent, prefix)
        else:
            lines = [prog]
    else:
        indent = " " * len(prefix)
        lines = get_lines(opt_parts + pos_parts, indent)
        if len(lines) > 1:
            lines = get_lines(opt_parts, indent) + get_lines(pos_parts, indent)
        lines = [prog, *lines]
    return "\n".join(lines)


def usage_text(node, visible=None, hidden_items=()) -> str:
    """``usage:`` block owned by Clak (no argparse formatter involved).

    ``visible`` defaults to the node's visible arguments; ``hidden_items``
    adds one ``[GROUP]`` placeholder per collapsed group (short --help).
    """
    parser = node.parser
    head = node.help_layout.strings.usage
    custom = getattr(parser, "clak_usage", parser.usage)
    if custom is not None:
        return f"{head} {custom % {'prog': parser.prog}}\n"
    if visible is None:
        visible = [i for i in node.help_args if not i.is_hidden()]
    flags = [i for i in visible if i.option_strings]
    positionals = [i for i in visible if not i.option_strings]
    opt_parts = _usage_parts(flags)
    for item in hidden_items:
        label = f"[{(item.group or 'advanced').upper()}]"
        if label not in opt_parts:
            opt_parts.append(label)
    pos_parts = _usage_parts(positionals)
    if node.children:
        pos_parts.append("{" + ",".join(node.children) + "} ...")
    return f"{head} " + _wrap_usage(parser.prog, opt_parts, pos_parts) + "\n"


def _format_args(item: HelpArg) -> str:
    metavar = _metavar(item)
    if isinstance(metavar, tuple):
        metavar = " ".join(str(part) for part in metavar)
    nargs = item.nargs
    if nargs == OPTIONAL:
        return f"[{metavar}]"
    if nargs in (ZERO_OR_MORE, "*"):
        return f"[{metavar} [{metavar} ...]]"
    if nargs == "+":
        return f"{metavar} [{metavar} ...]"
    if nargs == "...":
        return "..."
    if isinstance(nargs, int) and nargs > 1:
        return " ".join([str(metavar)] * nargs)
    return str(metavar)


def _format_invocation(item: HelpArg) -> str:
    if not item.option_strings:
        metavar = _metavar(item, choices=False)
        if isinstance(metavar, tuple):
            return " ".join(str(part) for part in metavar)
        return str(metavar)
    if item.nargs == 0:
        return ", ".join(item.option_strings)
    args_string = _format_args(item)
    return ", ".join(f"{opt} {args_string}" for opt in item.option_strings)


def _help_text_for(item: HelpArg) -> str:
    help_msg = strip_rst_literals(item.help)
    if "%(default)" not in help_msg and item.default is not SUPPRESS:
        defaulting = [OPTIONAL, ZERO_OR_MORE]
        if item.option_strings or item.nargs in defaulting:
            help_msg = f"{help_msg} (default: {item.default})".strip()
    return help_msg


def _append_entry_lines(
    doc: HelpDocument,
    invocation: str,
    help_msg: str,
    widths: _HelpWidths,
    name_kind: str,
) -> None:
    line = HelpLine()
    line.append("plain", "  ")
    line.append(name_kind, invocation)
    if not help_msg:
        doc.lines.append(line)
        return
    if len(invocation) > widths.action_width:
        doc.lines.append(line)
        wrapped = textwrap.wrap(help_msg, widths.help_width) or [""]
        for chunk in wrapped:
            wrap_line = HelpLine()
            wrap_line.append("plain", " " * widths.help_position)
            _append_help_with_default(wrap_line, chunk)
            doc.lines.append(wrap_line)
        return
    pad = " " * (widths.action_width - len(invocation))
    line.append("plain", pad + "  ")
    _append_help_with_default(line, help_msg)
    doc.lines.append(line)


def _append_help_with_default(line: HelpLine, help_msg: str) -> None:
    marker = "(default: "
    idx = help_msg.find(marker)
    if idx < 0:
        line.append("plain", help_msg)
        return
    line.append("plain", help_msg[:idx])
    line.append("default", help_msg[idx:])


def _nested_cmd_label(prefix: str, dest: str, hide_parent: bool, level: int) -> str:
    if hide_parent:
        return f"{HELP_NESTED_INDENT * level}{dest}"
    return f"{prefix}{dest}"


def _grouped_subcommand_sections(node, layout: HelpLayout):
    named_groups = layout.command_groups or ()
    named_titles = dict(named_groups)
    named_keys = [key for key, _title in named_groups]
    by_group: dict = {}
    for dest, child in node.children.items():
        group_key = getattr(child, "command_group", None)
        by_group.setdefault(group_key, []).append((dest, child))

    for key in named_keys:
        members = by_group.get(key)
        if members:
            yield named_titles[key], members

    unknown_keys = []
    for child in node.children.values():
        group_key = getattr(child, "command_group", None)
        if group_key is None or group_key in named_titles:
            continue
        if group_key not in unknown_keys:
            unknown_keys.append(group_key)
    for key in unknown_keys:
        title = key if str(key).endswith(":") else f"{key}:"
        yield title, by_group.get(key)

    leftover = by_group.get(None)
    if leftover:
        yield layout.strings.subcommands, leftover


def _command_sections(node, layout: HelpLayout):
    """``(title, [(dest, child), ...])`` subcommand sections of *node*."""
    if not node.children:
        return []
    if not any(getattr(c, "command_group", None) for c in node.children.values()):
        return [(layout.strings.subcommands, list(node.children.items()))]
    return list(_grouped_subcommand_sections(node, layout))


def _command_rows(members, layout: HelpLayout) -> list[tuple[str, str]]:
    """``(label, help)`` rows for *members*, plus nested ones when listing all."""
    rows = []
    list_nested = layout.subcommands == HELP_SUBCOMMANDS_ALL

    def add(dest, child, level, prefix):
        label = (
            dest
            if level == 0
            else _nested_cmd_label(prefix, dest, layout.hide_parent, level)
        )
        rows.append(
            (label, strip_rst_literals(getattr(child, "command_help", None) or ""))
        )
        if list_nested:
            for nested_dest, nested in child.children.items():
                add(nested_dest, nested, level + 1, f"{prefix}{dest} ")

    for dest, child in members:
        add(dest, child, 0, "")
    return rows


_HELP_STYLES = {
    "argparse.groups": "bold magenta",
    "argparse.args": "cyan",
    "argparse.cmds": "dark_cyan",
    "argparse.default": "dim",
}

_PART_STYLES = {
    "group": "argparse.groups",
    "args": "argparse.args",
    "cmds": "argparse.cmds",
    "default": "argparse.default",
}


def help_uses_rich() -> bool:
    """Whether ``--help`` should emit ANSI."""
    if not colors_enabled() or not stream_isatty(sys.stdout):
        return False
    return color_backend_uses_rich()


def help_document_colorizer(document: HelpDocument) -> str:
    """Style a HelpDocument. No regex on argparse text."""
    if not help_uses_rich():
        return document.to_plain()
    # Imported lazily: rich is slow to import and only needed for color.
    rich_console = optional("rich.console")
    rich_text = optional("rich.text")
    if rich_console is None or rich_text is None:
        return document.to_plain()
    Text = rich_text.Text
    styled = Text()
    max_len = 80
    for line in document.lines:
        line_text = "".join(text for _kind, text in line.parts)
        max_len = max(max_len, len(line_text))
        for kind, chunk in line.parts:
            if kind == "markup":
                rendered = render_markup_text(chunk)
                if rendered != chunk and hasattr(Text, "from_ansi"):
                    styled.append_text(Text.from_ansi(rendered))
                elif rendered != chunk:
                    styled.append(rendered)
                else:
                    try:
                        styled.append_text(Text.from_markup(chunk))
                    except Exception:
                        styled.append(chunk)
            else:
                style = _PART_STYLES.get(kind)
                if style:
                    styled.append(chunk, style=style)
                else:
                    styled.append(chunk)
        styled.append("\n")
    console = make_rich_console(
        rich_console, width=max(max_len, 80), theme=_HELP_STYLES
    )
    with console.capture() as capture:
        console.print(styled, end="", overflow="ignore", crop=False, highlight=False)
    return capture.get()
