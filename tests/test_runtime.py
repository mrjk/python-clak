"""Tests for ctx.runtime / clak.runtime."""

from types import SimpleNamespace

import pytest

from clak import Parser
from clak.runtime import (
    COLOR_16,
    COLOR_256,
    COLOR_NONE,
    COLOR_TRUECOLOR,
    RuntimeInfo,
    detect_runtime,
)
from tests.common import use_settings

pytestmark = pytest.mark.tags("unit-tests")


def _tty(flag: bool):
    return SimpleNamespace(isatty=lambda: flag)


def test_detect_runtime_tty_and_interactive(monkeypatch):
    monkeypatch.setattr("clak.runtime.runtime.sys.stdin", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime.sys.stdout", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime.sys.stderr", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime._detect_ctty", lambda: "/dev/pts/1")
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_cmd", lambda _ppid: "/bin/bash"
    )
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_exe", lambda _ppid, _cmd: "/bin/bash"
    )

    runtime = detect_runtime()
    assert runtime.stdin_tty is True
    assert runtime.stdout_tty is True
    assert runtime.stderr_tty is False
    assert runtime.interactive is True
    assert runtime.ctty == "/dev/pts/1"
    assert runtime.from_shell is True
    assert runtime.parent_exe == "/bin/bash"


def test_detect_runtime_not_from_shell(monkeypatch):
    monkeypatch.setattr("clak.runtime.runtime.sys.stdin", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime.sys.stdout", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime.sys.stderr", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime._detect_ctty", lambda: None)
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_cmd",
        lambda _ppid: "containerd-shim-runc-v2 ...",
    )
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_exe",
        lambda _ppid, _cmd: "/usr/bin/containerd-shim-runc-v2",
    )

    runtime = detect_runtime()
    assert runtime.interactive is False
    assert runtime.from_shell is False
    assert runtime.ctty is None


def test_color_level_respects_no_color(monkeypatch):
    monkeypatch.setattr("clak.runtime.runtime.sys.stdin", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime.sys.stdout", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime.sys.stderr", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime._detect_ctty", lambda: None)
    monkeypatch.setattr("clak.runtime.runtime._read_parent_cmd", lambda _ppid: None)
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_exe", lambda _ppid, _cmd: None
    )
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("CLICOLOR_FORCE", raising=False)

    assert detect_runtime().color_level == COLOR_NONE
    assert detect_runtime().color_support is False


def test_color_level_truecolor(monkeypatch):
    monkeypatch.setattr("clak.runtime.runtime.sys.stdin", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime.sys.stdout", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime.sys.stderr", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime._detect_ctty", lambda: None)
    monkeypatch.setattr("clak.runtime.runtime._read_parent_cmd", lambda _ppid: None)
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_exe", lambda _ppid, _cmd: None
    )
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("CLICOLOR_FORCE", raising=False)
    use_settings(monkeypatch, colors=True)
    monkeypatch.setenv("COLORTERM", "truecolor")
    monkeypatch.setenv("TERM", "xterm-256color")

    assert detect_runtime().color_level == COLOR_TRUECOLOR


def test_color_level_256_from_term(monkeypatch):
    monkeypatch.setattr("clak.runtime.runtime.sys.stdin", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime.sys.stdout", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime.sys.stderr", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime._detect_ctty", lambda: None)
    monkeypatch.setattr("clak.runtime.runtime._read_parent_cmd", lambda _ppid: None)
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_exe", lambda _ppid, _cmd: None
    )
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("CLICOLOR_FORCE", raising=False)
    monkeypatch.delenv("COLORTERM", raising=False)
    use_settings(monkeypatch, colors=True)
    monkeypatch.setenv("TERM", "xterm-256color")

    assert detect_runtime().color_level == COLOR_256


def test_force_color_without_tty(monkeypatch):
    monkeypatch.setattr("clak.runtime.runtime.sys.stdin", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime.sys.stdout", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime.sys.stderr", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime._detect_ctty", lambda: None)
    monkeypatch.setattr("clak.runtime.runtime._read_parent_cmd", lambda _ppid: None)
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_exe", lambda _ppid, _cmd: None
    )
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    use_settings(monkeypatch, colors=True)

    assert detect_runtime().color_level == COLOR_16


def test_get_size_honors_clak_columns(monkeypatch):
    monkeypatch.setattr("clak.runtime.runtime.sys.stdin", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime.sys.stdout", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime.sys.stderr", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime._detect_ctty", lambda: None)
    monkeypatch.setattr("clak.runtime.runtime._read_parent_cmd", lambda _ppid: None)
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_exe", lambda _ppid, _cmd: None
    )
    monkeypatch.setenv("CLAK_COLUMNS", "100")
    monkeypatch.setenv("CLAK_LINES", "40")
    monkeypatch.setenv("COLUMNS", "50")
    monkeypatch.setenv("LINES", "20")

    runtime = detect_runtime(narrow_width=120)
    assert runtime.term_width == 100
    assert runtime.term_height == 40
    assert runtime.is_narrow is True
    assert runtime.narrow_width == 120

    monkeypatch.setenv("CLAK_COLUMNS", "130")
    width, height = runtime.get_size()
    assert width == 130
    assert height == 40
    assert runtime.is_narrow is False


def test_narrow_width_from_env(monkeypatch):
    monkeypatch.setattr("clak.runtime.runtime.sys.stdin", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime.sys.stdout", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime.sys.stderr", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime._detect_ctty", lambda: None)
    monkeypatch.setattr("clak.runtime.runtime._read_parent_cmd", lambda _ppid: None)
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_exe", lambda _ppid, _cmd: None
    )
    monkeypatch.setenv("CLAK_NARROW_WIDTH", "100")
    monkeypatch.setenv("CLAK_COLUMNS", "90")

    runtime = detect_runtime()
    assert runtime.narrow_width == 100
    assert runtime.is_narrow is True


def test_pager_and_encoding(monkeypatch):
    monkeypatch.setattr("clak.runtime.runtime.sys.stdin", _tty(False))
    monkeypatch.setattr(
        "clak.runtime.runtime.sys.stdout",
        SimpleNamespace(isatty=lambda: False, encoding="UTF-8"),
    )
    monkeypatch.setattr("clak.runtime.runtime.sys.stderr", _tty(False))
    monkeypatch.setattr("clak.runtime.runtime._detect_ctty", lambda: None)
    monkeypatch.setattr("clak.runtime.runtime._read_parent_cmd", lambda _ppid: None)
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_exe", lambda _ppid, _cmd: None
    )
    monkeypatch.setenv("CLAK_PAGER", "less -R")
    monkeypatch.setenv("PAGER", "more")

    runtime = detect_runtime()
    assert runtime.pager == "less -R"
    assert runtime.encoding.lower().replace("-", "") == "utf8"
    assert runtime.unicode_support is True


def test_ctx_runtime_attached_on_dispatch(monkeypatch):
    monkeypatch.setattr("clak.runtime.runtime.sys.stdin", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime.sys.stdout", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime.sys.stderr", _tty(True))
    monkeypatch.setattr("clak.runtime.runtime._detect_ctty", lambda: "/dev/pts/9")
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_cmd", lambda _ppid: "/bin/zsh -l"
    )
    monkeypatch.setattr(
        "clak.runtime.runtime._read_parent_exe", lambda _ppid, _cmd: "/bin/zsh"
    )

    seen = {}

    class App(Parser):
        class Meta:
            runtime_narrow_width = 100

        def cli_run(self, ctx, **_):
            seen["runtime"] = ctx.runtime
            seen["facts"] = ctx.facts
            seen["narrow"] = ctx.runtime.narrow_width

    App(parse=False).dispatch([])
    assert isinstance(seen["runtime"], RuntimeInfo)
    assert seen["runtime"].from_shell is True
    assert seen["runtime"].interactive is True
    assert seen["narrow"] == 100
    assert seen["facts"] is not None


def test_resolve_color_backend_default_and_env(monkeypatch):
    from clak.runtime.settings import (
        CLAK_COLOR_BACKEND_ENV,
        DEFAULT_COLOR_BACKEND,
        color_backend_uses_rich,
        resolve_color_backend,
    )

    monkeypatch.delenv(CLAK_COLOR_BACKEND_ENV, raising=False)
    assert resolve_color_backend() == DEFAULT_COLOR_BACKEND
    assert resolve_color_backend("") == "auto"
    assert resolve_color_backend("  ") == "auto"

    monkeypatch.setenv(CLAK_COLOR_BACKEND_ENV, "none")
    assert resolve_color_backend() == "none"
    assert color_backend_uses_rich() is False

    monkeypatch.setenv(CLAK_COLOR_BACKEND_ENV, "RICH")
    assert resolve_color_backend() == "rich"

    monkeypatch.setenv(CLAK_COLOR_BACKEND_ENV, "auto")
    assert resolve_color_backend() == "auto"


def test_resolve_color_backend_invalid(monkeypatch):
    from clak.runtime.settings import CLAK_COLOR_BACKEND_ENV, resolve_color_backend

    monkeypatch.setenv(CLAK_COLOR_BACKEND_ENV, "rainbow")
    with pytest.raises(ValueError, match="CLAK_COLOR_BACKEND"):
        resolve_color_backend()
    with pytest.raises(TypeError, match="color backend must be a string"):
        resolve_color_backend(1)


def test_color_backend_rich_missing_raises(monkeypatch):
    from clak.exception import ClakUserError
    from clak.runtime.settings import CLAK_COLOR_BACKEND_ENV, color_backend_uses_rich

    monkeypatch.setenv(CLAK_COLOR_BACKEND_ENV, "rich")
    monkeypatch.setattr("clak.runtime.settings._rich_importable", lambda: False)
    with pytest.raises(ClakUserError) as exc:
        color_backend_uses_rich()
    assert "rich" in str(exc.value.message).lower()
    assert "pip install" in (exc.value.advice or "")


def test_terminal_size_prefers_clak_columns(monkeypatch):
    from clak.core.help_render import (
        _help_width,
    )
    from clak.runtime.runtime import (
        terminal_size,
    )

    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.setenv("LINES", "30")
    monkeypatch.delenv("CLAK_COLUMNS", raising=False)
    monkeypatch.delenv("CLAK_LINES", raising=False)
    assert terminal_size() == (100, 30)
    monkeypatch.setenv("CLAK_COLUMNS", "60")
    assert terminal_size() == (60, 30)
    assert _help_width() == 58


def test_read_parent_exe_falls_back_to_argv0_without_procfs(monkeypatch):
    """No readable ``/proc/<pid>/exe`` (macOS, other user): use argv[0]."""
    from clak.runtime.runtime import _read_parent_exe

    def no_procfs(path):
        raise FileNotFoundError(path)

    monkeypatch.setattr("clak.runtime.runtime.os.readlink", no_procfs)
    assert _read_parent_exe(4242, "/bin/zsh -l") == "/bin/zsh"
    assert _read_parent_exe(4242, None) is None


def test_read_parent_exe_reads_proc_link(monkeypatch):
    from clak.runtime.runtime import _read_parent_exe

    monkeypatch.setattr(
        "clak.runtime.runtime.os.readlink", lambda _path: "/usr/bin/bash"
    )
    assert _read_parent_exe(4242, "ignored") == "/usr/bin/bash"
