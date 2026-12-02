"""Tests for the env var declaration / resolution layer."""

import pytest

from clak.runtime.envvars import (
    DEFAULT_PREFIXES,
    EnvRegistry,
    EnvVar,
    normalize_prefixes,
    resolve,
)

pytestmark = pytest.mark.tags("unit-tests")


def test_normalize_prefixes():
    assert normalize_prefixes(None) == DEFAULT_PREFIXES
    assert normalize_prefixes("MYAPP_") == ("MYAPP",)
    assert normalize_prefixes(["A", "B_", "A", " "]) == ("A", "B")


def test_names_follow_prefix_order():
    var = EnvVar("LOG_COLORS", "bool")
    assert var.names() == ("CLAK_LOG_COLORS",)
    assert var.names(("MYAPP", "CLAK")) == ("MYAPP_LOG_COLORS", "CLAK_LOG_COLORS")


def test_unprefixed_var_ignores_prefixes():
    var = EnvVar("NO_COLOR", prefixed=False)
    assert var.names(("MYAPP", "CLAK")) == ("NO_COLOR",)


def test_first_prefix_wins():
    var = EnvVar("DEBUG", "bool", default=False)
    env = {"CLAK_DEBUG": "0", "MYAPP_DEBUG": "1"}
    res = resolve(var, ("MYAPP", "CLAK"), env)
    assert res.value is True
    assert res.source == "MYAPP_DEBUG"
    assert res.is_set


def test_falls_back_to_next_prefix():
    var = EnvVar("DEBUG", "bool", default=False)
    res = resolve(var, ("MYAPP", "CLAK"), {"CLAK_DEBUG": "1"})
    assert (res.value, res.source) == (True, "CLAK_DEBUG")


def test_own_prefix_only_ignores_clak():
    var = EnvVar("DEBUG", "bool", default=False)
    res = resolve(var, ("MYAPP",), {"CLAK_DEBUG": "1"})
    assert res.value is False
    assert not res.is_set
    assert res.tried == ("MYAPP_DEBUG",)


def test_default_when_unset():
    res = resolve(EnvVar("WIDTH", "int", default=80), env={})
    assert (res.value, res.source) == (80, None)


def test_uses_os_environ_by_default(monkeypatch):
    monkeypatch.setenv("CLAK_WIDTH", "12")
    assert resolve(EnvVar("WIDTH", "int")).value == 12


@pytest.mark.parametrize(
    ("type_", "raw", "expected"),
    [("int", "3", 3), ("float", "1.5", 1.5), ("str", "x", "x"), ("bool", "yes", True)],
)
def test_coercion(type_, raw, expected):
    assert resolve(EnvVar("V", type_), env={"CLAK_V": raw}).value == expected


def test_choice_normalizes_and_validates():
    var = EnvVar("BACKEND", "choice", choices=("none", "rich"))
    assert resolve(var, env={"CLAK_BACKEND": " RICH "}).value == "rich"
    with pytest.raises(ValueError, match="CLAK_BACKEND must be one of"):
        resolve(var, env={"CLAK_BACKEND": "bad"})


def test_invalid_value_names_the_variable_read():
    var = EnvVar("WIDTH", "int")
    with pytest.raises(ValueError, match="MYAPP_WIDTH"):
        resolve(var, ("MYAPP", "CLAK"), {"MYAPP_WIDTH": "abc"})


def test_unknown_type_rejected():
    with pytest.raises(ValueError, match="Unknown env var type"):
        EnvVar("X", "nope")


def test_registry_idempotent_and_conflict():
    reg = EnvRegistry()
    reg.declare("A", type="int", owner="z")
    reg.declare("A", type="int", owner="z")
    reg.declare("B", owner="a")
    assert len(reg) == 2
    assert [v.name for v in reg] == ["B", "A"]  # sorted by owner
    with pytest.raises(ValueError, match="already declared"):
        reg.declare("A", type="str", owner="z")


def test_resolve_all_reports_invalid_without_raising():
    reg = EnvRegistry()
    reg.declare("N", type="int", default=1)
    out = reg.resolve_all(env={"CLAK_N": "bad"})
    assert out[0].value is None
    assert not out[0].is_set


def test_process_default_prefixes_and_lookup():
    from clak.runtime.envvars import default_prefixes, lookup, set_default_prefixes

    var = EnvVar("PAGER_X")
    previous = set_default_prefixes(("MYAPP", "CLAK"))
    try:
        assert default_prefixes() == ("MYAPP", "CLAK")
        assert lookup(var, env={"CLAK_PAGER_X": "less"}) == ("CLAK_PAGER_X", "less")
        assert lookup(var, env={}) is None
    finally:
        set_default_prefixes(previous)
    assert default_prefixes() == previous


# -- Meta.env_prefixes end to end ------------------------------------------


def _app(prefixes):
    from clak import LoggingOptMixin, Parser, RuntimeOptMixin

    class App(LoggingOptMixin, RuntimeOptMixin, Parser):
        class Meta:
            env_prefixes = prefixes

        def cli_run(self, **_):
            return None

    return App


def test_meta_env_prefixes_sets_process_default():
    from clak.runtime.envvars import default_prefixes

    _app(("MYAPP", "CLAK"))(parse=False)
    assert default_prefixes() == ("MYAPP", "CLAK")


def test_settings_follow_app_prefixes(monkeypatch):
    from clak.runtime.settings import ClakSettings

    monkeypatch.setenv("MYAPP_COLORS", "0")
    monkeypatch.setenv("CLAK_COLORS", "1")
    _app(("MYAPP", "CLAK"))(parse=False)
    assert ClakSettings.current().colors is False


def test_own_prefix_only_ignores_clak_settings(monkeypatch):
    from clak.runtime.settings import ClakSettings

    monkeypatch.setenv("CLAK_COLORS", "0")
    _app(("MYAPP",))(parse=False)
    assert ClakSettings.current().colors is True


def test_interactive_env_uses_app_prefix(monkeypatch):
    from clak.comp.runtime import resolve_runtime

    env = {"MYAPP_INTERACTIVE": "never", "CLAK_INTERACTIVE": "always"}
    out = resolve_runtime({}, env, prefixes=("MYAPP", "CLAK"))
    assert (out["mode"], out["source"]) == ("never", "env")
    out = resolve_runtime({}, env, prefixes=("CLAK",))
    assert out["mode"] == "always"


def test_log_colors_help_lists_prefixed_names():
    help_text = _app(("MYAPP", "CLAK"))(parse=False).parser.format_help()
    assert "MYAPP_LOG_COLORS" in help_text
    assert "CLAK_LOG_COLORS" in help_text


def test_log_colors_meta_alias_wins_over_prefixes():
    from clak import LoggingOptMixin, Parser

    class App(LoggingOptMixin, Parser):
        class Meta:
            env_prefixes = ("MYAPP",)
            log_colors_env = "PAASIFY__LOG_COLORS"

        def cli_run(self, **_):
            return None

    help_text = App(parse=False).parser.format_help()
    assert "PAASIFY__LOG_COLORS" in help_text
    assert "MYAPP_LOG_COLORS" not in help_text


def test_no_hardcoded_clak_env_reads():
    """CLAK_* variables must go through ``clak.runtime.envvars``."""
    import re
    from pathlib import Path

    import clak

    pattern = re.compile(
        r"(environ(\.get)?|getenv|env_bool|env\.get)\(?\[?\s*[\"']CLAK_"
    )
    root = Path(clak.__file__).parent
    hits = [
        f"{path.relative_to(root)}:{n}"
        for path in root.rglob("*.py")
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if pattern.search(line)
    ]
    assert not hits, hits
