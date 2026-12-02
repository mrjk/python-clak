"""``ClakView.to_data``: the machine output shared by json/yaml, envelopes and the API."""

import json

import pytest

from clak.views import (
    ClakView,
    CompositeView,
    DataView,
    ListView,
    MarkdownView,
    PprintView,
    RawView,
    RstView,
    ShowView,
)

pytestmark = pytest.mark.tags("unit-tests")

ROWS = [
    {"name": "bob", "role": "admin", "secret": "x"},
    {"name": "alice", "role": "user", "secret": "y"},
]


class Plain(ClakView):
    def to_text(self, payload, settings):
        return str(payload)


def test_default_returns_payload():
    assert Plain().to_data_view({"a": 1}) == {"a": 1}
    assert Plain({"b": 2}).to_data_view() == {"b": 2}
    assert DataView().to_data_view([1, 2]) == [1, 2]
    assert PprintView().to_data_view({"k": "v"}) == {"k": "v"}


def test_list_view_projects_and_sorts():
    out = ListView(ROWS).to_data_view(columns="name,role", sort_columns="name")
    assert out == [
        {"name": "alice", "role": "user"},
        {"name": "bob", "role": "admin"},
    ]


def test_show_view_projects():
    out = ShowView(ROWS[0]).to_data_view(columns="name")
    assert out == {"name": "bob"}


def test_text_views_return_text():
    assert RawView(None).to_data_view() == ""
    assert RawView(12).to_data_view() == "12"
    assert MarkdownView("# hi").to_data_view() == "# hi"
    assert RstView("hi").to_data_view() == "hi"


def test_cli_json_goes_through_to_data():
    class Totals(ListView):
        def to_data(self, payload, settings):
            return {"count": len(payload), "items": super().to_data(payload, settings)}

    out = json.loads(Totals(ROWS).to_string(format="json", columns="name"))
    assert out == {"count": 2, "items": [{"name": "alice"}, {"name": "bob"}]}


def test_composite_scope_first_and_all():
    view = CompositeView(
        [("users", ListView(ROWS)), ("notes", RawView("done"))],
    )
    first = view.to_data_view(columns="name,role", sort_columns="role")
    assert first == [
        {"name": "bob", "role": "admin"},
        {"name": "alice", "role": "user"},
    ]

    every = view.to_data_view(format_scope="all", columns="name")
    assert every == {
        "sections": [
            {
                "name": "users",
                "kind": "list",
                "data": [{"name": "alice"}, {"name": "bob"}],
            },
            {"name": "notes", "kind": "raw", "data": "done"},
        ]
    }
    dumped = json.loads(
        view.to_string(format="json", format_scope="all", columns="name")
    )
    assert dumped == every


def test_api_formats():
    assert ClakView.api_formats == {"json", "view"}
    assert ListView.api_formats == {"json", "view", "yaml", "csv"}
    assert DataView.api_formats == {"json", "view", "yaml"}
    assert MarkdownView.api_formats == {"json", "view", "raw"}
    assert RawView.api_formats == {"json", "view"}
