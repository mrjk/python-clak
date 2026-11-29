"""Tests for typed view settings (clak.views.settings)."""

import pytest

from clak.comp import views as comp_views
from clak.views import (
    CompositeView,
    DataView,
    ListView,
    MarkdownView,
    PprintView,
    RawView,
    RstView,
    ShowView,
)
from clak.views.settings import ListSettings, TableSettings, TextSettings

pytestmark = pytest.mark.tags("unit-tests")

TABLE = {
    "columns": None,
    "width": "fit",
    "wrap": "last",
    "wrap_min": None,
    "format": "view",
    "sort_columns": None,
    "sort_mode": "asc",
    "add_index": None,
    "yaml_cells": True,
}


@pytest.mark.parametrize(
    "view, expected",
    [
        (ShowView, {**TABLE, "add_index": True}),
        (ListView, {**TABLE, "expand_keys": True}),
        (CompositeView, {**TABLE, "expand_keys": True, "format_scope": "first"}),
        (PprintView, {"line_length": 120}),
        (RawView, {"line_length": 120}),
        (RstView, {"line_length": 120, "format": "view"}),
        (MarkdownView, {"line_length": 120, "format": "view", "theme": None}),
        (
            DataView,
            {
                "format": None,
                "compact": False,
                "color": None,
                "anchors": True,
                "theme": None,
            },
        ),
    ],
)
def test_settings_default_derived_from_settings_class(view, expected):
    """The derived dicts equal the former hand-written ``settings_default``."""
    assert view.settings_default == expected


def test_from_mapping_normalizes_declared_and_keeps_extras():
    out = TableSettings.from_mapping(
        {"width": "min", "columns": "name,2", "term_width": 80, "stdout_tty": True}
    ).as_dict()
    assert out["width"] == "content"
    assert out["columns"] == ["name", 2]
    assert out["term_width"] == 80 and out["stdout_tty"] is True


def test_from_mapping_none_means_unset():
    out = TableSettings.from_mapping({"width": None, "columns": None}).as_dict()
    assert out["width"] is None and out["columns"] is None


def test_invalid_values_raise_at_render():
    with pytest.raises(ValueError, match="width must be one of"):
        ListView([{"a": 1}]).render(width="huge", stdout=False)
    with pytest.raises(ValueError, match="line_length"):
        RawView("x").render(line_length=0, stdout=False)


def test_render_normalizes_before_to_text():
    seen = {}

    class Probe(ListView):
        def to_text(self, payload, settings):
            seen.update(settings)
            return ""

    Probe([{"a": 1}]).render(width="auto", columns="a", stdout=False)
    assert seen["width"] == "fit" and seen["columns"] == ["a"]


def test_custom_subclass_settings_default_still_wins():
    class Custom(ListView):
        settings_default = {"format": "json", "my_key": 1}

    out = Custom([{"a": 1}]).render(stdout=False)
    assert '"a": 1' in out  # custom default kept, not replaced by the class


def test_view_option_derived_from_field_metadata():
    assert comp_views.WIDTH.arg_kwargs["choices"] == ["content", "fit", "terminal"]
    assert (
        comp_views.WIDTH.normalize
        is TableSettings.declared()["width"].metadata["normalize"]
    )
    assert comp_views.EXPAND_KEYS.name == "expand_keys"
    assert "format" in ListSettings.declared()
    # three families share the ``format`` dest but not the choices
    assert comp_views.TABLE_FORMAT.arg_kwargs["choices"] == [
        "view",
        "yaml",
        "json",
        "csv",
    ]
    assert comp_views.TEXT_FORMAT.arg_kwargs["choices"] == ["raw", "view"]
    assert comp_views.DATA_FORMAT.arg_kwargs["choices"] == ["json", "yaml"]


def test_text_settings_line_length_parse():
    assert TextSettings.from_mapping({"line_length": "80"}).line_length == 80


# Mixins derived from their view
# ==============================

TABLE_OPTS = {
    "width", "columns", "add_index", "format", "sort_columns", "sort_mode",
    "wrap", "yaml_cells",
}  # fmt: skip


@pytest.mark.parametrize(
    "mixin, expected",
    [
        ("ShowViewMixin", TABLE_OPTS),
        ("ListViewMixin", TABLE_OPTS | {"expand_keys"}),
        ("PprintViewMixin", {"line_length"}),
        ("RawViewMixin", {"line_length"}),
        ("RstViewMixin", {"line_length", "format"}),
        ("MarkdownViewMixin", {"line_length", "format"}),
        ("DataViewMixin", {"format", "compact", "color", "anchors"}),
        (
            "CompositeViewMixin",
            TABLE_OPTS | {"expand_keys", "format_scope", "line_length"},
        ),
    ],
)
def test_mixin_options_derived_from_view_settings(mixin, expected):
    cls = getattr(comp_views, mixin)
    assert set(cls._view_option_map()) == expected


@pytest.mark.parametrize(
    "mixin, view",
    [
        ("ShowViewMixin", ShowView),
        ("ListViewMixin", ListView),
        ("RawViewMixin", RawView),
        ("DataViewMixin", DataView),
    ],
)
def test_mixin_cli_view_comes_from_view(mixin, view):
    assert getattr(comp_views, mixin).meta__cli_view is view


def test_composite_mixin_has_no_cli_view():
    assert not hasattr(comp_views.CompositeViewMixin, "meta__cli_view")


def test_developer_mixin_from_custom_view(capsys):
    from clak import Parser

    class Csvish(ListView):
        def to_text(self, payload, settings):
            return ";".join(str(k) for k in payload[0])

    class CsvishMixin(comp_views.ListViewMixin):
        view = Csvish

    assert "columns" in CsvishMixin._view_option_map()
    assert CsvishMixin.meta__cli_view is Csvish

    class App(CsvishMixin, Parser):
        def cli_run(self, **_):
            return [{"a": 1, "b": 2}]

    App(parse=False, add_help=False).dispatch([])
    assert capsys.readouterr().out.strip() == "a;b"


def test_to_string_emit_render(capsys):
    view = RawView("hello")
    assert view.to_string() == "hello"
    assert capsys.readouterr().out == ""
    assert view.emit() == "hello"
    assert capsys.readouterr().out == "hello\n"
    assert view.render(stdout=False) == "hello"
    assert capsys.readouterr().out == ""
    view.render()
    assert capsys.readouterr().out == "hello\n"


def test_effective_settings_layers():
    view = RawView("x", line_length=40)
    assert view.effective_settings()["line_length"] == 40
    assert view.effective_settings(line_length=10)["line_length"] == 10
    assert RawView("x").effective_settings()["line_length"] == 120
