"""Tests for configurable CLI logging."""

import logging
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from clak import Argument, Command, Parser
from clak.comp import logging as logging_plugin
from clak.comp.logging import LoggingOptMixin, configure_logging
from clak.core._dispatch import TRACE_DEST, TRACE_FLAG
from clak.exception import ClakAppError
from clak.runtime.settings import resolve_log_colors
from tests.common import block_imports, use_settings

pytestmark = pytest.mark.tags("unit-tests")


@pytest.fixture
def logging_mixin():
    return object.__new__(LoggingOptMixin)


def test_explicit_logging_tiers_are_cumulative(logging_mixin):
    tiers = logging_mixin.assemble_user_config([["INFO|app"], ["DEBUG|app"], ["INFO|"]])

    selected = logging_mixin.select_user_config(tiers, req=2)

    assert selected.config["app"]["level"] == logging.DEBUG
    assert selected.config[""]["level"] == logging.INFO
    assert selected.max_level == 2


def test_legacy_logging_groups_expand_to_info_and_debug(logging_mixin):
    tiers = logging_mixin.assemble_user_config([["clak"], [""]])

    assert len(tiers) == 4
    assert (tiers[0][0].logger_name, tiers[0][0].level) == ("clak", logging.INFO)
    assert (tiers[1][0].logger_name, tiers[1][0].level) == ("clak", logging.DEBUG)
    assert (tiers[2][0].logger_name, tiers[2][0].level) == ("", logging.INFO)
    assert (tiers[3][0].logger_name, tiers[3][0].level) == ("", logging.DEBUG)


def test_invalid_logging_configuration_is_rejected(logging_mixin):
    with pytest.raises(ValueError, match="Unknown log level"):
        logging_mixin.assemble_user_config([["LOUD|app"]])

    tiers = logging_mixin.assemble_user_config([["INFO|app"]])
    with pytest.raises(ClakAppError, match="non-negative"):
        logging_mixin.select_user_config(tiers, req=-1)


def test_excess_verbosity_is_clamped(logging_mixin):
    tiers = logging_mixin.assemble_user_config([["INFO|app"]])
    selected = logging_mixin.select_user_config(tiers, req=5)
    assert selected.config["app"]["level"] == logging.INFO


def test_package_field_is_expanded(logging_mixin):
    tiers = logging_mixin.assemble_user_config(
        [["INFO|{package}"], ["DEBUG|{package}", "DEBUG|clak"]], package="myapp"
    )
    assert tiers[0][0].logger_name == "myapp"
    assert [e.logger_name for e in tiers[1]] == ["myapp", "clak"]


def test_unknown_field_is_rejected(logging_mixin):
    with pytest.raises(ValueError, match="valid fields"):
        logging_mixin.assemble_user_config([["INFO|{pakage}"]], package="myapp")


def test_default_tiers_start_at_warning_on_app(logging_mixin):
    tiers = logging_mixin.assemble_user_config(
        logging_plugin.DEFAULT_LOG_LEVELS, package="myapp"
    )
    selected = logging_mixin.select_user_config(tiers, req=0)
    assert list(selected.config) == ["myapp"]
    assert selected.config["myapp"]["level"] == logging.WARNING


def test_log_package_resolution(logging_mixin):
    class Node:
        def __init__(self, **cfg):
            self.cfg = cfg

        def query_cfg_parents(self, key, default=None):
            return self.cfg.get(key, default)

    resolve = logging_mixin._log_package
    assert resolve(Node(log_package="x", log_prefix="a.b")) == "x"
    assert resolve(Node(log_prefix="a.b")) == "a"
    assert resolve(Node()) == Node.__module__.split(".")[0]


def test_logger_configuration_filters_to_stderr(capsys):
    configure_logging(
        loggers={"test.clak": {"level": logging.INFO}},
        level=logging.NOTSET,
    )
    configured_logger = logging.getLogger("test.clak")

    configured_logger.debug("hidden")
    configured_logger.info("visible")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "visible" in captured.err
    assert "hidden" not in captured.err


def test_colors_fall_back_when_coloredlogs_is_unavailable(monkeypatch):
    block_imports(monkeypatch, "coloredlogs")

    configure_logging(colors=True)


def test_log_colors_flag_always_declared():
    assert isinstance(LoggingOptMixin.log_colors, Argument)
    assert LoggingOptMixin.log_colors.kwargs.get("default") is None


def test_resolve_log_colors_cli_overrides_env_and_tty(monkeypatch):
    use_settings(monkeypatch, log_colors=False)
    use_settings(monkeypatch, colors=False)
    stream = SimpleNamespace(isatty=lambda: False)

    assert resolve_log_colors(True, stream=stream) is True
    assert resolve_log_colors(False, stream=stream) is False


def test_resolve_log_colors_env_overrides_tty(monkeypatch):
    use_settings(monkeypatch, log_colors=True)
    use_settings(monkeypatch, colors=True)
    stream = SimpleNamespace(isatty=lambda: False)

    assert resolve_log_colors(None, stream=stream) is True

    use_settings(monkeypatch, log_colors=False)
    stream_tty = SimpleNamespace(isatty=lambda: True)
    assert resolve_log_colors(None, stream=stream_tty) is False


def test_resolve_log_colors_auto_uses_tty_and_clak_colors(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    use_settings(monkeypatch, log_colors=None)
    use_settings(monkeypatch, colors=True)

    assert resolve_log_colors(None, stream=SimpleNamespace(isatty=lambda: True)) is True
    assert (
        resolve_log_colors(None, stream=SimpleNamespace(isatty=lambda: False)) is False
    )

    use_settings(monkeypatch, colors=False)
    assert (
        resolve_log_colors(None, stream=SimpleNamespace(isatty=lambda: True)) is False
    )


def test_resolve_log_colors_env_value_overrides_module_global(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    use_settings(monkeypatch, log_colors=True)
    use_settings(monkeypatch, colors=True)
    stream = SimpleNamespace(isatty=lambda: True)

    assert resolve_log_colors(None, stream=stream, env_value=False) is False
    assert resolve_log_colors(None, stream=stream, env_value=None) is True


def test_log_colors_help_uses_meta_env_name():
    class App(LoggingOptMixin, Parser):
        class Meta:
            log_colors_env = "PAASIFY__LOG_COLORS"

        def cli_run(self, **_):
            return None

    help_text = App(parse=False, add_help=True).parser.format_help()
    assert "PAASIFY__LOG_COLORS" in help_text
    assert "CLAK_LOG_COLORS" not in help_text


def test_log_colors_hook_reads_meta_env(monkeypatch):
    monkeypatch.setenv("PAASIFY__LOG_COLORS", "0")
    use_settings(monkeypatch, log_colors=True)
    use_settings(monkeypatch, colors=True)

    captured = {}

    def _capture_configure_logging(*args, **kwargs):
        captured["colors"] = kwargs.get("colors")
        return configure_logging(*args, **kwargs)

    class App(LoggingOptMixin, Parser):
        class Meta:
            log_colors_env = "PAASIFY__LOG_COLORS"
            log_levels = [["INFO|test.branding"]]

        def cli_run(self, **_):
            return None

    with patch(
        "clak.comp.logging.configure_logging", side_effect=_capture_configure_logging
    ):
        App(parse=False, add_help=False).dispatch([])

    assert captured.get("colors") is False


def test_trace_flag_dest_matches_dispatch_contract():
    """Dispatch reads TRACE_DEST; LoggingOptMixin must declare that attribute."""
    arg = vars(LoggingOptMixin)[TRACE_DEST]
    assert isinstance(arg, Argument)
    assert arg.args[0] == TRACE_FLAG


def test_subcommand_meta_log_suffix_overrides_root(monkeypatch):
    """A plain subcommand's Meta.log_suffix is honored by the root's hook."""
    # Avoid global dictConfig: it would detach clak loggers from caplog.
    monkeypatch.setattr(logging_plugin, "configure_logging", lambda **_: None)
    seen = {}

    class Child(Parser):
        class Meta:
            log_suffix = "child_suffix"

        def cli_run(self, **_):
            seen["logger"] = self.logger.name

    class App(LoggingOptMixin, Parser):
        class Meta:
            log_prefix = "myapp"

        child = Command(Child)

    App(parse=False).dispatch(["child"])
    assert seen["logger"] == "myapp.child_suffix"
