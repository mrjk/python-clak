"""Introspection: ``--cli-inspect`` shows what a clak app is made of.

Add :class:`InspectMixin` to any node (root or sub-command)::

    class App(InspectMixin, Parser):
        ...

``app --cli-inspect[=WHAT]`` prints a report and exits without running the
command. *WHAT* is one of:

- ``env``: every declared env var, the names read for this app
  (``Meta.env_prefixes``), the current value and which variable supplied it.
- ``mixins``: classes in the node's MRO with their flags, sub-commands, hooks
  and Meta settings (with resolved values).
- ``tree``: the command tree.
- ``runtime``: ``ctx.runtime``, ``ctx.settings`` and ``ctx.plugins``.
- ``all`` (default when no value is given): all of the above.

The ``inspect_*`` functions are plain and reusable (tests, docs, debugging).
"""

from __future__ import annotations

import dataclasses
import sys
from typing import Any

from clak._optional import available
from clak.core.descriptors import Argument, MetaSetting, SubParser
from clak.core.parser import CLI_HOOK_PREFIX
from clak.runtime.envvars import REGISTRY, node_prefixes

INSPECT_SECTIONS = ("env", "mixins", "tree", "runtime")
INSPECT_CHOICES = (*INSPECT_SECTIONS, "all")
META_PREFIX = "meta__config__"


def _plain(obj: Any) -> Any:
    """Reduce *obj* to YAML/JSON-friendly builtins (unknown objects: ``repr``)."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [_plain(v) for v in obj]
    return repr(obj)


def inspect_env(node, env=None) -> dict:
    """Declared env vars resolved for *node* (prefixes from ``Meta.env_prefixes``)."""
    prefixes = node_prefixes(node)
    return {
        "prefixes": list(prefixes),
        "vars": [
            {
                "name": res.var.name,
                "owner": res.var.owner,
                "type": res.var.type,
                "default": _plain(res.var.default),
                "names": list(res.tried),
                "value": _plain(res.value),
                "source": res.source,
                "help": res.var.help,
            }
            for res in REGISTRY.resolve_all(prefixes, env)
        ],
    }


def _class_entry(node, cls) -> dict:
    """What *cls* itself contributes to *node* (flags, commands, hooks, Meta)."""
    attrs = vars(cls)
    meta = {
        name[len(META_PREFIX) :]: _plain(
            node.query_cfg_parents(name[len(META_PREFIX) :], default=None)
        )
        for name, value in attrs.items()
        if name.startswith(META_PREFIX) and isinstance(value, MetaSetting)
    }
    return {
        "class": f"{cls.__module__}.{cls.__qualname__}",
        "flags": sorted(k for k, v in attrs.items() if isinstance(v, Argument)),
        "commands": sorted(k for k, v in attrs.items() if isinstance(v, SubParser)),
        "hooks": sorted(k for k in attrs if k.startswith(CLI_HOOK_PREFIX)),
        "meta": meta,
    }


def inspect_mixins(node) -> list[dict]:
    """MRO of *node* (most specific first), keeping classes that contribute."""
    out = []
    for cls in type(node).__mro__:
        if cls is object:
            continue
        entry = _class_entry(node, cls)
        if any(entry[key] for key in ("flags", "commands", "hooks", "meta")):
            out.append(entry)
    return out


def inspect_tree(root) -> dict:
    """Command tree below *root*: ``{key: {"class": ..., "children": ...}}``."""

    def walk(node) -> dict:
        return {
            "class": type(node).__name__,
            "children": {k: walk(c) for k, c in node.children.items()},
        }

    return {root.name: walk(root)}


def inspect_runtime(ctx) -> dict:
    """Snapshot of the dispatch context: runtime, settings and plugin data."""
    settings = ctx.settings
    return {
        "runtime": repr(ctx.runtime),
        "settings": (
            _plain(dataclasses.asdict(settings))
            if dataclasses.is_dataclass(settings)
            else repr(settings)
        ),
        "plugins": _plain(ctx.plugins),
        "hooks": sorted(ctx.cli_hooks),
    }


def build_report(what: str, ctx) -> dict:
    """Report for *what* (a section name or ``all``) on the executing node."""
    node = ctx.cli_self
    sections = INSPECT_SECTIONS if what == "all" else (what,)
    builders = {
        "env": lambda: inspect_env(node),
        "mixins": lambda: inspect_mixins(node),
        "tree": lambda: inspect_tree(ctx.cli_root or node),
        "runtime": lambda: inspect_runtime(ctx),
    }
    return {name: builders[name]() for name in sections}


def render_report(report: dict) -> str:
    """YAML when PyYAML is installed, else JSON."""
    from clak.views.serialize import dump_json, dump_yaml

    return dump_yaml(report) if available("yaml") else dump_json(report)


class InspectMixin:
    """``--cli-inspect[=WHAT]``: print env vars, mixins, tree or runtime, then exit."""

    cli_inspect = Argument(
        "--cli-inspect",
        nargs="?",
        const="all",
        choices=INSPECT_CHOICES,
        metavar="WHAT",
        default=None,
        help=f"Show app internals ({', '.join(INSPECT_CHOICES)}) and exit",
        api=False,
    )

    def cli_hook__inspect(self, instance, ctx, **_):
        """Print the requested report and exit before running the command."""
        what = ctx.args.get("cli_inspect")
        if not what or not ctx.cli_first:
            return
        sys.stdout.write(render_report(build_report(what, ctx)) + "\n")
        raise SystemExit(0)


ClakInspect = InspectMixin
