#!/usr/bin/env python3
"""Serve a CLI as a REST API with ApiServerMixin and the method mixins.

Needs the ``api`` extra: pip install 'mrjk.clak[api]'

Try:
    ./script_api.py users list --role admin
    ./script_api.py users add carol --role admin
    ./script_api.py serve --port 8000 --auth-user me --auth-password secret

    curl -u me:secret 'localhost:8000/users?role=admin'
    curl -u me:secret 'localhost:8000/users?columns=name&format=csv'
    curl -u me:secret -H 'accept: text/plain' localhost:8000/users
    curl -u me:secret localhost:8000/users/bob
    curl -u me:secret -X POST localhost:8000/users \
        -H 'content-type: application/json' -d '{"name": "carol", "role": "admin"}'
    curl -u me:secret -X PATCH localhost:8000/users/carol \
        -H 'content-type: application/json' -d '{"role": "user"}'
    curl -u me:secret -X DELETE localhost:8000/users/carol

Swagger UI: http://localhost:8000/docs
"""

from clak import (
    ApiDeleteMixin,
    ApiGetMixin,
    ApiPatchMixin,
    ApiPostMixin,
    ApiServeCmd,
    ApiServerMixin,
    Argument,
    ClakUserError,
    Command,
    ListViewMixin,
    Parser,
    ShowViewMixin,
)

# In-memory store, shared by the CLI and the server
DB = {
    "alice": {"name": "alice", "role": "user", "password_hash": "..."},
    "bob": {"name": "bob", "role": "admin", "password_hash": "..."},
}


def get_user(name):
    user = DB.get(name)
    if user is None:
        raise ClakUserError(f"No such user: {name}", status=404)
    return user


class UsersList(ApiGetMixin, ListViewMixin, Parser):
    "List users"

    role = Argument("--role", default=None, help="Only users with this role")

    class Meta:
        api_path = "/users"
        view_columns = ("name", "role")  # password_hash is never shown

    def cli_run(self, ctx, **_):
        role = ctx.args.role
        return [u for u in DB.values() if role is None or u["role"] == role]


class UsersShow(ApiGetMixin, ShowViewMixin, Parser):
    "Show one user"

    name = Argument("name", help="User name")

    class Meta:
        api_path = "/users/{name}"
        view_columns = ("name", "role")

    def cli_run(self, ctx, **_):
        return get_user(ctx.args.name)


class UsersAdd(ApiPostMixin, ShowViewMixin, Parser):
    "Add a user"

    name = Argument("name", help="User name")
    role = Argument("--role", default="user", choices=["user", "admin"])

    class Meta:
        api_path = "/users"

    def cli_run(self, ctx, **_):
        if ctx.args.name in DB:
            raise ClakUserError(f"User exists: {ctx.args.name}", status=409)
        DB[ctx.args.name] = {"name": ctx.args.name, "role": ctx.args.role}
        return DB[ctx.args.name]


class UsersUpdate(ApiPatchMixin, ShowViewMixin, Parser):
    "Change a user"

    name = Argument("name", help="User name")
    role = Argument("--role", required=True, choices=["user", "admin"])

    class Meta:
        api_path = "/users/{name}"
        view_columns = ("name", "role")

    def cli_run(self, ctx, **_):
        user = get_user(ctx.args.name)
        user["role"] = ctx.args.role
        return user


class UsersRemove(ApiDeleteMixin, Parser):
    "Remove a user"

    name = Argument("name", help="User name")

    class Meta:
        api_path = "/users/{name}"

    def cli_run(self, ctx, **_):
        get_user(ctx.args.name)
        del DB[ctx.args.name]


class Users(Parser):
    "Manage users"

    list = Command(UsersList)
    show = Command(UsersShow)
    add = Command(UsersAdd)
    update = Command(UsersUpdate)
    rm = Command(UsersRemove)


class AppMain(ApiServerMixin, Parser):
    "Demo app"

    users = Command(Users)
    serve = Command(ApiServeCmd)


if __name__ == "__main__":
    AppMain()
