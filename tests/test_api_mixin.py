"""HTTP API: routes, placement, decoding, views, status codes, auth, drivers."""

import argparse
import builtins
import sys

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from clak import (  # noqa: E402
    ApiDeleteMixin,
    ApiEndpointMixin,
    ApiError,
    ApiGetMixin,
    ApiPatchMixin,
    ApiPostMixin,
    ApiServeCmd,
    ApiServerMixin,
    Argument,
    ClakUserError,
    Command,
    ListViewMixin,
    LoggingOptMixin,
    MarkdownViewMixin,
    Parser,
    RuntimeOptMixin,
)
from clak.comp.api import API_DRIVERS, ApiAuth, ApiDriver  # noqa: E402
from clak.comp.ui import ui_session  # noqa: E402
from clak.exception import ConfigurationError  # noqa: E402
from clak.views import ClakView, CompositeView, ListView, RawView  # noqa: E402

pytestmark = pytest.mark.tags("unit-tests")

DB = {}


@pytest.fixture(autouse=True)
def _db():
    DB.clear()
    DB.update(
        {
            "bob": {"name": "bob", "role": "admin", "password_hash": "x"},
            "alice": {"name": "alice", "role": "user", "password_hash": "y"},
        }
    )


# The REST resource of the docs
# ============================


class UsersList(ApiGetMixin, ListViewMixin, Parser):
    "List users"

    role = Argument("--role", default=None)

    class Meta:
        api_path = "/users"
        view_columns = ("name", "role")

    def cli_run(self, ctx, **_):
        role = ctx.args.role
        return [u for u in DB.values() if role is None or u["role"] == role]


class UsersMe(ApiGetMixin, Parser):
    class Meta:
        api_path = "/users/me"

    def cli_run(self, ctx, **_):
        return {"me": True}


class UsersShow(ApiGetMixin, Parser):
    "Show one user"

    name = Argument("name")

    class Meta:
        api_path = "/users/{name}"

    def cli_run(self, ctx, **_):
        user = DB.get(ctx.args.name)
        if user is None:
            raise ClakUserError(f"No such user: {ctx.args.name}", status=404)
        return user


class UsersAdd(ApiPostMixin, Parser):
    "Add a user"

    name = Argument("name")
    role = Argument("--role", default="user")

    class Meta:
        api_path = "/users"

    def cli_run(self, ctx, **_):
        DB[ctx.args.name] = {"name": ctx.args.name, "role": ctx.args.role}
        return DB[ctx.args.name]


class UsersUpdate(ApiPatchMixin, Parser):
    "Change a user"

    name = Argument("name")
    role = Argument("--role")

    class Meta:
        api_path = "/users/{name}"

    def cli_run(self, ctx, **_):
        DB[ctx.args.name]["role"] = ctx.args.role
        return DB[ctx.args.name]


class UsersRemove(ApiDeleteMixin, Parser):
    "Remove a user"

    name = Argument("name")

    class Meta:
        api_path = "/users/{name}"

    def cli_run(self, ctx, **_):
        DB.pop(ctx.args.name)


class Users(Parser):
    "Manage users"

    list = Command(UsersList)
    me = Command(UsersMe)
    show = Command(UsersShow)
    add = Command(UsersAdd)
    update = Command(UsersUpdate)
    rm = Command(UsersRemove)


# Other commands
# ============================


class Echo(ApiEndpointMixin, Parser):
    "Echo the parameters"

    group = Argument("group")
    name = Argument("name")
    count = Argument("--count", type=int, default=1)
    force = Argument("--force", action="store_true")
    cache = Argument("--cache", action=argparse.BooleanOptionalAction, default=None)
    verbose = Argument("-V", "--verbose-level", action="count", default=0)
    tag = Argument("--tag", action="append")
    extra = Argument("extra", nargs="*")

    def cli_run(self, ctx, **_):
        return {k: v for k, v in vars(ctx.args).items() if not k.startswith("_")}


class Hidden(Parser):
    def cli_run(self, ctx, **_):
        return "secret"


class Boom(ApiEndpointMixin, Parser):
    def cli_run(self, ctx, **_):
        raise ClakUserError("nope")


class Teapot(ApiEndpointMixin, Parser):
    def cli_run(self, ctx, **_):
        raise ApiError(418, "short and stout")


class Crash(ApiEndpointMixin, Parser):
    def cli_run(self, ctx, **_):
        raise RuntimeError("internal details")


class Quit(ApiEndpointMixin, Parser):
    def cli_run(self, ctx, **_):
        self.cli_exit(0)


class Ask(ApiEndpointMixin, Parser):
    def cli_run(self, ctx, **_):
        return ui_session(ctx).confirm("Sure?")


class Gen(ApiEndpointMixin, Parser):
    def cli_run(self, ctx, **_):
        return (i for i in range(3))


class Peek(ApiEndpointMixin, Parser):
    def cli_run(self, ctx, **_):
        api = ctx.plugins["api"]
        return {"method": api["method"], "path": api["path"], "ui": ctx.interactive}


class Accepted(ApiPostMixin, Parser):
    class Meta:
        api_status = 202

    def cli_run(self, ctx, **_):
        return {"queued": True}


class Daily(Parser):
    def cli_run(self, ctx, **_):
        return "daily"


class Purge(Parser):
    class Meta:
        api_expose = False

    def cli_run(self, ctx, **_):
        return "purged"


class Reports(Parser):
    "Reports"

    org = Argument("--org", default=None)

    class Meta:
        api_expose = True
        api_method = "POST"

    daily = Command(Daily)
    purge = Command(Purge)


class Cat(ApiGetMixin, Parser):
    file = Argument("file")

    class Meta:
        api_path = "/files/{file:path}"

    def cli_run(self, ctx, **_):
        return ctx.args.file


class Token(ApiEndpointMixin, Parser):
    class Meta:
        api_method = ("GET", "DELETE")

    def cli_run(self, ctx, **_):
        return "token"


class Search(ApiGetMixin, Parser):
    term = Argument("term", api="query")
    token = Argument("--token", api="path")
    debug_dump = Argument("--debug-dump", api=False)

    def cli_run(self, ctx, **_):
        return [ctx.args.term, ctx.args.token, ctx.args.debug_dump]


class Doc(ApiGetMixin, MarkdownViewMixin, Parser):
    def cli_run(self, ctx, **_):
        return "# Title"


class Usage(ApiGetMixin, Parser):
    class Meta:
        class cli_view(ClakView):  # noqa: N801
            def to_text(self, payload, settings):
                return f"{sum(payload)} bytes"

            def to_data(self, payload, settings):
                return {"total": sum(payload), "items": payload}

    def cli_run(self, ctx, **_):
        return [1, 2]


class Report(ApiGetMixin, Parser):
    def cli_run(self, ctx, **_):
        rows = [{"name": "b", "n": 2}, {"name": "a", "n": 1}]
        return CompositeView([("rows", ListView(rows)), ("note", RawView("ok"))])


class App(LoggingOptMixin, RuntimeOptMixin, ApiServerMixin, Parser):
    "Demo app"

    users = Command(Users)
    echo = Command(Echo)
    hidden = Command(Hidden)
    boom = Command(Boom)
    teapot = Command(Teapot)
    crash = Command(Crash)
    quit = Command(Quit)
    ask = Command(Ask)
    gen = Command(Gen)
    peek = Command(Peek)
    accepted = Command(Accepted)
    reports = Command(Reports)
    cat = Command(Cat)
    token = Command(Token)
    search = Command(Search)
    doc = Command(Doc)
    usage = Command(Usage)
    report = Command(Report)
    serve = Command(ApiServeCmd)


@pytest.fixture(scope="module")
def app():
    return App(parse=False)


@pytest.fixture(scope="module")
def client(app):
    return TestClient(app.api_app())


def routes_of(app):
    return {(r.method, r.path) for r in app.api_routes()}


# Routes
# ============================


def test_routes(app):
    assert routes_of(app) == {
        ("GET", "/users"),
        ("GET", "/users/me"),
        ("GET", "/users/{name}"),
        ("POST", "/users"),
        ("PATCH", "/users/{name}"),
        ("DELETE", "/users/{name}"),
        ("GET", "/echo/{group}/{name}"),
        ("GET", "/boom"),
        ("GET", "/teapot"),
        ("GET", "/crash"),
        ("GET", "/quit"),
        ("GET", "/ask"),
        ("GET", "/gen"),
        ("GET", "/peek"),
        ("POST", "/accepted"),
        ("POST", "/reports/daily"),
        ("GET", "/files/{file:path}"),
        ("GET", "/token"),
        ("DELETE", "/token"),
        ("GET", "/search/{token}"),
        ("GET", "/doc"),
        ("GET", "/usage"),
        ("GET", "/report"),
    }


def test_fixed_paths_come_first(app):
    paths = [r.path for r in app.api_routes()]
    assert paths.index("/users/me") < paths.index("/users/{name}")


def test_quick_start_get(client):
    res = client.get("/echo/g/bob", params={"count": "3"})
    assert res.status_code == 200
    assert res.json()["count"] == 3
    assert res.json()["group"] == "g"


@pytest.mark.parametrize(
    ("method", "path", "status", "body"),
    [
        ("GET", "/users?role=admin", 200, None),
        ("GET", "/users/bob", 200, None),
        ("POST", "/users", 201, {"name": "carol", "role": "admin"}),
        ("PATCH", "/users/bob", 200, {"role": "user"}),
        ("DELETE", "/users/bob", 204, None),
    ],
)
def test_rest_resource(client, method, path, status, body):
    res = client.request(method, path, json=body)
    assert res.status_code == status, res.text
    if method == "GET" and path.startswith("/users?"):
        assert res.json() == [{"name": "bob", "role": "admin"}]
    if method == "POST":
        assert DB["carol"] == {"name": "carol", "role": "admin"}
    if method == "PATCH":
        assert DB["bob"]["role"] == "user"
    if method == "DELETE":
        assert "bob" not in DB and res.content == b""


def test_fixed_path_wins(client):
    assert client.get("/users/me").json() == {"me": True}


def test_wrong_method_is_405(client):
    assert client.put("/users/bob").status_code == 405


def test_hidden_command_not_served(client):
    assert client.get("/hidden").status_code == 404


def test_group_expose_and_inherited_method(client):
    assert client.post("/reports/daily", json={"org": "acme"}).json() == "daily"
    assert client.post("/reports/purge").status_code == 404


def test_several_methods(client):
    assert client.get("/token").json() == "token"
    assert client.delete("/token").json() == "token"


def test_path_converter(client):
    assert client.get("/files/etc/hosts").json() == "etc/hosts"


def test_api_prefix():
    class Prefixed(ApiServerMixin, Parser):
        class Meta:
            api_prefix = "/api/v1/"

        echo = Command(Echo)
        users = Command(Users)

    paths = {r.path for r in Prefixed(parse=False).api_routes()}
    assert "/api/v1/echo/{group}/{name}" in paths
    assert "/api/v1/users/{name}" in paths


def test_method_precedence():
    class Own(ApiPostMixin, Parser):
        class Meta:
            api_method = "PUT"

        def cli_run(self, ctx, **_):
            return None

    class Mixin(ApiPostMixin, Parser):
        def cli_run(self, ctx, **_):
            return None

    class Plain(ApiEndpointMixin, Parser):
        def cli_run(self, ctx, **_):
            return None

    class Group(ApiDeleteMixin, Parser):
        class Meta:
            api_method = "PATCH"

        own = Command(Own)
        mixin = Command(Mixin)
        plain = Command(Plain)

    class Root(ApiServerMixin, Parser):
        group = Command(Group)

    assert routes_of(Root(parse=False)) == {
        ("PATCH", "/group"),
        ("PUT", "/group/own"),
        ("POST", "/group/mixin"),
        ("PATCH", "/group/plain"),
    }


def test_expose_false_overrides_mixin():
    class Off(ApiEndpointMixin, Parser):
        class Meta:
            api_expose = False

        def cli_run(self, ctx, **_):
            return None

    class Root(ApiServerMixin, Parser):
        off = Command(Off)

    assert Root(parse=False).api_routes() == []


# Startup errors
# ============================


def _root_with(cmd):
    class Root(ApiServerMixin, Parser):
        one = Command(cmd)

    return Root(parse=False)


def test_duplicate_routes_are_an_error():
    class A(ApiGetMixin, Parser):
        name = Argument("name")

        class Meta:
            api_path = "/x/{name}"

        def cli_run(self, ctx, **_):
            return None

    class B(ApiGetMixin, Parser):
        ident = Argument("ident")

        class Meta:
            api_path = "/x/{ident}"

        def cli_run(self, ctx, **_):
            return None

    class Root(ApiServerMixin, Parser):
        a = Command(A)
        b = Command(B)

    with pytest.raises(ConfigurationError, match="Two commands serve GET"):
        Root(parse=False).api_routes()


@pytest.mark.parametrize(
    ("kwargs", "meta", "match"),
    [
        ({}, {"api_path": "/x/{nope}"}, "names unknown arguments"),
        ({"api": "path"}, {"api_path": "/x"}, "missing from api_path"),
        ({"api": "body"}, {}, "have no body"),
        ({"api": "nowhere"}, {}, "Invalid API location"),
        ({}, {"api_params": {"bogus": "query"}}, "unknown arguments"),
        ({"nargs": "*", "api": "path"}, {}, "cannot be a path parameter"),
    ],
)
def test_invalid_configs(kwargs, meta, match):
    class Bad(ApiGetMixin, Parser):
        value = Argument("--value", **kwargs)
        Meta = type("Meta", (), meta)

        def cli_run(self, ctx, **_):
            return None

    with pytest.raises(ConfigurationError, match=match):
        _root_with(Bad).api_routes()


# Placement
# ============================


def _locations(app, method, path):
    route = next(r for r in app.api_routes() if (r.method, r.path) == (method, path))
    return {p.dest: p.location for p in route.params}


def test_default_placement_get(app):
    locs = _locations(app, "GET", "/echo/{group}/{name}")
    assert locs["group"] == locs["name"] == "path"
    assert locs["count"] == locs["tag"] == locs["extra"] == "query"


def test_default_placement_post(app):
    assert _locations(app, "POST", "/users") == {"name": "body", "role": "body"}


def test_template_decides(app):
    assert _locations(app, "PATCH", "/users/{name}") == {
        "name": "path",
        "role": "body",
    }


def test_api_kwarg_placement(app):
    assert _locations(app, "GET", "/search/{token}") == {
        "term": "query",
        "token": "path",
    }


def test_meta_overrides_api_kwarg():
    class Moved(ApiPostMixin, Parser):
        term = Argument("--term", api="body")
        debug = Argument("--debug")

        class Meta:
            api_params = {"term": "query"}
            api_exclude = ("debug",)

        def cli_run(self, ctx, **_):
            return None

    route = _root_with(Moved).api_routes()[0]
    assert {p.dest: p.location for p in route.params} == {"term": "query"}


def test_clak_flags_hidden_group_options_kept(app):
    locs = _locations(app, "POST", "/reports/daily")
    assert locs == {"org": "body"}


def test_view_options_are_query_even_on_post():
    class Add(ApiPostMixin, ListViewMixin, Parser):
        name = Argument("--name")

        def cli_run(self, ctx, **_):
            return [{"name": ctx.args.name}]

    route = _root_with(Add).api_routes()[0]
    locs = {p.dest: p.location for p in route.params}
    assert locs["name"] == "body"
    assert locs["columns"] == locs["format"] == "query"
    assert "verbosity" not in locs


# Value encoding
# ============================


def test_query_value_encoding(client):
    res = client.get(
        "/echo/g/n?force&cache=false&verbose=2&tag=a&tag=b&extra=x&extra=y"
    )
    data = res.json()
    assert res.status_code == 200, res.text
    assert data["force"] is True
    assert data["cache"] is False
    assert data["verbose"] == 2
    assert data["tag"] == ["a", "b"]
    assert data["extra"] == ["x", "y"]


@pytest.mark.parametrize("word", ["false", "0", "no", "off"])
def test_query_false_words(client, word):
    assert client.get(f"/echo/g/n?force={word}").json()["force"] is False


def test_body_value_encoding():
    class Post(ApiPostMixin, Parser):
        count = Argument("--count", type=int)
        force = Argument("--force", action="store_true")
        tag = Argument("--tag", action="append")
        items = Argument("--items", nargs="+")

        def cli_run(self, ctx, **_):
            return vars(ctx.args)

    client = TestClient(_root_with(Post).api_app())
    res = client.post(
        "/one",
        json={"count": 3, "force": True, "tag": ["a", "b"], "items": ["x", "y"]},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    assert (data["count"], data["force"]) == (3, True)
    assert data["tag"] == ["a", "b"] and data["items"] == ["x", "y"]


@pytest.mark.parametrize(
    "path",
    [
        "/echo/g/n?bogus=1",  # unknown name
        "/echo/g/n?count=x",  # rejected by the parser
        "/echo/g/n?count=1&count=2",  # repeated single value
        "/echo/g/n?force=maybe",  # bad flag
        "/echo/g/n?group=other",  # path parameter in the query
        "/echo/g/n?help=1",  # help is not a parameter
        "/echo/g/n?verbose=101",  # counter above MAX_COUNT
        "/echo/g/n?verbose=-1",  # negative counter
        "/echo/g/n?verbosity=3",  # clak flag hidden
        "/echo/g/n?__cli_self__=x",  # internal dest
    ],
)
def test_invalid_queries_are_422(client, path):
    assert client.get(path).status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {"role": "admin"},  # missing required name
        {"name": None},
        {"name": "x", "bogus": 1},
        {"name": ["a", "b"]},
        [1, 2],
    ],
)
def test_invalid_bodies_are_422(client, body):
    assert client.post("/users", json=body).status_code == 422


def test_invalid_json_is_422(client):
    res = client.post(
        "/users", content=b"{nope", headers={"content-type": "application/json"}
    )
    assert res.status_code == 422


def test_view_option_in_body_is_422():
    class Add(ApiPostMixin, ListViewMixin, Parser):
        def cli_run(self, ctx, **_):
            return []

    client = TestClient(_root_with(Add).api_app())
    assert client.post("/one", json={"columns": "x"}).status_code == 422


def test_body_ignored_on_get(client):
    assert client.request("GET", "/users/bob", json={"x": 1}).status_code == 200


# Responses and views
# ============================


def test_list_view_to_data_with_query_options(client):
    res = client.get("/users?columns=name&sort_columns=name")
    assert res.json() == [{"name": "alice"}, {"name": "bob"}]


def test_custom_to_data(client):
    assert client.get("/usage").json() == {"total": 3, "items": [1, 2]}
    res = client.get("/usage", headers={"accept": "text/plain"})
    assert res.text == "3 bytes\n"
    assert res.headers["content-type"].startswith("text/plain")


def test_composite_primary_section(client):
    assert client.get("/report").json() == [
        {"name": "a", "n": 1},
        {"name": "b", "n": 2},
    ]


def test_format_param_and_accept(client):
    csv = client.get("/users?format=csv&columns=name")
    assert csv.headers["content-type"].startswith("text/csv")
    assert csv.text.splitlines()[0] == "name"
    text = client.get("/users", headers={"accept": "text/plain"})
    assert "alice" in text.text and "\x1b[" not in text.text
    # ?format= wins over Accept
    res = client.get("/users?format=json", headers={"accept": "text/plain"})
    assert res.json()[0]["name"] == "alice"


def test_yaml_response(client):
    pytest.importorskip("yaml")
    res = client.get("/users", headers={"accept": "application/yaml"})
    assert res.headers["content-type"].startswith("application/yaml")
    assert "- name: alice" in res.text


def test_markdown_source(client):
    res = client.get("/doc", headers={"accept": "text/markdown"})
    assert res.text == "# Title\n"
    assert client.get("/doc?format=raw").text == "# Title\n"
    assert client.get("/doc").json() == "# Title"
    assert client.get("/doc", headers={"accept": "text/x-rst"}).status_code == 406


def test_not_acceptable(client):
    assert client.get("/peek", headers={"accept": "text/plain"}).status_code == 406
    assert client.get("/users", headers={"accept": "text/markdown"}).status_code == 406
    assert client.get("/peek", headers={"accept": "*/*"}).status_code == 200


def test_iterator_result(client):
    assert client.get("/gen").json() == [0, 1, 2]


# Status codes
# ============================


def test_status_codes(client):
    assert client.post("/accepted").status_code == 202
    assert client.get("/boom").status_code == 400
    assert client.get("/boom").json() == {"detail": "nope"}
    assert client.get("/users/nobody").status_code == 404
    assert client.get("/users/nobody").json() == {"detail": "No such user: nobody"}
    assert client.get("/teapot").status_code == 418


def test_crash_is_500_without_details(client):
    res = client.get("/crash")
    assert res.status_code == 500
    assert "internal details" not in res.text


def test_cli_exit_zero_is_200(client):
    assert client.get("/quit").status_code == 200


def test_prompt_fails_with_400(client):
    res = client.get("/ask")
    assert res.status_code == 400
    assert "HTTP API" in res.json()["detail"]


def test_api_context(client):
    assert client.get("/peek").json() == {
        "method": "GET",
        "path": "/peek",
        "ui": False,
    }


# Auth, docs, drivers
# ============================


def test_basic_auth(app):
    c = TestClient(app.api_app(ApiAuth("u", "p")))
    assert c.get("/users/bob").status_code == 401
    assert c.get("/users/bob", auth=("u", "bad")).status_code == 401
    assert c.get("/users/bob", auth=("u", "p")).status_code == 200


def test_auth_needs_both(app):
    with pytest.raises(ClakUserError):
        app.api_auth(user="u")


def test_openapi_parameters(client):
    spec = client.get("/openapi.json").json()
    show = spec["paths"]["/users/{name}"]["get"]
    assert show["summary"] == "Show one user"
    assert show["parameters"][0] == {
        "name": "name",
        "in": "path",
        "required": True,
        "schema": {"type": "string"},
    }
    echo = {
        p["name"]: p for p in spec["paths"]["/echo/{group}/{name}"]["get"]["parameters"]
    }
    assert echo["count"]["schema"] == {"type": "integer", "default": 1}
    assert echo["tag"]["schema"]["type"] == "array"
    assert echo["force"]["schema"]["type"] == "boolean"
    add = spec["paths"]["/users"]["post"]["requestBody"]
    schema = add["content"]["application/json"]["schema"]
    assert schema["required"] == ["name"]
    assert schema["properties"]["role"]["default"] == "user"
    assert "/files/{file}" in spec["paths"]


def test_docs_can_be_disabled(app):
    c = TestClient(app.api_app(docs=False))
    assert c.get("/openapi.json").status_code == 404
    assert c.get("/docs").status_code == 404
    assert c.get("/users/bob").status_code == 200


def test_custom_driver(monkeypatch):
    seen = {}

    class Fake(ApiDriver):
        def build(self, server, routes, auth, docs=True):
            route = next(r for r in routes if r.path == "/users/{name}")
            params = server.api_decode(route, {"name": "bob"}, [], None)
            seen["res"] = server.api_call(route, params)
            return "app"

        def run(self, app, host, port):
            seen["run"] = (app, host, port)

    class Custom(App):
        class Meta:
            api_driver = "fake"

    monkeypatch.setitem(API_DRIVERS, "fake", Fake)
    Custom(parse=False).api_serve(host="h", port=1)
    assert seen["run"] == ("app", "h", 1)
    assert seen["res"].status == 200
    assert '"name": "bob"' in seen["res"].content


def test_serve_cmd_starts_driver(monkeypatch):
    calls = {}

    class Fake(ApiDriver):
        def build(self, server, routes, auth, docs=True):
            calls["auth"] = auth
            return "app"

        def run(self, app, host, port):
            calls["run"] = (host, port)

    class Custom(App):
        class Meta:
            api_driver = "fake"

    monkeypatch.setitem(API_DRIVERS, "fake", Fake)
    Custom(parse=False).dispatch(
        ["serve", "--host", "0.0.0.0", "--port", "9"]
        + ["--auth-user", "u", "--auth-password", "p"]
    )
    assert calls["run"] == ("0.0.0.0", 9)
    assert calls["auth"].user == "u"


def test_missing_extra(monkeypatch, app):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("fastapi"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(ClakUserError) as exc:
        app.api_app()
    assert "mrjk.clak[api]" in exc.value.advice


def test_cli_still_works(capsys):
    App(parse=False).dispatch(["users", "list", "--role", "admin"])
    assert "bob" in capsys.readouterr().out


# Review regressions
# ============================


def test_flag_like_values_are_values(client):
    """A value starting with ``-`` is data, never a flag."""
    if sys.version_info < (3, 12):  # intermixed parse mishandles ``--``
        assert client.get("/echo/g/--help").status_code == 422
        assert client.get("/echo/g/n?tag=-t").json()["tag"] == ["-t"]
        return
    data = client.get("/echo/g/--help").json()
    assert data["name"] == "--help"
    data = client.get("/echo/g/-5?extra=-x&extra=y&tag=-t").json()
    assert (data["name"], data["extra"], data["tag"]) == ("-5", ["-x", "y"], ["-t"])


def test_short_only_option_values_kept():
    class Opt(ApiGetMixin, Parser):
        s = Argument("-s")
        t = Argument("-t", action="append")

        def cli_run(self, ctx, **_):
            return [ctx.args.s, ctx.args.t]

    client = TestClient(_root_with(Opt).api_app())
    assert client.get("/one?s==abc&t=").json() == ["=abc", [""]]
    assert client.get("/one?s=").json() == ["", None]
    assert client.get("/one?s=-x&t=-y").json() == ["-x", ["-y"]]


def test_counter_is_capped():
    class Cnt(ApiPostMixin, Parser):
        v = Argument("-v", action="count", default=0)

        def cli_run(self, ctx, **_):
            return ctx.args.v

    client = TestClient(_root_with(Cnt).api_app())
    assert client.post("/one", json={"v": 100}).json() == 100
    assert client.post("/one", json={"v": 10**9}).status_code == 422


def test_positional_gap_is_422():
    class Pos(ApiGetMixin, Parser):
        a = Argument("a", nargs="?", default="A")
        b = Argument("b", nargs="?", default="B")

        def cli_run(self, ctx, **_):
            return [ctx.args.a, ctx.args.b]

    client = TestClient(_root_with(Pos).api_app())
    res = client.get("/one?b=x")
    assert res.status_code == 422
    assert "'a'" in res.json()["detail"]
    assert client.get("/one?a=x").json() == ["x", "B"]
    assert client.get("/one?a=x&b=y").json() == ["x", "y"]


def test_positional_gap_before_fixed_count_is_fine():
    class Pos(ApiGetMixin, Parser):
        a = Argument("a", nargs="?", default="A")
        b = Argument("b")

        def cli_run(self, ctx, **_):
            return [ctx.args.a, ctx.args.b]

    client = TestClient(_root_with(Pos).api_app())
    assert client.get("/one/x").json() == ["A", "x"]


def test_format_param_not_sent_to_parser(client):
    """``?format=`` picks the response even when the CLI choices differ."""
    assert client.get("/doc?format=json").json() == "# Title"
    assert client.get("/doc?format=view").status_code == 200


def test_unsafe_method_never_406_after_running():
    calls = []

    class Make(ApiPostMixin, Parser):
        def cli_run(self, ctx, **_):
            calls.append(1)
            return {"ok": True}

    client = TestClient(_root_with(Make).api_app())
    res = client.post("/one", headers={"accept": "text/csv"})
    assert res.status_code == 201
    assert res.json() == {"ok": True}


def test_static_view_406_before_running():
    calls = []

    class Make(ApiPostMixin, MarkdownViewMixin, Parser):
        def cli_run(self, ctx, **_):
            calls.append(1)
            return "# x"

    client = TestClient(_root_with(Make).api_app())
    assert client.post("/one", headers={"accept": "text/csv"}).status_code == 406
    assert calls == []


def test_cli_exit_zero_follows_route_status():
    class Bye(ApiDeleteMixin, Parser):
        def cli_run(self, ctx, **_):
            self.cli_exit(0)

    client = TestClient(_root_with(Bye).api_app())
    assert client.delete("/one").status_code == 204


def test_cwd_restored_after_request(tmp_path):
    import os

    class Move(ApiGetMixin, Parser):
        def cli_run(self, ctx, **_):
            os.chdir(tmp_path)
            return ctx.plugins["work_dir"]

    before = os.getcwd()
    client = TestClient(_root_with(Move).api_app())
    assert client.get("/one").json() == before
    assert os.getcwd() == before


def test_lock_is_per_server():
    a, b = _root_with(Gen), _root_with(Gen)
    assert a._api_lock is a._api_lock
    assert a._api_lock is not b._api_lock


def test_docs_need_auth_when_auth_is_set(app):
    c = TestClient(app.api_app(ApiAuth("u", "p")))
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert c.get(path).status_code == 401, path
        assert c.get(path, auth=("u", "p")).status_code == 200, path
    assert "/users/{name}" in c.get("/openapi.json", auth=("u", "p")).json()["paths"]


def test_body_size_limit():
    class Big(ApiPostMixin, Parser):
        name = Argument("name", api="body")

        def cli_run(self, ctx, **_):
            return len(ctx.args.name)

    class Root(ApiServerMixin, Parser):
        one = Command(Big)

        class Meta:
            api_max_body = 64

    client = TestClient(Root(parse=False).api_app())
    assert client.post("/one", json={"name": "x"}).json() == 1
    assert client.post("/one", json={"name": "x" * 100}).status_code == 413
    chunked = client.post("/one", content=iter([b'{"name": "', b"x" * 100, b'"}']))
    assert chunked.status_code == 413
