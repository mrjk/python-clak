"""Tests for ClakContext attached during dispatch."""

import pytest

from clak import Argument, Command, Parser
from clak.core.context import ClakContext, CliArgs
from clak.runtime.settings import ClakSettings

pytestmark = pytest.mark.tags("unit-tests")


def test_ctx_is_clak_context_with_settings():
    seen = {}

    class App(Parser):
        def cli_run(self, ctx, **_):
            seen["ctx"] = ctx
            seen["type"] = type(ctx)
            return None

    App(parse=False).dispatch([])
    ctx = seen["ctx"]
    assert isinstance(ctx, ClakContext)
    assert seen["type"] is ClakContext
    assert isinstance(ctx.settings, ClakSettings)
    assert ctx.cli_self is not None
    assert ctx.cli_root is not None
    assert ctx.runtime is not None
    assert ctx.facts is not None
    assert ctx.args is not None
    assert isinstance(ctx.plugins, dict)
    assert isinstance(ctx.data, dict)
    assert isinstance(ctx.args, CliArgs)
    assert "runtime" in ctx.as_kwargs()


def test_ctx_is_one_instance_mutated_down_hierarchy():
    seen = {}

    class Child(Parser):
        def cli_run(self, ctx, **_):
            seen["child_ctx"] = ctx
            seen["child_first"] = ctx.cli_first
            seen["child_id"] = id(ctx)

    class App(Parser):
        def cli_group(self, ctx, **_):
            seen["root_ctx"] = ctx
            seen["root_first"] = ctx.cli_first
            seen["root_id"] = id(ctx)

        child = Command(Child)

    App(parse=False).dispatch(["child"])
    assert seen["root_id"] == seen["child_id"]
    assert seen["root_first"] is True
    assert seen["child_first"] is False
    assert seen["root_ctx"] is seen["child_ctx"]


def test_cli_group_receives_unpacked_context_kwargs():
    seen = {}

    class App(Parser):
        name_arg = Argument("--label", default="x")

        def cli_group(self, ctx, cli_root=None, runtime=None, **_):
            seen["cli_root"] = cli_root
            seen["runtime"] = runtime
            seen["ctx"] = ctx

        def cli_run(self, **_):
            return None

    app = App(parse=False)
    app.dispatch([])
    assert seen["ctx"] is app.ctx
    assert seen["cli_root"] is app
    assert seen["runtime"] is seen["ctx"].runtime


def _make_ctx(**over):
    base = dict(
        registry={},
        name="n",
        app_name="a",
        app_proc_name=None,
        cli_self=None,
        cli_root=None,
        cli_depth=1,
        cli_commands=[],
        args=CliArgs(),
        runtime=None,
    )
    base.update(over)
    return ClakContext(**base)


def test_ctx_constructor_defaults_and_unshared_state():
    ctx_a, ctx_b = _make_ctx(), _make_ctx()
    assert ctx_a.cli_first is True
    assert ctx_a.cli_last is False
    assert ctx_a.cli_index == 0
    assert ctx_a.cli_state is None and ctx_a.cli_parent is None
    ctx_a.cli_parents.append("x")
    ctx_a.cli_hooks["h"] = 1
    assert ctx_b.cli_parents == [] and ctx_b.cli_hooks == {}
    # Same keys as before the dataclass conversion.
    assert set(ctx_a.as_kwargs()) >= {"registry", "args", "cli_index", "plugins"}
    assert ctx_a.unknown_attr is None


def test_ctx_copies_data_and_plugins():
    data, plugins = {"k": 1}, {"p": 2}
    ctx = _make_ctx(data=data, plugins=plugins)
    assert ctx.data == data and ctx.data is not data
    assert ctx.plugins == plugins and ctx.plugins is not plugins


def test_ctx_argument_name_is_reserved():
    class App(Parser):
        ctx = Argument(default="x")

        def cli_run(self, ctx, **_):
            return None

    with pytest.raises(SystemExit):
        App(parse=False).dispatch([])
    with pytest.raises(TypeError, match="reserved"):
        app = App(parse=False)
        app.cli_execute({"ctx": "x"})


def test_cli_parent_is_parent_of_visited_node():
    seen = {}

    class Leaf(Parser):
        def cli_run(self, ctx, **_):
            seen["leaf"] = ctx.cli_parent

    class Grp(Parser):
        def cli_group(self, ctx, **_):
            seen["grp"] = ctx.cli_parent

        leaf = Command(Leaf)

    class App(Parser):
        def cli_group(self, ctx, **_):
            seen["root"] = ctx.cli_parent

        grp = Command(Grp)

    app = App(parse=False)
    app.dispatch(["grp", "leaf"])
    assert seen["root"] is None
    assert seen["grp"] is not None and seen["grp"].parent is None
    assert seen["leaf"] is not None and seen["leaf"] is not seen["grp"]


def test_cli_execute_seeds_plugins_before_hooks():
    seen = {}

    class Hooked:
        def cli_hook__peek(self, instance, ctx, **_):
            seen["api"] = ctx.plugins.get("api")

    class App(Hooked, Parser):
        def cli_run(self, ctx, **_):
            return None

    app = App(parse=False)
    seed = {"api": {"method": "GET"}}
    app.cli_execute(args=app.parse_args([]).__dict__, plugins=seed)
    assert seen["api"] == {"method": "GET"}
    assert app.ctx.plugins is not seed


def test_clak_error_status():
    from clak.exception import ClakParseError, ClakUserError

    assert ClakUserError("x").status is None
    assert ClakUserError("x", status=409).status == 409
    assert ClakParseError("x", status=422).status == 422


def test_plain_command_does_not_import_views():
    """A command without a view must not pull in the clak.views package."""
    import subprocess
    import sys
    import textwrap

    code = textwrap.dedent(
        """
        import sys
        from clak import Parser

        class App(Parser):
            def cli_run(self, **_):
                return {"a": 1}

        sys.argv = ["app"]
        App()
        print("clak.views.base" in sys.modules)
        """
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "False"
