"""HTTP API: serve a clak command tree as a REST API.

- :class:`ApiServerMixin` goes on the **root** app. It finds the exposed
  commands, decodes requests, runs them and starts a server through a
  pluggable *driver* (``fastapi`` ships; register others in ``API_DRIVERS``).
- :class:`ApiEndpointMixin` exposes one command (``GET`` unless configured);
  :class:`ApiGetMixin`, :class:`ApiPostMixin`, :class:`ApiPutMixin`,
  :class:`ApiPatchMixin` and :class:`ApiDeleteMixin` also set the method.
  ``Meta.api_expose = True`` on a group exposes every command below it.
- :class:`ApiServeCmd` is a ready-made ``serve`` subcommand.

Mapping: ``app users show bob`` becomes ``GET /users/show/{name}``. Each
argparse argument is one parameter named after its ``dest``, in the path,
the query string or the JSON body (``Argument(api=...)``,
``Meta.api_params``). The command's own parser validates every request. The
response is the command's result as its view exports it (``to_data``), or
the view's text when the client asks for it.

Example::

    class Add(ApiPostMixin, Parser):
        name = Argument("name")
        def cli_run(self, ctx, **_):
            return {"added": ctx.args.name}

    class App(ApiServerMixin, Parser):
        add = Command(Add)
        serve = Command(ApiServeCmd)

See ``docs/content/documentations/api.md`` for the full reference.
"""

import argparse
import json
import logging
import os
import re
import secrets
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from clak import _optional
from clak.common import UI_SETTINGS_KEY
from clak.comp._base import MixinBase
from clak.core.argp import format_argument_error
from clak.core.argp.actions import HelpAllAction
from clak.core.descriptors import Argument, MetaSetting
from clak.core.nodes import NOT_SET
from clak.core.parser import Parser
from clak.exception import (
    ApiError,
    ClakParseError,
    ClakUserError,
    ConfigurationError,
)

logger = logging.getLogger(__name__)

__all__ = [
    "API_DRIVERS",
    "ApiAuth",
    "ApiDeleteMixin",
    "ApiDriver",
    "ApiEndpointMixin",
    "ApiError",
    "ApiGetMixin",
    "ApiParam",
    "ApiPatchMixin",
    "ApiPostMixin",
    "ApiPutMixin",
    "ApiResponse",
    "ApiRoute",
    "ApiServeCmd",
    "ApiServerMixin",
    "FastApiDriver",
]

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_METHOD = "GET"

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
BODY_METHODS = frozenset({"POST", "PUT", "PATCH"})
LOCATIONS = ("path", "query", "body")
VIEW_PARAM = "view"  # ``clak_api`` marker of view options (always query)

_TRUE_WORDS = frozenset({"", "true", "1", "yes", "on"})
_FALSE_WORDS = frozenset({"false", "0", "no", "off"})
_PLACEHOLDER_RE = re.compile(r"\{(\w+)(?::\w+)?\}")

JSON_TYPE = "application/json"
# Response formats and the media types that ask for them (``Accept``).
_MEDIA_FORMATS = {
    "application/json": "json",
    "text/plain": "view",
    "application/yaml": "yaml",
    "application/x-yaml": "yaml",
    "text/yaml": "yaml",
    "text/csv": "csv",
    "text/markdown": "raw",
    "text/x-rst": "raw",
}
_FORMAT_TYPES = {
    "json": JSON_TYPE,
    "view": "text/plain; charset=utf-8",
    "yaml": "application/yaml",
    "csv": "text/csv; charset=utf-8",
}
# ``raw`` source text media type, per view ``section_kind``.
_RAW_TYPES = {
    "markdown": "text/markdown; charset=utf-8",
    "rst": "text/x-rst; charset=utf-8",
}


# Data model
# ============================


@dataclass
class ApiParam:
    """One API parameter: an argparse action and where it is read from.

    ``kind`` is ``scalar``, ``flag`` (true/false), ``count`` (an integer)
    or ``list``; ``view`` marks the view options (response shaping).
    """

    dest: str
    location: str
    kind: str
    action: argparse.Action
    required: bool = False
    view: bool = False

    @property
    def positional(self) -> bool:
        """True for a positional argument (no option string)."""
        return not self.action.option_strings


@dataclass
class ApiRoute:
    """One endpoint: a method and a path served by a command."""

    method: str
    path: str  # URL path template, prefix included, e.g. "/users/{name}"
    node: Any  # command node
    tokens: list[str]  # argv tokens leading to the node, e.g. ["users", "add"]
    params: list[ApiParam] = field(default_factory=list)
    status: int | None = None  # Meta.api_status

    def param(self, dest: str) -> ApiParam | None:
        """The parameter named *dest*, or None."""
        for param in self.params:
            if param.dest == dest:
                return param
        return None

    @property
    def summary(self) -> str:
        """Short endpoint label: the command help, else the command path."""
        return getattr(self.node, "command_help", None) or " ".join(self.tokens)

    @property
    def description(self) -> str | None:
        """Long endpoint description: the command's parser description."""
        return getattr(self.node.parser, "description", None)

    @property
    def success_status(self) -> int:
        """Status of a successful call (DELETE answers 204 without data)."""
        if self.status is not None:
            return int(self.status)
        return 201 if self.method == "POST" else 200


@dataclass
class ApiResponse:
    """What a request answers: status, body text and media type."""

    status: int
    content: str = ""
    media_type: str | None = JSON_TYPE


@dataclass
class ApiAuth:
    """Basic auth credentials."""

    user: str
    password: str

    def check(self, user: str, password: str) -> bool:
        """Constant-time credentials check."""
        ok_user = secrets.compare_digest(user.encode(), self.user.encode())
        ok_pass = secrets.compare_digest(password.encode(), self.password.encode())
        return ok_user and ok_pass


# Drivers
# ============================


class ApiDriver:
    """HTTP backend. Subclass and register in :data:`API_DRIVERS`.

    ``build`` returns a backend app serving *routes*. For each request it
    calls ``server.api_decode(route, path_params, query_items, body)`` then
    ``server.api_call(route, params, accept=...)``, which returns an
    :class:`ApiResponse` or raises :class:`ApiError`.
    """

    def build(
        self,
        server: "ApiServerMixin",
        routes: list[ApiRoute],
        auth: ApiAuth | None,
        docs: bool = True,
    ) -> Any:
        """Create the backend application object."""
        raise NotImplementedError

    def run(self, app: Any, host: str, port: int) -> None:
        """Serve *app* (blocking)."""
        raise NotImplementedError


_DOC_PATHS = frozenset({"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"})


class FastApiDriver(ApiDriver):
    """FastAPI + uvicorn driver (extra: ``mrjk.clak[api]``)."""

    def build(self, server, routes, auth, docs=True):  # noqa: C901 - closures
        fastapi = _optional.require("fastapi", "The API server")
        from fastapi import Depends, HTTPException, Request, Response
        from fastapi.security import HTTPBasic, HTTPBasicCredentials
        from starlette.concurrency import run_in_threadpool

        security = HTTPBasic(auto_error=auth is not None)

        def authenticate(credentials: HTTPBasicCredentials = Depends(security)):
            if auth is None:
                return
            if not credentials or not auth.check(
                credentials.username, credentials.password
            ):
                raise HTTPException(
                    status_code=401,
                    detail="Invalid credentials",
                    headers={"WWW-Authenticate": "Basic"},
                )

        app = fastapi.FastAPI(
            title=server.query_cfg_parents("app_name", default="clak"),
            docs_url="/docs" if docs else None,
            redoc_url="/redoc" if docs else None,
            openapi_url="/openapi.json" if docs else None,
        )

        def serve(route, path_params, query_items, body, accept):
            params = server.api_decode(route, path_params, query_items, body)
            return server.api_call(route, params, accept=accept)

        def make_handler(route):
            async def handler(request: Request):
                body = None
                if route.method in BODY_METHODS:
                    raw = await request.body()
                    if raw.strip():
                        try:
                            body = json.loads(raw)
                        except ValueError as err:
                            raise HTTPException(
                                status_code=422, detail="Invalid JSON body"
                            ) from err
                try:
                    res = await run_in_threadpool(
                        serve,
                        route,
                        dict(request.path_params),
                        list(request.query_params.multi_items()),
                        body,
                        request.headers.get("accept"),
                    )
                except ApiError as err:
                    raise HTTPException(
                        status_code=err.status or 500, detail=err.message
                    ) from err
                if res.status == 204:
                    return Response(status_code=204)
                return Response(
                    content=res.content,
                    status_code=res.status,
                    media_type=res.media_type,
                )

            return handler

        for route in routes:
            app.add_api_route(
                route.path,
                make_handler(route),
                methods=[route.method],
                dependencies=[Depends(authenticate)],
                summary=route.summary,
                description=route.description or "",
                status_code=route.success_status,
                openapi_extra=openapi_operation(route),
                name=f"{route.method} {route.path}",
            )
        return app

    def run(self, app, host, port):
        uvicorn = _optional.require("uvicorn", "The API server")
        config = uvicorn.Config(app, host=host, port=port)  # sets up logging
        log = logging.getLogger("uvicorn.error")
        base = f"http://{host}:{port}"
        for route in app.routes:
            if getattr(route, "methods", None) and route.path not in _DOC_PATHS:
                methods = ",".join(sorted(route.methods))
                log.info("Endpoint: %s %s%s", methods, base, route.path)
        for label, url in (
            ("Swagger UI", app.docs_url),
            ("ReDoc", app.redoc_url),
            ("OpenAPI spec", app.openapi_url),
        ):
            if url:
                log.info("%s: %s%s", label, base, url)
        if not app.openapi_url:
            log.info("API docs are disabled")
        uvicorn.Server(config).run()


API_DRIVERS: dict[str, type] = {"fastapi": FastApiDriver}


# OpenAPI
# ============================

_JSON_TYPES = {int: "integer", float: "number", bool: "boolean", str: "string"}


def _jsonable(value) -> bool:
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return False
    return True


def _param_help(action: argparse.Action) -> str | None:
    text = action.help
    if not text or text == argparse.SUPPRESS:
        return None
    try:
        return text % {**vars(action), "prog": ""}
    except (KeyError, TypeError, ValueError):
        return text


def param_schema(param: ApiParam) -> dict:
    """JSON schema of one parameter (type, enum, default)."""
    action = param.action
    if param.kind == "flag":
        schema: dict = {"type": "boolean"}
    elif param.kind == "count":
        schema = {"type": "integer", "minimum": 0}
    else:
        item: dict = {"type": _JSON_TYPES.get(action.type, "string")}
        if action.choices is not None:
            choices = list(action.choices)
            if _jsonable(choices):
                item["enum"] = choices
        schema = {"type": "array", "items": item} if param.kind == "list" else item
    default = action.default
    if default not in (None, argparse.SUPPRESS) and _jsonable(default):
        schema["default"] = default
    return schema


def openapi_operation(route: ApiRoute) -> dict:
    """``parameters`` and ``requestBody`` of a route's OpenAPI operation."""
    out: dict = {}
    parameters = []
    properties = {}
    required = []
    for param in route.params:
        schema = param_schema(param)
        text = _param_help(param.action)
        if param.location == "body":
            if text:
                schema["description"] = text
            properties[param.dest] = schema
            if param.required:
                required.append(param.dest)
            continue
        entry = {
            "name": param.dest,
            "in": param.location,
            "required": param.required,
            "schema": schema,
        }
        if text:
            entry["description"] = text
        parameters.append(entry)
    if parameters:
        out["parameters"] = parameters
    if properties:
        body_schema: dict = {
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
        }
        if required:
            body_schema["required"] = required
        out["requestBody"] = {
            "required": bool(required),
            "content": {JSON_TYPE: {"schema": body_schema}},
        }
    return out


# Mixins
# ============================

_ENDPOINT_SETTINGS = {
    "api_expose": "Expose the commands below (inherited; False opts out)",
    "api_method": "HTTP method or list of methods (inherited, default GET)",
    "api_path": "URL path template of this command, with {dest} placeholders",
    "api_prefix": "Prefix added to every path (inherited, e.g. '/api/v1')",
    "api_params": "{dest: 'path' | 'query' | 'body'} placement overrides",
    "api_exclude": "Arguments of this command not exposed",
    "api_status": "Success status code of this command",
}


_REQUIRES = "The `api` extra: `pip install 'mrjk.clak[api]'`"


class ApiEndpointMixin:
    """Expose this command over HTTP (``GET`` unless configured)."""

    __doc_meta__ = {"requires": _REQUIRES}

    # Set by the method mixins; ``Meta.api_method`` on the command wins.
    api_default_method: str | None = None

    meta__config__api_expose = MetaSetting(help=_ENDPOINT_SETTINGS["api_expose"])
    meta__config__api_method = MetaSetting(help=_ENDPOINT_SETTINGS["api_method"])
    meta__config__api_path = MetaSetting(help=_ENDPOINT_SETTINGS["api_path"])
    meta__config__api_prefix = MetaSetting(help=_ENDPOINT_SETTINGS["api_prefix"])
    meta__config__api_params = MetaSetting(help=_ENDPOINT_SETTINGS["api_params"])
    meta__config__api_exclude = MetaSetting(help=_ENDPOINT_SETTINGS["api_exclude"])
    meta__config__api_status = MetaSetting(help=_ENDPOINT_SETTINGS["api_status"])


class ApiGetMixin(ApiEndpointMixin):
    """Expose this command as ``GET``."""

    api_default_method = "GET"


class ApiPostMixin(ApiEndpointMixin):
    """Expose this command as ``POST`` (answers 201)."""

    api_default_method = "POST"


class ApiPutMixin(ApiEndpointMixin):
    """Expose this command as ``PUT``."""

    api_default_method = "PUT"


class ApiPatchMixin(ApiEndpointMixin):
    """Expose this command as ``PATCH``."""

    api_default_method = "PATCH"


class ApiDeleteMixin(ApiEndpointMixin):
    """Expose this command as ``DELETE`` (answers 204 without data)."""

    api_default_method = "DELETE"


def _iter_nodes(node):
    for child in node.children.values():
        yield child
        yield from _iter_nodes(child)


def _own(node, name, default=None):
    """Setting *name* on *node* only (``_name``, ``Meta``, ``meta__``)."""
    value = node.query_cfg_inst(name, default=NOT_SET)
    return default if value is NOT_SET else value


def _from_ancestors(node, name, default=None):
    """Setting *name* on the closest ancestor that sets it."""
    parent = node.parent
    while parent is not None:
        value = parent.query_cfg_inst(name, default=NOT_SET)
        if value is not NOT_SET:
            return value
        parent = parent.parent
    return default


def _closest(node, name, default=None):
    """Setting *name* on *node*, else on its closest ancestor."""
    value = _own(node, name, NOT_SET)
    if value is NOT_SET:
        value = _from_ancestors(node, name, default)
    return value


def _is_exposed(node) -> bool:
    """True when *node* is served (see ``Meta.api_expose``)."""
    if isinstance(node, ApiServeCmd):
        return False
    value = _own(node, "api_expose", NOT_SET)
    if value is NOT_SET:
        if isinstance(node, ApiEndpointMixin):
            value = True
        else:
            value = _from_ancestors(node, "api_expose", False)
    if not value:
        return False
    # A group is only an endpoint when it carries ApiEndpointMixin itself.
    return isinstance(node, ApiEndpointMixin) or not node.children


def _node_methods(node) -> list[str]:
    """HTTP methods of *node*: own Meta, method mixin, closest parent, GET."""
    value = _own(node, "api_method", None)
    if value is None:
        value = getattr(node, "api_default_method", None)
    if value is None:
        value = _from_ancestors(node, "api_method", None)
    if value is None:
        value = DEFAULT_METHOD
    values = [value] if isinstance(value, str) else list(value)
    methods: list[str] = []
    for item in values:
        method = str(item).upper()
        if method not in METHODS:
            raise ConfigurationError(
                f"Unknown api_method {item!r} on {node!r}, choose from {METHODS}"
            )
        if method not in methods:
            methods.append(method)
    if not methods:
        raise ConfigurationError(f"Empty api_method on {node!r}")
    return methods


def _exposable(action: argparse.Action) -> bool:
    """False for internal dests, help/version/subcommand actions and api=False."""
    if action.dest.startswith("__") or action.dest == argparse.SUPPRESS:
        return False
    if isinstance(
        action,
        (
            argparse._HelpAction,
            argparse._VersionAction,
            argparse._SubParsersAction,
            HelpAllAction,
        ),
    ):
        return False
    return getattr(action, "clak_api", None) is not False


def _param_kind(action: argparse.Action) -> str:
    if action.nargs == 0:
        return "count" if isinstance(action, argparse._CountAction) else "flag"
    if isinstance(action, argparse._AppendAction) or action.nargs in (
        "*",
        "+",
        argparse.REMAINDER,
    ):
        return "list"
    if isinstance(action.nargs, int):
        return "list"
    return "scalar"


def _join_path(*parts: str) -> str:
    path = "/".join(part.strip("/") for part in parts if part and part.strip("/"))
    return "/" + path


def _path_shape(path: str) -> str:
    """Path with placeholders blanked: ``/users/{name}`` -> ``/users/{}``."""
    return _PLACEHOLDER_RE.sub("{}", path)


def _route_sort_key(route: ApiRoute):
    """Literal segments first, then parameters, then ``:path`` catch-alls."""
    key = []
    for segment in route.path.strip("/").split("/"):
        if ":path}" in segment:
            rank = 2
        elif "{" in segment:
            rank = 1
        else:
            rank = 0
        key.append((rank, segment))
    return (key, METHODS.index(route.method))


def _location(node, action, method, wanted, template, placeholders) -> str:
    """Where *action* is read from (``wanted``: ``api=`` / ``Meta.api_params``)."""
    dest = action.dest
    if wanted is not None and wanted not in LOCATIONS:
        raise ConfigurationError(
            f"Invalid API location {wanted!r} for {dest!r} on {node!r}, "
            f"choose from {LOCATIONS}"
        )
    if placeholders is not None and dest in placeholders:
        location = "path"  # the template decides
    elif wanted == "path" and placeholders is not None:
        raise ConfigurationError(
            f"Path parameter {dest!r} is missing from api_path {template!r} on {node!r}"
        )
    elif wanted is not None:
        location = wanted
    elif (
        template is None
        and not action.option_strings
        and action.nargs is None
        and action.required
    ):
        location = "path"  # required positional with a single value
    else:
        location = "body" if method in BODY_METHODS else "query"
    if location == "path" and _param_kind(action) != "scalar":
        raise ConfigurationError(
            f"{dest!r} on {node!r} takes several values or none, "
            "it cannot be a path parameter"
        )
    if location == "body" and method not in BODY_METHODS:
        raise ConfigurationError(
            f"{dest!r} on {node!r} is a body parameter, "
            f"but {method} requests have no body"
        )
    return location


def _build_params(node, method: str, template: str | None) -> list[ApiParam]:
    """Parameters of *node* served as *method* (see the placement rules)."""
    overrides = dict(_own(node, "api_params", None) or {})
    exclude = set(_own(node, "api_exclude", None) or ())
    unknown = (set(overrides) | exclude) - {a.dest for a in node.parser._actions}
    if unknown:
        raise ConfigurationError(
            f"api_params / api_exclude name unknown arguments on {node!r}: "
            f"{sorted(unknown)}"
        )
    placeholders = set(_PLACEHOLDER_RE.findall(template)) if template else None

    params: list[ApiParam] = []
    for action in node.parser._actions:
        if not _exposable(action) or action.dest in exclude:
            continue
        kind = _param_kind(action)
        marker = getattr(action, "clak_api", None)
        if marker == VIEW_PARAM:
            params.append(ApiParam(action.dest, "query", kind, action, False, True))
            continue
        wanted = overrides.get(action.dest, marker)
        location = _location(node, action, method, wanted, template, placeholders)
        required = location == "path" or bool(action.required)
        params.append(ApiParam(action.dest, location, kind, action, required))

    if placeholders is not None:
        missing = placeholders - {p.dest for p in params if p.location == "path"}
        if missing:
            raise ConfigurationError(
                f"api_path {template!r} on {node!r} names unknown arguments: "
                f"{sorted(missing)}"
            )
    return params


def _build_routes(server) -> list[ApiRoute]:
    """Routes of every exposed command below *server*, sorted for matching."""
    depth = len(server.get_hierarchy())
    routes: list[ApiRoute] = []
    seen: dict[tuple, ApiRoute] = {}
    for node in _iter_nodes(server):
        if not _is_exposed(node):
            continue
        tokens = [n.key for n in node.get_hierarchy()[depth:]]
        template = _own(node, "api_path", None)
        prefix = _closest(node, "api_prefix", "") or ""
        status = _own(node, "api_status", None)
        for method in _node_methods(node):
            params = _build_params(node, method, template)
            if template is not None:
                path = _join_path(prefix, template)
            else:
                path_params = [f"{{{p.dest}}}" for p in params if p.location == "path"]
                path = _join_path(prefix, *tokens, *path_params)
            route = ApiRoute(method, path, node, tokens, params, status)
            key = (method, _path_shape(path))
            if key in seen:
                raise ConfigurationError(
                    f"Two commands serve {method} {path}: "
                    f"{' '.join(seen[key].tokens)!r} and {' '.join(tokens)!r}"
                )
            seen[key] = route
            routes.append(route)
    routes.sort(key=_route_sort_key)
    return routes


# Request decoding
# ============================


def _bad(message: str) -> ApiError:
    return ApiError(422, message)


def _place(param: ApiParam | None, key: str, where: str, params: dict) -> ApiParam:
    """The parameter *key* sent in *where*, or a 422."""
    if param is None:
        raise _bad(f"Unknown parameter: {key}")
    if key in params:
        raise _bad(f"Parameter given twice: {key}")
    if param.location != where:
        raise _bad(f"Parameter {key!r} goes in the {param.location}, not the {where}")
    return param


def _query_value(param: ApiParam, values: list[str]):
    if param.kind == "list":
        return list(values)
    if len(values) > 1:
        raise _bad(f"Parameter {param.dest!r} takes a single value")
    value = values[0]
    if param.kind == "flag":
        word = value.strip().lower()
        if word in _TRUE_WORDS:
            return True
        if word in _FALSE_WORDS:
            return False
        raise _bad(f"Parameter {param.dest!r} must be true or false, got {value!r}")
    if param.kind == "count":
        try:
            count = int(value)
        except ValueError:
            raise _bad(f"Parameter {param.dest!r} must be an integer") from None
        if count < 0:
            raise _bad(f"Parameter {param.dest!r} must not be negative")
        return count
    return value


_SCALARS = (str, int, float, bool)


def _body_value(param: ApiParam, value):
    if value is None:
        raise _bad(f"Parameter {param.dest!r} must not be null")
    if param.kind == "flag":
        if not isinstance(value, bool):
            raise _bad(f"Parameter {param.dest!r} must be true or false")
        return value
    if param.kind == "count":
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise _bad(f"Parameter {param.dest!r} must be a non-negative integer")
        return value
    if param.kind == "list":
        values = value if isinstance(value, list) else [value]
        if not all(isinstance(v, _SCALARS) for v in values):
            raise _bad(f"Parameter {param.dest!r} must be a list of values")
        return values
    if not isinstance(value, _SCALARS):
        raise _bad(f"Parameter {param.dest!r} takes a single value")
    return value


def _to_str(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _option_flag(action: argparse.Action) -> str:
    """Long option string when there is one, else the first."""
    for flag in action.option_strings:
        if flag.startswith("--"):
            return flag
    return action.option_strings[0]


def _attached(flag: str, value) -> str:
    """``--flag=value`` or ``-fvalue``: a value glued to its flag."""
    text = _to_str(value)
    return f"{flag}={text}" if flag.startswith("--") else f"{flag}{text}"


def _plain(param: ApiParam, value) -> str:
    """A value passed as a separate argv token (must not look like a flag)."""
    text = _to_str(value)
    if text.startswith("-"):
        raise _bad(f"Invalid value for {param.dest!r}: {text!r}")
    return text


def _flag_argv(action: argparse.Action, flag: str, value: bool) -> list[str]:
    if isinstance(action, argparse.BooleanOptionalAction):
        if value:
            return [flag]
        negative = next(
            (o for o in action.option_strings if o.startswith("--no-")), None
        )
        return [negative] if negative else []
    if isinstance(action, argparse._StoreFalseAction):
        return [] if value else [flag]  # the value is the dest's value
    return [flag] if value else []


def params_to_argv(route: ApiRoute, params: dict) -> list[str]:
    """argv tokens (after the command tokens) for decoded *params*."""
    positionals: list[str] = []
    options: list[str] = []
    for param in route.params:  # parser order: positionals stay in order
        if param.dest not in params:
            continue
        value = params[param.dest]
        action = param.action
        if param.positional:
            values = value if isinstance(value, list) else [value]
            positionals.extend(_plain(param, v) for v in values)
            continue
        flag = _option_flag(action)
        if param.kind == "flag":
            options.extend(_flag_argv(action, flag, bool(value)))
        elif param.kind == "count":
            options.extend([flag] * int(value))
        elif param.kind == "list" and isinstance(action, argparse._AppendAction):
            options.extend(_attached(flag, v) for v in value)
        elif param.kind == "list":
            options.append(flag)
            options.extend(_plain(param, v) for v in value)
        else:
            options.append(_attached(flag, value))
    return positionals + options


# Responses
# ============================


def _json_default(obj):
    if isinstance(obj, (Iterator, set, frozenset, tuple)):
        return list(obj)
    return str(obj)


def dump_response_json(data) -> str:
    """JSON text of a result (iterators become lists, unknown objects strings)."""
    return json.dumps(data, default=_json_default)


def _accepted(accept: str | None) -> list[tuple[str, str]]:
    """``(format, media type)`` asked by an ``Accept`` header, best first."""
    if not accept:
        return [("json", JSON_TYPE)]
    entries = []
    for index, part in enumerate(accept.split(",")):
        media, _, rest = part.strip().partition(";")
        media = media.strip().lower()
        quality = 1.0
        for item in rest.split(";"):
            name, _, value = item.strip().partition("=")
            if name == "q":
                try:
                    quality = float(value)
                except ValueError:
                    quality = 0.0
        if quality <= 0 or not media:
            continue
        if media in ("*/*", "application/*"):
            fmt = "json"
        elif media == "text/*":
            fmt = "view"
        else:
            fmt = _MEDIA_FORMATS.get(media)
        if fmt is not None:
            entries.append((-quality, index, fmt, media))
    entries.sort()
    return [(fmt, media) for _, _, fmt, media in entries]


def _pick_format(view, requested: str | None, accept: str | None) -> tuple[str, str]:
    """``(format, media type)`` of the response: ``?format=``, Accept, or 406."""
    supported = set(view.api_formats) if view is not None else {"json"}
    raw_type = _RAW_TYPES.get(getattr(view, "section_kind", None))
    if raw_type is None:
        supported.discard("raw")
    candidates = [(str(requested).lower(), None)] if requested else _accepted(accept)
    for fmt, media in candidates:
        if fmt not in supported:
            continue
        if fmt != "raw":
            return fmt, _FORMAT_TYPES[fmt]
        # text/markdown is not text/x-rst: only the view's own source type
        if raw_type is not None and (media is None or raw_type.startswith(media + ";")):
            return fmt, raw_type
    raise ApiError(
        406,
        f"This endpoint cannot answer {requested or accept!r}; "
        f"available formats: {sorted(supported)}",
    )


def _render(view, payload, fmt: str, settings: dict) -> str:
    """Body text of *payload* rendered by *view* as *fmt*."""
    if fmt in ("json", "yaml"):
        data = view.to_data_view(payload, **settings) if view is not None else payload
        if fmt == "json":
            return dump_response_json(data)
        from clak.views.serialize import dump_yaml

        try:
            return dump_yaml(json.loads(dump_response_json(data))) + "\n"
        except ClakUserError as err:  # PyYAML missing
            raise ApiError(406, str(err.message)) from err
    text_settings = dict(settings)
    if "format" in view.settings_default:
        text_settings["format"] = fmt
    text = view.to_string(payload, **text_settings)
    return text if text.endswith("\n") else text + "\n"


# Server
# ============================


class ApiServerMixin(MixinBase):
    """Serve the exposed commands over HTTP (goes on the root command)."""

    __doc_meta__ = {"requires": _REQUIRES}

    meta__config__api_host = MetaSetting(help=f"Listen address ({DEFAULT_HOST})")
    meta__config__api_port = MetaSetting(help=f"Listen port ({DEFAULT_PORT})")
    meta__config__api_driver = MetaSetting(help="HTTP backend name (fastapi)")
    meta__config__api_auth_user = MetaSetting(help="Basic auth user")
    meta__config__api_auth_password = MetaSetting(help="Basic auth password")
    meta__config__api_docs = MetaSetting(
        help="Serve Swagger UI, ReDoc and OpenAPI spec (default: true)"
    )
    meta__config__api_expose = MetaSetting(help=_ENDPOINT_SETTINGS["api_expose"])
    meta__config__api_method = MetaSetting(help=_ENDPOINT_SETTINGS["api_method"])
    meta__config__api_prefix = MetaSetting(help=_ENDPOINT_SETTINGS["api_prefix"])

    # ctx lives on the root node: requests run one at a time.
    _api_lock = threading.Lock()

    def api_routes(self) -> list[ApiRoute]:
        """Endpoints below this node (raises ``ConfigurationError`` when invalid)."""
        return _build_routes(self)

    def api_decode(
        self,
        route: ApiRoute,
        path_params: dict | None = None,
        query_items=(),
        body: Any = None,
    ) -> dict:
        """Validate and merge request inputs into ``{dest: value}`` (or 422)."""
        params: dict = {}
        for key, value in (path_params or {}).items():
            param = _place(route.param(key), key, "path", params)
            if value is None:
                raise _bad(f"Parameter {key!r} must not be null")
            params[param.dest] = _to_str(value)
        grouped: dict[str, list[str]] = {}
        for key, value in query_items or ():
            grouped.setdefault(key, []).append(value)
        for key, values in grouped.items():
            param = _place(route.param(key), key, "query", params)
            params[key] = _query_value(param, values)
        if route.method in BODY_METHODS and body is not None:
            if not isinstance(body, dict):
                raise _bad("Body must be a JSON object")
            for key, value in body.items():
                param = _place(route.param(key), key, "body", params)
                params[key] = _body_value(param, value)
        return params

    def api_call(
        self, route: ApiRoute, params: dict, accept: str | None = None
    ) -> ApiResponse:
        """Run one command and build its response (raises :class:`ApiError`)."""
        args = self._api_parse(route, params)
        plugins = {
            "api": {"method": route.method, "path": route.path, "route": route},
            UI_SETTINGS_KEY: {
                "interactive": False,
                "assume_yes": False,
                "hint": "prompts are not available over the HTTP API",
            },
            "work_dir": os.getcwd(),  # requests never change directory
        }
        with self._api_lock:
            try:
                data = self.cli_execute(args=args, plugins=plugins)
                if isinstance(data, Iterator):
                    data = list(data)
                return self._api_respond(route, data, params, accept)
            except ApiError:
                raise
            except ClakParseError as err:
                raise ApiError(err.status or 422, str(err.message)) from err
            except ClakUserError as err:
                raise ApiError(err.status or 400, str(err.message)) from err
            except SystemExit as err:  # cli_exit()
                if err.code in (0, None):
                    return ApiResponse(200, dump_response_json(None))
                logger.error("Command exited with status %s", err.code)
                raise ApiError(500, "Internal server error") from err
            except Exception as err:
                logger.exception("API command failed")
                raise ApiError(500, "Internal server error") from err

    def _api_parse(self, route: ApiRoute, params: dict) -> dict:
        """Parse *params* with the command's parser (422 on any error)."""
        try:
            argv = route.tokens + params_to_argv(route, params)
            return vars(self.parse_args(argv))
        except argparse.ArgumentError as err:
            raise _bad(format_argument_error(err)) from err
        except ClakParseError as err:
            raise _bad(str(err.message)) from err
        except SystemExit as err:  # argparse exits on some bad input
            raise _bad("Invalid arguments") from err

    def _api_respond(self, route, data, params, accept) -> ApiResponse:
        from clak.views.base import ClakView, _result_view

        view, args = _result_view(data, route.node)
        payload = args[0] if args else data
        if view is not None and not args:
            payload = view.payload
        requested = None
        format_param = route.param("format")
        if format_param is not None and format_param.view:
            requested = params.get("format")
        fmt, media_type = _pick_format(view, requested, accept)
        if route.method == "DELETE" and data is None and route.status is None:
            return ApiResponse(204, "", None)
        settings: dict = {}
        if view is not None:
            ctx_settings = self.ctx.view_settings if self.ctx is not None else {}
            settings = ClakView.merge_settings(view.settings, ctx_settings)
            settings.update(stdout_tty=False, clak_colors=False, term_width=None)
            if "color" in view.settings_default:
                settings["color"] = False
        content = _render(view, payload, fmt, settings)
        return ApiResponse(route.success_status, content, media_type)

    def api_auth(self, user=None, password=None) -> ApiAuth | None:
        """Credentials from arguments or Meta; None disables auth."""
        user = user or self.query_cfg_parents("api_auth_user", default=None)
        password = password or self.query_cfg_parents("api_auth_password", default=None)
        if bool(user) != bool(password):
            raise ClakUserError("Basic auth needs both a user and a password")
        return ApiAuth(user, password) if user else None

    def api_app(self, auth: ApiAuth | None = None, docs: bool | None = None) -> Any:
        """Build the backend app (useful for tests or external servers)."""
        name = self.query_cfg_parents("api_driver", default="fastapi")
        if name not in API_DRIVERS:
            raise ClakUserError(
                f"Unknown API driver: {name}", advice=f"Available: {list(API_DRIVERS)}"
            )
        if docs is None:
            docs = self.query_cfg_parents("api_docs", default=True)
        return API_DRIVERS[name]().build(self, self.api_routes(), auth, docs)

    def api_serve(self, host=None, port=None, auth: ApiAuth | None = None, docs=None):
        """Start the server (blocking)."""
        host = host or self.query_cfg_parents("api_host", default=DEFAULT_HOST)
        port = int(port or self.query_cfg_parents("api_port", default=DEFAULT_PORT))
        name = self.query_cfg_parents("api_driver", default="fastapi")
        app = self.api_app(auth if auth is not None else self.api_auth(), docs=docs)
        API_DRIVERS[name]().run(app, host, port)


class ApiServeCmd(Parser):
    """Start the HTTP API server (parent app must use ApiServerMixin)."""

    host = Argument("--host", default=None, help="Listen address")
    port = Argument("--port", type=int, default=None, help="Listen port")
    auth_user = Argument("--auth-user", default=None, help="Basic auth user")
    auth_password = Argument(
        "--auth-password", default=None, help="Basic auth password"
    )
    docs = Argument(
        "--docs",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Serve Swagger UI and OpenAPI spec (default: enabled)",
    )

    def cli_run(self, ctx, **_):
        root = ctx.cli_root
        if not isinstance(root, ApiServerMixin):
            raise ClakUserError("The root command must include ApiServerMixin")
        args = ctx.args
        root.api_serve(
            host=args.host,
            port=args.port,
            auth=root.api_auth(args.auth_user, args.auth_password),
            docs=args.docs,
        )
