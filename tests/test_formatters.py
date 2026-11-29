"""Tests for the formatter registry."""

import pytest

from clak.views import ListView, ShowView
from clak.views.dataset import Dataset, ViewDataError
from clak.views.formatters import (
    FORMATTERS,
    Formatter,
    get_formatter,
    register_formatter,
    render_payload,
)
from tests.common import use_settings

pytestmark = pytest.mark.tags("unit-tests")


@pytest.fixture(autouse=True)
def _plain_output(monkeypatch):
    """Assertions inspect rendered text: keep ANSI color codes out of it."""
    use_settings(monkeypatch, colors=False)


RAGGED = [{"a": 1}, {"a": 2, "b": 3}]


def test_builtin_formatters_and_alias():
    assert sorted(FORMATTERS) == ["csv", "json", "view", "yaml"]
    assert get_formatter("table") is get_formatter("view")


def test_unknown_format_message():
    with pytest.raises(ValueError, match="Unsupported format 'nope'.*csv.*json"):
        get_formatter("nope")
    with pytest.raises(ValueError, match="Unsupported format"):
        ListView(RAGGED).render(format="nope", stdout=False)


def test_custom_formatter_receives_dataset(monkeypatch):
    seen = []

    class Value(Formatter):
        name = "value"

        def emit(self, data, settings):
            seen.append(data)
            return "\n".join(" ".join(str(c) for c in row) for row in data.rows)

    monkeypatch.setitem(FORMATTERS, "value", Value())
    out = ListView([{"a": 1, "b": 2}]).render(format="value", stdout=False)
    assert out == "1 2"
    assert isinstance(seen[0], Dataset) and seen[0].columns == ("a", "b")


def test_register_formatter_requires_name():
    class Nameless(Formatter):
        def emit(self, data, settings):
            return ""

    with pytest.raises(ValueError, match="no name"):
        register_formatter(Nameless())


@pytest.mark.parametrize("fmt", ["view", "csv", "json", "yaml"])
def test_union_columns_on_every_format(fmt):
    out = ListView(RAGGED).render(format=fmt, stdout=False)
    assert "b" in out and "3" in out


@pytest.mark.parametrize("fmt", ["view", "csv", "json", "yaml"])
def test_column_scan_first_drops_late_columns_on_every_format(fmt):
    class Legacy(ListView):
        column_scan = "first"

    out = Legacy(RAGGED).render(format=fmt, stdout=False)
    assert "3" not in out and "a" in out


def test_table_fills_missing_cells_but_json_omits_them():
    table = ListView(RAGGED).render(format="view", stdout=False)
    assert "-" in table.splitlines()[3]
    assert "null" not in ListView(RAGGED).render(format="json", stdout=False)


def test_expand_keys_false_keeps_items_untouched():
    out = ListView(RAGGED).render(expand_keys=False, width="content", stdout=False)
    assert "-" not in out.replace("---", "").replace("+-", "").replace("-+", "")


def test_lenient_legacy_payloads_warn_when_accepted():
    with pytest.warns(DeprecationWarning, match="not tabular"):
        assert "1" in ListView([1, 2]).render(format="json", stdout=False)


def test_non_tabular_payloads_still_fail_without_warning(recwarn):
    with pytest.raises(ViewDataError):
        ShowView("scalar").render(format="json", stdout=False)
    with pytest.raises(ValueError, match="Data must be a list or dict"):
        render_payload("x", "list", "view", {})  # legacy table error kept
    assert not [w for w in recwarn if w.category is DeprecationWarning]


def test_format_choices_follow_the_registry(monkeypatch):
    from clak.views.formatters import FormatChoices

    choices = FormatChoices()
    assert list(choices) == ["view", "yaml", "json", "csv"]
    assert "table" in choices and "value" not in choices

    class Value(Formatter):
        name = "value"

        def emit(self, data, settings):
            return "v"

    monkeypatch.setitem(FORMATTERS, "value", Value())
    assert list(choices)[-1] == "value" and "value" in choices


def test_cli_format_flag_accepts_custom_formatter(capsys, monkeypatch):
    from clak import ListViewMixin, Parser

    class Value(Formatter):
        name = "value"

        def emit(self, data, settings):
            return " ".join(str(c) for row in data.rows for c in row)

    class App(ListViewMixin, Parser):  # defined before the formatter exists
        def cli_run(self, **_):
            return [{"a": 1, "b": 2}]

    monkeypatch.setitem(FORMATTERS, "value", Value())
    App(parse=False, add_help=False).dispatch(["--format", "value"])
    assert capsys.readouterr().out.strip() == "1 2"
