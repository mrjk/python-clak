"""Core CLI runtime snapshot: TTY, launch context, display, terminal size.

Attached as ``ctx.runtime`` for Clak internals and user ``cli_run`` / hooks.
Local-only detection; no DNS or NSS.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import sys
from dataclasses import dataclass, field

from clak.runtime.envvars import declare, lookup
from clak.runtime.settings import colors_enabled, stream_isatty

logger = logging.getLogger("clak.runtime")

DEFAULT_NARROW_WIDTH = 80
DEFAULT_TERM_WIDTH = 80
DEFAULT_TERM_HEIGHT = 24

SHELL_NAMES = frozenset(
    {
        "bash",
        "sh",
        "zsh",
        "fish",
        "dash",
        "ksh",
        "csh",
        "tcsh",
        "ash",
        "pwsh",
        "powershell",
    }
)

COLOR_NONE = "none"
COLOR_16 = "16"
COLOR_256 = "256"
COLOR_TRUECOLOR = "truecolor"


ENV_NARROW_WIDTH = declare(
    "NARROW_WIDTH",
    "int",
    owner="runtime",
    help="Column count below which help is narrow.",
)
ENV_PAGER = declare("PAGER", "str", owner="runtime", help="Pager command.")
ENV_COLUMNS = declare(
    "COLUMNS", "int", owner="runtime", help="Terminal width override."
)
ENV_LINES = declare("LINES", "int", owner="runtime", help="Terminal height override.")
ENV_STD_PAGER = declare(
    "PAGER", "str", owner="runtime", prefixed=False, help="Pager fallback."
)


def _env_int(var) -> int | None:
    found = lookup(var)
    raw = found[1] if found else None
    if raw is None or raw == "":
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def _resolve_narrow_width(narrow_width: int | None = None) -> int:
    if narrow_width is not None:
        return int(narrow_width)
    env = _env_int(ENV_NARROW_WIDTH)
    if env is not None:
        return env
    return DEFAULT_NARROW_WIDTH


def _detect_ctty() -> str | None:
    """Return controlling terminal device path, or None."""
    try:
        fd = os.open("/dev/tty", os.O_RDONLY | os.O_NOCTTY)
    except OSError:
        return None
    try:
        return os.ttyname(fd)
    except OSError:
        return None
    finally:
        with contextlib.suppress(OSError):
            os.close(fd)


def _read_parent_cmd(ppid: int) -> str | None:
    path = f"/proc/{ppid}/cmdline"
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        return None
    if not raw:
        return None
    text = raw.replace(b"\0", b" ").decode(errors="replace").strip()
    return text or None


def _read_parent_exe(ppid: int, parent_cmd: str | None) -> str | None:
    # readlink raises when the link is missing (no procfs, e.g. macOS) or
    # unreadable; realpath would silently return the /proc path itself.
    try:
        return os.readlink(f"/proc/{ppid}/exe")
    except OSError:
        pass
    if parent_cmd:
        argv0 = parent_cmd.split(None, 1)[0]
        return argv0 or None
    return None


def _from_shell(parent_exe: str | None) -> bool:
    if not parent_exe:
        return False
    name = os.path.basename(parent_exe)
    if name.endswith(" (deleted)"):
        name = name[: -len(" (deleted)")]
    return name in SHELL_NAMES


def _stdout_encoding() -> str:
    raw = getattr(sys.stdout, "encoding", None)
    if raw is None:
        return "utf-8"
    encoding = str(raw).strip()
    return encoding or "utf-8"


def _unicode_support(encoding: str) -> bool:
    normalized = encoding.lower().replace("-", "").replace("_", "")
    return normalized in {"utf8", "utf16", "utf32"} or normalized.startswith(
        ("utf8", "utf16", "utf32")
    )


def _force_color_level() -> str | None:
    for name in ("FORCE_COLOR", "CLICOLOR_FORCE"):
        raw = os.environ.get(name)
        if raw is None or raw == "":
            continue
        if raw in {"0", "false", "False"}:
            return COLOR_NONE
        if raw in {"3", "truecolor", "24bit"}:
            return COLOR_TRUECOLOR
        if raw in {"2", "256"}:
            return COLOR_256
        return COLOR_16
    return None


def _term_env() -> tuple[str, bool]:
    """``(lowercased TERM, True when COLORTERM advertises truecolor)``."""
    term = (os.environ.get("TERM") or "").lower()
    colorterm = (os.environ.get("COLORTERM") or "").lower()
    return term, colorterm in {"truecolor", "24bit"}


def _detect_color_level(
    stdout_tty: bool,
) -> str:
    if not colors_enabled():
        return COLOR_NONE

    forced = _force_color_level()
    if forced is not None:
        return forced

    if not stdout_tty:
        return COLOR_NONE

    term, truecolor = _term_env()
    if term in {"", "dumb"}:
        return COLOR_NONE

    if truecolor:
        return COLOR_TRUECOLOR
    if "256" in term or term.endswith("256color"):
        return COLOR_256
    return COLOR_16


def _hyperlinks_support(
    stdout_tty: bool,
) -> bool:
    if not stdout_tty:
        return False
    term, truecolor = _term_env()
    if term in {"", "dumb"}:
        return False

    term_program = os.environ.get("TERM_PROGRAM") or ""
    if term_program in {"iTerm.app", "WezTerm", "vscode", "ghostty"}:
        return True
    if os.environ.get("WT_SESSION"):
        return True

    vte = os.environ.get("VTE_VERSION")
    if vte:
        try:
            if int(vte) >= 4600:
                return True
        except ValueError:
            pass

    return truecolor


def _resolve_pager() -> str | None:
    for var in (ENV_PAGER, ENV_STD_PAGER):
        found = lookup(var)
        if found and found[1]:
            return found[1]
    return None


def terminal_size() -> tuple[int, int]:
    """Terminal ``(columns, lines)``: CLAK_COLUMNS/LINES, COLUMNS/LINES, tty, 80x24."""
    size = shutil.get_terminal_size(fallback=(DEFAULT_TERM_WIDTH, DEFAULT_TERM_HEIGHT))
    width = _env_int(ENV_COLUMNS) or int(size.columns)
    height = _env_int(ENV_LINES) or int(size.lines)
    return width, height


@dataclass(slots=True, repr=False)
class RuntimeInfo:
    """Eager CLI/session snapshot attached as ``ctx.runtime``."""

    stdin_tty: bool
    stdout_tty: bool
    stderr_tty: bool
    ctty: str | None
    from_shell: bool
    parent_ppid: int
    parent_exe: str | None
    parent_cmd: str | None
    encoding: str
    color_level: str
    unicode_support: bool
    hyperlinks_support: bool
    pager: str | None
    narrow_width: int
    interactive: bool = field(init=False)
    color_support: bool = field(init=False)
    term_width: int = field(init=False, default=DEFAULT_TERM_WIDTH)
    term_height: int = field(init=False, default=DEFAULT_TERM_HEIGHT)
    is_narrow: bool = field(init=False, default=True)

    def __post_init__(self):
        self.interactive = bool(self.stdin_tty and self.stdout_tty)
        self.color_support = self.color_level != COLOR_NONE
        self.narrow_width = int(self.narrow_width)
        self.get_size()

    def get_size(self) -> tuple[int, int]:
        """Refresh terminal size; honors CLAK_COLUMNS/LINES then COLUMNS/LINES."""
        width, height = terminal_size()
        self.term_width = width
        self.term_height = height
        self.is_narrow = width < self.narrow_width
        return self.term_width, self.term_height

    def __repr__(self) -> str:
        return (
            f"RuntimeInfo(interactive={self.interactive!r}, "
            f"from_shell={self.from_shell!r}, "
            f"color_level={self.color_level!r}, "
            f"term_width={self.term_width!r})"
        )


def detect_runtime(narrow_width: int | None = None) -> RuntimeInfo:
    """Build an eager local runtime snapshot (no DNS/NSS)."""
    stdin_tty = stream_isatty(sys.stdin)
    stdout_tty = stream_isatty(sys.stdout)
    stderr_tty = stream_isatty(sys.stderr)
    parent_ppid = os.getppid()
    parent_cmd = _read_parent_cmd(parent_ppid)
    parent_exe = _read_parent_exe(parent_ppid, parent_cmd)
    encoding = _stdout_encoding()
    color_level = _detect_color_level(stdout_tty)

    return RuntimeInfo(
        stdin_tty=stdin_tty,
        stdout_tty=stdout_tty,
        stderr_tty=stderr_tty,
        ctty=_detect_ctty(),
        from_shell=_from_shell(parent_exe),
        parent_ppid=parent_ppid,
        parent_exe=parent_exe,
        parent_cmd=parent_cmd,
        encoding=encoding,
        color_level=color_level,
        unicode_support=_unicode_support(encoding),
        hyperlinks_support=_hyperlinks_support(stdout_tty),
        pager=_resolve_pager(),
        narrow_width=_resolve_narrow_width(narrow_width),
    )
