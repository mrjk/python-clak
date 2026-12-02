# HTTP API

Serve your command tree as a REST API. Each command you expose becomes an
endpoint. Its arguments and options become path, query or body parameters, and
whatever `cli_run` returns is sent back as JSON. The command's own argparse
parser validates every request, so the CLI and the API share one definition
and one set of rules.

Needs the `api` extra:

```bash
pip install 'mrjk.clak[api]'
```

## Quick start

Mark a command with `ApiEndpointMixin`, put `ApiServerMixin` on the root
command, and attach the ready-made `serve` command:

```python
from clak import (
    ApiEndpointMixin,
    ApiServeCmd,
    ApiServerMixin,
    Argument,
    Command,
    Parser,
)


class Hello(ApiEndpointMixin, Parser):
    "Say hello"

    name = Argument("--name", default="world")

    def cli_run(self, ctx, **_):
        return {"message": f"hello {ctx.args.name}"}


class App(ApiServerMixin, Parser):
    hello = Command(Hello)
    serve = Command(ApiServeCmd)


if __name__ == "__main__":
    App()
```

The same command works from the shell and over HTTP:

```console
$ ./app.py hello --name bob
$ ./app.py serve --port 8000
$ curl 'localhost:8000/hello?name=bob'
{"message": "hello bob"}
```

Defaults:

- An exposed command is served with **GET**.
- The URL path is the command path: `app users add` becomes `/users/add`.
- Options go in the query string for GET.
- The response body is the command's result as JSON, as its view exports it
  (see [Responses come from the view](#responses-come-from-the-view)).

## Choosing HTTP methods

There are two equivalent ways to pick the method: a mixin or a `Meta` setting.

```python
from clak import ApiDeleteMixin, ApiPostMixin


class Add(ApiPostMixin, Parser):          # POST
    ...


class Remove(ApiEndpointMixin, Parser):   # DELETE
    class Meta:
        api_method = "DELETE"
```

The mixins are `ApiGetMixin`, `ApiPostMixin`, `ApiPutMixin`, `ApiPatchMixin`
and `ApiDeleteMixin`. Each one is `ApiEndpointMixin` plus a default
`api_method`, so it both exposes the command and sets its method.

To serve one command under several methods, use a list. Each method becomes
its own route:

```python
class Token(ApiEndpointMixin, Parser):
    class Meta:
        api_method = ("GET", "DELETE")
```

`api_method` is inherited: set it on a group to give all its children a
default.

```python
class Admin(Parser):
    class Meta:
        api_expose = True       # expose every command below (see further down)
        api_method = "POST"     # ...as POST unless they say otherwise
```

Precedence, first match wins:

1. `Meta.api_method` on the command itself
2. The method mixin on the command (`ApiPostMixin`, ...)
3. `Meta.api_method` on the closest parent that sets it
4. `GET`

## A REST resource

Command paths become URL paths by default. To build a classic REST resource,
point several commands at the same path with different methods, using
`Meta.api_path`:

```python
class UsersList(ApiGetMixin, Parser):
    "List users"

    role = Argument("--role", default=None)

    class Meta:
        api_path = "/users"

    def cli_run(self, ctx, **_):
        return db.list_users(role=ctx.args.role)


class UsersShow(ApiGetMixin, Parser):
    "Show one user"

    name = Argument("name")

    class Meta:
        api_path = "/users/{name}"

    def cli_run(self, ctx, **_):
        return db.get_user(ctx.args.name)


class UsersAdd(ApiPostMixin, Parser):
    "Add a user"

    name = Argument("name")
    role = Argument("--role", default="user")

    class Meta:
        api_path = "/users"

    def cli_run(self, ctx, **_):
        return db.add_user(ctx.args.name, role=ctx.args.role)


class UsersUpdate(ApiPatchMixin, Parser):
    "Change a user"

    name = Argument("name")
    role = Argument("--role")

    class Meta:
        api_path = "/users/{name}"

    def cli_run(self, ctx, **_):
        return db.update_user(ctx.args.name, role=ctx.args.role)


class UsersRemove(ApiDeleteMixin, Parser):
    "Remove a user"

    name = Argument("name")

    class Meta:
        api_path = "/users/{name}"

    def cli_run(self, ctx, **_):
        db.remove_user(ctx.args.name)


class Users(Parser):
    "Manage users"

    list = Command(UsersList)
    show = Command(UsersShow)
    add = Command(UsersAdd)
    update = Command(UsersUpdate)
    rm = Command(UsersRemove)
```

| CLI | HTTP |
| --- | --- |
| `app users list --role admin` | `GET /users?role=admin` |
| `app users show bob` | `GET /users/bob` |
| `app users add bob --role admin` | `POST /users` with body `{"name": "bob", "role": "admin"}` |
| `app users update bob --role user` | `PATCH /users/bob` with body `{"role": "user"}` |
| `app users rm bob` | `DELETE /users/bob` |

```console
$ curl localhost:8000/users/bob
$ curl -X POST localhost:8000/users \
    -H 'content-type: application/json' -d '{"name": "bob", "role": "admin"}'
$ curl -X DELETE localhost:8000/users/bob
```

Two commands that end up with the same method **and** path are an error,
raised when the server starts.

## Arguments and options

### Default placement

Each argparse argument of the command becomes one API parameter, named after
its `dest` (`--dry-run` becomes `dry_run`).

| Argument | GET, DELETE | POST, PUT, PATCH |
| --- | --- | --- |
| Required positional with a single value (`Argument("name")`) | path | path |
| Other positional (`nargs="?"`, `"*"`, `"+"`) | query | body |
| Option (`--role`, `--dry-run`, ...) | query | body |

Without an `api_path` template, path parameters are appended to the command
path in the order the parser declares them:

```python
class Show(ApiGetMixin, Parser):
    group = Argument("group")
    name = Argument("name")
    full = Argument("--full", action="store_true")
```

`app users show admins bob --full` becomes `GET /users/show/{group}/{name}`,
called as `GET /users/show/admins/bob?full=true`.

With an `api_path` template, the template decides: each `{dest}` placeholder
is a path parameter, and the other positionals follow the method's default
(query or body). A placeholder that names no argument is an error when the
server starts.

### Choosing placement per argument

Set `api=` on the argument:

```python
class Search(ApiGetMixin, Parser):
    term = Argument("term", api="query")       # GET /search?term=foo
    token = Argument("--token", api="path")    # appended: /search/{token}
    debug_dump = Argument("--debug-dump", api=False)  # CLI only
```

| `api=` | Effect |
| --- | --- |
| `None` (default) | Placement rules above |
| `"path"`, `"query"`, `"body"` | Force the location |
| `False` | Not part of the API; the CLI default applies |

The same can be set from `Meta`, which is handy on classes you don't own.
`Meta` wins over `api=`:

```python
class Search(ThirdPartySearch):
    class Meta:
        api_params = {"term": "query"}
        api_exclude = ("debug_dump",)
```

### Inherited and built-in flags

Clak copies parent flags onto their sub-commands, so a leaf command also
accepts its parents' options. For the API:

- **Your own group options are kept.** With `users = Command(Users)` and
  `Users.org = Argument("--org")`, every `users ...` endpoint takes `org`.
- **Clak's own flags are hidden.** These flags are declared with `api=False`
  and never reach the API: logging (`-v`, `--trace`, `--log-format`,
  `--log-colors`), runtime (`--interactive`, `--no-input`, `--yes`),
  `--cli-inspect`, `--completion`, the config and XDG paths (`--conf-file`,
  `--data-dir`, ...), `--work-dir`, help and version.
- **View options are kept, as query parameters.** `--columns`,
  `--sort-columns`, `--format` and the other view options shape the response;
  see [View options in requests](#view-options-in-requests).

### Value encoding

Query and path values are strings; the command's parser converts them
(`type=int`, `choices`, ...) exactly as it does on the command line. Body
values use their JSON types. View options are the exception to the placement
rules: they are always query parameters, even on POST, PUT and PATCH.

| Argument kind | Query | JSON body |
| --- | --- | --- |
| Scalar (`--count`, `type=int`) | `?count=3` | `"count": 3` |
| Flag (`store_true`, `store_false`, `BooleanOptionalAction`) | `?force=true`, or a bare `?force`; false is `false`, `0`, `no` or `off` | `"force": true` |
| Counter (`action="count"`) | `?verbose=2` (0 to 100) | `"verbose": 2` |
| List (`action="append"`, `nargs="*"`, `nargs="+"`) | repeat the key: `?tag=a&tag=b` | `"tag": ["a", "b"]` |

The value is the one the command receives: for a `store_false` flag such as
`cache = Argument("--no-cache", action="store_false")`, `cache=false` passes
`--no-cache`.

Rejected with **422**, before the command runs:

- an unknown name, or a parameter sent in the wrong place (for example a
  query key that belongs in the body);
- the same parameter both in the path and in the query or body;
- a repeated key for a single-value argument;
- `null` values, a body that is not a JSON object, invalid JSON;
- a counter above 100;
- a positional left out while a later one with a variable count (`nargs="?"`,
  `"*"`, `"+"`) is given: positionals are passed by position, so the value
  would land in the wrong argument;
- any value the parser itself rejects.

Values are always data, never flags: `GET /users/-5` or `?name=--help` pass
`-5` and `--help` to the argument as they are. On Python 3.10 and 3.11, a
positional value starting with `-` is rejected with 422 instead (option values
are fine): argparse's intermixed parsing mishandles `--` before Python 3.12.

A body larger than `Meta.api_max_body` (1 MiB by default) is rejected with
**413**. A body sent with GET or DELETE is ignored.

## Exposing a whole group

`ApiEndpointMixin` exposes one command. To expose every command below a
group, set `Meta.api_expose` on the group; a child can opt out:

```python
class Purge(Parser):
    class Meta:
        api_expose = False      # CLI only


class Reports(Parser):
    class Meta:
        api_expose = True       # every command below is served

    daily = Command(Daily)      # GET /reports/daily
    weekly = Command(Weekly)    # GET /reports/weekly
    purge = Command(Purge)      # not served
```

Notes:

- Only commands without sub-commands are exposed this way. A group is only an
  endpoint when it carries `ApiEndpointMixin` itself.
- `api_expose = False` also overrides `ApiEndpointMixin`.
- The `serve` command (`ApiServeCmd`) is never exposed.

## Paths

| Setting | Scope | Example |
| --- | --- | --- |
| (default) | - | `app users show NAME` becomes `/users/show/{name}` |
| `Meta.api_prefix` | Inherited, usually set on the root | `api_prefix = "/api/v1"` gives `/api/v1/users/show/{name}` |
| `Meta.api_path` | This command only | `api_path = "/users/{name}"` |

`api_path` replaces the command part of the path; `api_prefix` is still added
in front of it. `api_path` set on a group does not change its children.

To capture a value that contains slashes, add the `path` converter:

```python
class Cat(ApiGetMixin, Parser):
    file = Argument("file")

    class Meta:
        api_path = "/files/{file:path}"     # GET /files/etc/hosts
```

When a fixed path and a parameterized one overlap (`/users/me` and
`/users/{name}`), the fixed one is matched first.

## Responses come from the view

On the CLI, a command returns its data and its **view** decides how that data
is shown. The API reuses the same view: it asks the view for its *data
output* instead of its terminal rendering. A view has two outputs:

| Method | For | Used by |
| --- | --- | --- |
| `to_text(payload, settings)` | People: tables, Markdown, wrapped text | The terminal, and `Accept: text/plain` |
| `to_data(payload, settings)` | Machines: plain JSON-able data | `--format json` / `yaml` on the CLI, composite envelopes, the HTTP API |

Because the CLI's `--format json` and the API both call `to_data`, a command
answers the same JSON in both places.

### Which view answers

The resolution is the same as on the CLI:

1. `cli_run` returned a view object (`return ListView(rows, columns=[...])`):
   that view, with its own settings.
2. Otherwise, the command's view (`Meta.cli_view`, set by `ListViewMixin`
   and the other view mixins) gets the returned data.
3. Otherwise, there is no view, and the response is the returned data as it
   is.

```python
class UsersList(ApiGetMixin, ListViewMixin, Parser):
    "List users"

    class Meta:
        api_path = "/users"
        view_columns = ("name", "role")
        view_sort_columns = "name"

    def cli_run(self, ctx, **_):
        return [
            {"name": "bob", "role": "admin", "password_hash": "..."},
            {"name": "alice", "role": "user", "password_hash": "..."},
        ]
```

```console
$ ./app.py users list --format json
[{"name": "alice", "role": "user"}, {"name": "bob", "role": "admin"}]
$ curl localhost:8000/users
[{"name": "alice", "role": "user"}, {"name": "bob", "role": "admin"}]
```

### What the built-in views return

| View | `to_data` returns |
| --- | --- |
| `ListView`, `ShowView` | The rows (or the record), keeping `columns` and sorted by `sort_columns` / `sort_mode` |
| `CompositeView` | The primary section's data; with `format_scope = "all"`, the envelope `{"sections": [...]}` |
| `DataView`, `PprintView` | The payload, unchanged |
| `RawView`, `MarkdownView`, `RstView` | The text (a JSON string) |
| Your own view, without `to_data` | The payload, unchanged |

### Your own views

A custom view implements `to_text` for the terminal. It implements `to_data`
only when machines should get something other than the payload:

```python
from clak.views import ClakView


class UsageView(ClakView):
    "Disk usage: readable sizes for people, bytes and a total for machines"

    def to_text(self, payload, settings):
        return "\n".join(
            f"{human_size(row['bytes']):>8}  {row['path']}" for row in payload
        )

    def to_data(self, payload, settings):
        return {
            "total_bytes": sum(row["bytes"] for row in payload),
            "items": payload,
        }


class Usage(ApiGetMixin, Parser):
    "Show disk usage"

    path = Argument("--path", default=".")

    class Meta:
        cli_view = UsageView

    def cli_run(self, ctx, **_):
        return scan_usage(ctx.args.path)    # [{"path": ..., "bytes": ...}, ...]
```

```console
$ ./app.py usage
   1.2 GB  ./data
  15.0 MB  ./logs
$ curl localhost:8000/usage
{"total_bytes": 1215000000, "items": [{"path": "./data", "bytes": 1200000000}, ...]}
```

`settings` holds the view settings for this call (`Meta.view_*`, the view's
own settings, and the request's view options), so `to_data` can honor them as
`to_text` does.

### View options in requests

The view options a command shows on the CLI (`--columns`, `--sort-columns`,
...) are also accepted over HTTP, always in the query string, whatever the
method: they describe the response, not the resource. Values use the CLI
syntax:

```bash
./app.py users list --columns name --sort-columns role
curl 'localhost:8000/users?columns=name&sort_columns=role'
```

They mirror the CLI exactly: an option hidden with `Meta.view_cli_options` is
not accepted over HTTP either. Request values override `Meta.view_*`, as the
CLI flags do.

Which options matter depends on the response type:

| Option | JSON response | Text response |
| --- | --- | --- |
| `columns`, `sort_columns`, `sort_mode`, `format_scope` | Applied | Applied |
| `width`, `wrap`, `add_index`, `expand_keys`, `yaml_cells`, `line_length`, `compact`, `anchors` | Ignored | Applied |
| `color` | Ignored | Ignored (responses are never colored) |
| `format` | Picks the response type, see below | |

### Response type

JSON is the default. A client can ask for the view's text rendering with the
`Accept` header, or with the view's own `format` option when it is enabled
(`?format=` wins over `Accept`):

| View | `Accept` | `?format=` | Response |
| --- | --- | --- | --- |
| Any view, or no view | `application/json` (default) | `json` | `to_data` as JSON |
| Any view | `text/plain` | `view` | `to_text`, without colors, sized to the content |
| `ListView`, `ShowView`, `DataView` | `application/yaml` | `yaml` | `to_data` as YAML (needs the `config` extra) |
| `ListView`, `ShowView` | `text/csv` | `csv` | CSV |
| `MarkdownView`, `RstView` | `text/markdown`, `text/x-rst` | `raw` | The source text |

A command without a view only answers JSON. Asking a view for a type it can't
produce returns **406**. When the command's view is set statically (a view
mixin or `Meta.cli_view`), this check runs before the command. When the type
can only be checked afterwards (a view returned by `cli_run`), GET still
answers 406, but POST, PUT, PATCH and DELETE answer JSON instead: the command
has already run, and a 406 would hide its side effect.

### Return your data

`cli_run` **must return** its data, either directly or as a view object.
Anything it prints goes to the server's console, never into the response.
Objects JSON doesn't know (dates, paths, ...) become strings, and a generator
or other iterator is turned into a list.

### Status codes

| Situation | Status |
| --- | --- |
| Success | `200`; `201` for POST; `204` for DELETE when `cli_run` returns `None` |
| Success, with `Meta.api_status = 202` | `202` |
| Invalid parameters (rejected by the API layer or by argparse) | `422` |
| `raise ClakUserError("...")` | `400` |
| `raise ClakUserError("...", status=409)` | `409` |
| `raise ApiError(404, "No such user")` | `404` |
| Missing or wrong credentials | `401` |
| Path exists, method doesn't | `405` |
| `cli_exit(0)` | Same as returning `None`: the route's success status (`204` for DELETE) |
| Request body over `api_max_body` | `413` |
| Non-zero `cli_exit`, any other exception | `500` (logged with traceback; the response only says `Internal server error`) |

Raise `ApiError` when a command only makes sense over HTTP, and
`ClakUserError(status=...)` when the same error should read well on the CLI
too. Both are user errors on the CLI (`ApiError` is a `ClakUserError`):

```python
from clak import ApiError, ClakUserError


class UsersShow(ApiGetMixin, Parser):
    name = Argument("name")

    class Meta:
        api_path = "/users/{name}"

    def cli_run(self, ctx, **_):
        user = db.get_user(ctx.args.name)
        if user is None:
            raise ClakUserError(f"No such user: {ctx.args.name}", status=404)
        return user
```

Error responses use FastAPI's format: `{"detail": "No such user: bob"}`.

## Running and testing

### The serve command

```console
$ ./app.py serve --host 0.0.0.0 --port 8080 --auth-user me --auth-password secret
INFO: Endpoint: GET http://0.0.0.0:8080/users
INFO: Endpoint: POST http://0.0.0.0:8080/users
...
INFO: Swagger UI: http://0.0.0.0:8080/docs
```

| `serve` flag | Root `Meta` setting | Default |
| --- | --- | --- |
| `--host` | `api_host` | `127.0.0.1` |
| `--port` | `api_port` | `8000` |
| `--auth-user`, `--auth-password` | `api_auth_user`, `api_auth_password` | no auth |
| `--docs` / `--no-docs` | `api_docs` | enabled |
| - | `api_driver` | `fastapi` |

Basic auth is enabled when both a user and a password are set, and applies to
every endpoint and to the generated documentation.

`--auth-password` is visible to other users of the machine (`ps`) and stays in
the shell history. Prefer `Meta.api_auth_password`, read from your own secret
source, for example `api_auth_password = os.environ.get("MYAPP_API_PASSWORD")`.
Basic auth sends the password in clear text: put the server behind HTTPS
(a reverse proxy) when it listens on anything other than `127.0.0.1`.

### Generated documentation

Swagger UI (`/docs`), ReDoc (`/redoc`) and the OpenAPI spec (`/openapi.json`)
are built from the same parameter model. Each argument shows up with:

- its location (path, query or body);
- its type, and whether it is required;
- its choices, default and help text.

The command's help becomes the endpoint description. Turn the docs off with
`--no-docs` or `Meta.api_docs = False`.

### Testing without a server

`api_app()` returns the backend application, which works with FastAPI's test
client:

```python
from fastapi.testclient import TestClient


def test_show_user():
    client = TestClient(App(parse=False).api_app())
    res = client.get("/users/bob")
    assert res.status_code == 200
    assert res.json()["name"] == "bob"
```

It is also a regular ASGI app, so another server can run it:

```python
# asgi.py, run with: uvicorn asgi:app
from myapp import App

app = App(parse=False).api_app()
```

### Other HTTP backends

`fastapi` is the only driver shipped. A driver is an `ApiDriver` subclass
registered in `clak.comp.api.API_DRIVERS` and selected with
`Meta.api_driver`. It receives the routes (`ApiRoute`: method, path template
and `ApiParam` list) and calls two server methods per request:

- `server.api_decode(route, path_params, query_items, body)`, which validates
  and merges the inputs (`query_items` is a list of `(key, value)` pairs);
- `server.api_call(route, params, accept=None)`, which runs the command and
  returns an `ApiResponse` (`status`, `content`, `media_type`), with
  `accept` the request's `Accept` header.

Both raise `ApiError`; its `status` and `message` make the error response.

## Hooks in API mode

A request runs the same hook chain as a CLI call, but inside a long-running
server. During a request, `ctx.plugins["api"]` holds the request info
(method, path, route), and the built-in hooks adapt:

| Hook | On the CLI | During an API request |
| --- | --- | --- |
| Logging (`LoggingOptMixin`) | Sets up logging | Leaves the server's logging alone |
| Work dir (`WorkDirMixin`) | Changes the process directory | Applied once when `serve` starts; requests never change directory |
| Runtime (`RuntimeOptMixin`) | Detects whether prompts are possible | Always non-interactive, `--yes` off: a prompt uses its default or fails with `400` |
| Config (`XDGConfFileMixin`) | Loads the config file | Reloads it on each request |
| Views | Collects the view options from the flags | Collects them from the query string |

Apps without `RuntimeOptMixin` are non-interactive during requests too.

Your own hooks can check the same flag:

```python
class AuditMixin:
    def cli_hook__audit(self, instance, ctx, **_):
        api = ctx.plugins.get("api")
        source = f"{api['method']} {api['path']}" if api else "cli"
        audit_log.write(instance.key, source)
```

## Reference

### Meta settings

| Setting | Scope | Default | Meaning |
| --- | --- | --- | --- |
| `api_expose` | Inherited | `False` | Expose the commands below (`False` opts out) |
| `api_method` | Inherited | `"GET"` | Method or list of methods |
| `api_path` | This command | command path | Path template, `{dest}` placeholders |
| `api_prefix` | Inherited | `""` | Prefix added to every path |
| `api_params` | This command | `{}` | `{dest: location}` overrides, location is `"path"`, `"query"` or `"body"` |
| `api_exclude` | This command | `()` | Arguments not exposed |
| `api_status` | This command | see [Status codes](#status-codes) | Success status code |
| `api_host`, `api_port`, `api_driver`, `api_docs`, `api_auth_user`, `api_auth_password` | Root | see [The serve command](#the-serve-command) | Server settings |
| `api_max_body` | Root | `1048576` | Largest request body in bytes (413 above) |

### Classes

| Name | Role |
| --- | --- |
| `ApiServerMixin` | On the root: finds the endpoints, runs requests, starts the server |
| `ApiEndpointMixin` | On a command: expose it (GET unless configured) |
| `ApiGetMixin`, `ApiPostMixin`, `ApiPutMixin`, `ApiPatchMixin`, `ApiDeleteMixin` | `ApiEndpointMixin` with a default method |
| `ApiServeCmd` | Ready-made `serve` command |
| `ApiError` | Raise from `cli_run` to answer with a given status (a `ClakUserError` on the CLI) |
| `Argument(..., api=...)` | Placement of one argument, or `False` to hide it |

### Limitations

- Requests run one at a time: a slow command delays the other commands
  (auth failures and the docs still answer at once). There is no timeout.
- No CORS, no per-endpoint or per-method auth, no pagination, no streaming
  responses.

### Changes from the proof of concept

- The default method is now GET (it was POST): use `ApiPostMixin` to keep
  POST.
- Parameters can be in the path or the query (it was a JSON body only).
- Responses go through the command's view (`to_data`).
- Custom drivers must call `api_decode` and `api_call(route, params)`, which
  returns an `ApiResponse`.
