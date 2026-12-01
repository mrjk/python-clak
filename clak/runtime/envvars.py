"""Declare, resolve and list environment variables, with configurable prefixes.

Every env var clak (or a component) reads is declared once as an
:class:`EnvVar` and registered, so it can be resolved the same way everywhere
and listed by tooling (``ClakInspect``, docs).

A variable has an unprefixed *name* (``LOG_COLORS``). Its real names are built
from an ordered tuple of *prefixes*: with ``("MYAPP", "CLAK")``,
``MYAPP_LOG_COLORS`` is tried first, then ``CLAK_LOG_COLORS``. Standard
variables (``NO_COLOR``, ``PAGER``, ...) are declared with ``prefixed=False``
and are read as-is.

This module must stay light: it is imported by ``import clak``.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from clak.common import to_boolean

DEFAULT_PREFIXES: tuple[str, ...] = ("CLAK",)
ENV_TYPES = frozenset({"str", "bool", "int", "float", "choice"})


_process_prefixes: tuple[str, ...] = DEFAULT_PREFIXES


def default_prefixes() -> tuple[str, ...]:
    """Process-wide prefixes used when a caller passes none."""
    return _process_prefixes


def set_default_prefixes(prefixes: Any) -> tuple[str, ...]:
    """Set the process-wide prefixes (``None`` resets); returns the previous."""
    global _process_prefixes
    previous = _process_prefixes
    _process_prefixes = normalize_prefixes(prefixes, _fallback=DEFAULT_PREFIXES)
    return previous


def normalize_prefixes(prefixes: Any, _fallback: Any = None) -> tuple[str, ...]:
    """Return a clean tuple of prefixes (``None`` means the process default).

    Accepts a string or an iterable. Trailing ``_`` and blanks are dropped and
    duplicates removed, keeping order (first = highest priority).
    """
    if prefixes is None:
        return _process_prefixes if _fallback is None else _fallback
    if isinstance(prefixes, str):
        prefixes = (prefixes,)
    out: list[str] = []
    for item in prefixes:
        item = str(item).strip().rstrip("_")
        if item and item not in out:
            out.append(item)
    return tuple(out)


@dataclass(frozen=True)
class EnvVar:
    """Declaration of one environment variable."""

    name: str
    type: str = "str"
    default: Any = None
    help: str = ""
    owner: str = "core"
    prefixed: bool = True
    choices: tuple[str, ...] = ()

    def __post_init__(self):
        if self.type not in ENV_TYPES:
            raise ValueError(f"Unknown env var type {self.type!r} for {self.name}")

    def names(self, prefixes: Any = None) -> tuple[str, ...]:
        """Real variable names, in priority order."""
        if not self.prefixed:
            return (self.name,)
        return tuple(f"{p}_{self.name}" for p in normalize_prefixes(prefixes))

    def coerce(self, raw: str, source: str | None = None) -> Any:
        """Convert a raw string; errors name *source* (the variable read)."""
        source = source or self.name
        try:
            if self.type == "bool":
                return to_boolean(raw)
            if self.type == "int":
                return int(raw)
            if self.type == "float":
                return float(raw)
            if self.type == "choice":
                value = raw.strip().lower()
                if value not in self.choices:
                    raise ValueError(
                        f"{source} must be one of {sorted(self.choices)}, got {raw!r}"
                    )
                return value
        except ValueError as err:
            if str(err).startswith(source):
                raise
            raise ValueError(f"{source}: {err}") from None
        return raw


@dataclass(frozen=True)
class EnvValue:
    """Result of resolving an :class:`EnvVar`."""

    var: EnvVar
    value: Any
    source: str | None = None  # variable that supplied it, None if unset
    raw: str | None = None
    tried: tuple[str, ...] = field(default=())

    @property
    def is_set(self) -> bool:
        """Whether a variable supplied the value (else it is the default)."""
        return self.source is not None


def resolve(
    var: EnvVar, prefixes: Any = None, env: Mapping[str, str] | None = None
) -> EnvValue:
    """Resolve *var*: first set name wins, else the declared default.

    *env* defaults to ``os.environ`` and can be injected for tests.
    """
    env = os.environ if env is None else env
    tried = var.names(prefixes)
    for name in tried:
        raw = env.get(name)
        if raw is not None:
            return EnvValue(var, var.coerce(raw, name), name, raw, tried)
    return EnvValue(var, var.default, None, None, tried)


def node_prefixes(node: Any) -> tuple[str, ...]:
    """Prefixes configured by ``Meta.env_prefixes`` for *node* (closest wins)."""
    return normalize_prefixes(node.query_cfg_parents("env_prefixes", default=None))


def lookup(
    var: EnvVar, prefixes: Any = None, env: Mapping[str, str] | None = None
) -> tuple[str, str] | None:
    """First set ``(name, raw)`` for *var*, without coercion (lenient callers)."""
    env = os.environ if env is None else env
    for name in var.names(prefixes):
        raw = env.get(name)
        if raw is not None:
            return name, raw
    return None


def get(var: EnvVar, prefixes: Any = None, env: Mapping[str, str] | None = None):
    """Shortcut for ``resolve(...).value``."""
    return resolve(var, prefixes, env).value


def _resolve_safe(var, prefixes, env) -> EnvValue:
    try:
        return resolve(var, prefixes, env)
    except ValueError:
        return EnvValue(var, None, None, None, var.names(prefixes))


class EnvRegistry:
    """Ordered collection of declared env vars, keyed by unprefixed name."""

    def __init__(self):
        self._vars: dict[tuple[str, bool], EnvVar] = {}

    def register(self, var: EnvVar) -> EnvVar:
        """Add *var* (idempotent for an identical declaration)."""
        key = (var.name, var.prefixed)
        known = self._vars.get(key)
        if known is not None and known != var:
            raise ValueError(f"Env var {var.name} already declared differently")
        self._vars[key] = var
        return var

    def declare(self, name: str, type: str = "str", **kwargs) -> EnvVar:
        """Create and register an :class:`EnvVar`."""
        return self.register(EnvVar(name, type, **kwargs))

    def all(self) -> list[EnvVar]:
        """All declared variables, sorted by owner then name."""
        return sorted(self._vars.values(), key=lambda v: (v.owner, v.name))

    def resolve_all(
        self, prefixes: Any = None, env: Mapping[str, str] | None = None
    ) -> list[EnvValue]:
        """Resolve every declared variable (invalid values are reported, not raised)."""
        return [_resolve_safe(var, prefixes, env) for var in self.all()]

    def __iter__(self):
        return iter(self.all())

    def __len__(self):
        return len(self._vars)


REGISTRY = EnvRegistry()


def declare(name: str, type: str = "str", **kwargs) -> EnvVar:
    """Declare *name* in the default registry."""
    return REGISTRY.declare(name, type, **kwargs)
