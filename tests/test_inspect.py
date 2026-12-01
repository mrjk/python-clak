"""Tests for InspectMixin / --cli-inspect."""

import pytest

from clak import ClakInspect, InspectMixin, LoggingOptMixin, Parser, RuntimeOptMixin
from clak.comp.inspect import inspect_env, inspect_mixins, inspect_tree
from clak.core.parser import Command

pytestmark = pytest.mark.tags("unit-tests")


def make_app(prefixes=("MYAPP", "CLAK")):
    class Sub(Parser):
        def cli_run(self, **_):
            return 0

    class App(InspectMixin, LoggingOptMixin, RuntimeOptMixin, Parser):
        class Meta:
            env_prefixes = prefixes

        sub = Command(Sub)

        def cli_run(self, **_):
            return 0

    return App


def test_alias():
    assert ClakInspect is InspectMixin


def run_inspect(capsys, argv, prefixes=("MYAPP", "CLAK")):
    app = make_app(prefixes)(parse=False)
    with pytest.raises(SystemExit) as exc:
        app.dispatch(argv)
    assert exc.value.code == 0
    return capsys.readouterr().out


def test_inspect_env_lists_vars_with_source(capsys, monkeypatch):
    monkeypatch.setenv("CLAK_DEBUG", "0")
    monkeypatch.setenv("MYAPP_COLORS", "0")
    out = run_inspect(capsys, ["--cli-inspect=env"])
    assert "MYAPP_COLORS" in out
    assert "MYAPP_DEBUG" in out
    assert "CLAK_DEBUG" in out
    assert "source: MYAPP_COLORS" in out


def test_inspect_default_is_all(capsys):
    out = run_inspect(capsys, ["--cli-inspect"])
    for section in ("env:", "mixins:", "tree:", "runtime:"):
        assert section in out


def test_inspect_does_not_run_command(capsys):
    app = make_app()(parse=False)
    called = []
    app.cli_run = lambda **_: called.append(1)
    with pytest.raises(SystemExit):
        app.dispatch(["--cli-inspect=tree"])
    assert not called


def test_inspect_rejects_unknown_section():
    app = make_app()(parse=False)
    with pytest.raises(SystemExit) as exc:
        app.dispatch(["--cli-inspect=nope"])
    assert exc.value.code != 0


def test_inspect_mixins_reports_contributions():
    app = make_app()(parse=False)
    classes = {m["class"].rsplit(".", 1)[-1]: m for m in inspect_mixins(app)}
    assert "cli_inspect" in classes["InspectMixin"]["flags"]
    assert "inspect" in " ".join(classes["InspectMixin"]["hooks"])
    assert "verbosity" in classes["LoggingOptMixin"]["flags"]
    assert classes["App"]["commands"] == ["sub"]
    meta = {k: v for m in classes.values() for k, v in m["meta"].items()}
    assert meta["env_prefixes"] == ["MYAPP", "CLAK"]


def test_inspect_env_prefixes_in_report():
    app = make_app(("MYAPP",))(parse=False)
    report = inspect_env(app, env={"MYAPP_DEBUG": "1"})
    assert report["prefixes"] == ["MYAPP"]
    debug = next(v for v in report["vars"] if v["name"] == "DEBUG")
    assert debug["names"] == ["MYAPP_DEBUG"]
    assert (debug["value"], debug["source"]) == (True, "MYAPP_DEBUG")


def test_inspect_tree():
    app = make_app()(parse=False)
    tree = inspect_tree(app)
    root = next(iter(tree.values()))
    assert root["class"] == "App"
    assert [c["class"] for c in root["children"].values()] == ["Sub"]
