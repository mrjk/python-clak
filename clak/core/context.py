"""Typed execution context passed to hooks, ``cli_group``, and ``cli_run``."""

from dataclasses import dataclass, field
from typing import Any

from clak.common import UI_SETTINGS_KEY, ObjectNamespace


class CliArgs(ObjectNamespace):
    """Parsed CLI destinations attached as ``ctx.args``."""


@dataclass(kw_only=True, eq=False, repr=False)
class ClakContext(ObjectNamespace):
    """Per-dispatch CLI context.

    One instance is created in ``cli_execute`` and mutated as the command
    hierarchy walks (``ctx.runtime``, ``ctx.args``, ``ctx.cli_self``, ...).
    ``ctx.plugins`` holds mixin payloads and ``ctx.data`` is free scratch
    space; both are plain dicts. ``cli_group`` receives ``**ctx.as_kwargs()``.
    """

    # Each field is declared once; ``__dict__`` keys (and thus ``as_kwargs``)
    # are exactly these names plus lazily cached ``facts``. Mixin-owned fields
    # (set by their hooks, ``None``/empty otherwise) are declared at the end so
    # they are part of the contract and always reach ``cli_group(**kwargs)``.
    registry: dict
    name: str
    app_name: str
    app_proc_name: Any
    cli_self: Any
    cli_root: Any
    cli_depth: int
    cli_commands: list
    args: CliArgs
    runtime: Any
    settings: Any = None
    data: dict = field(default_factory=dict)
    plugins: dict = field(default_factory=dict)
    # Walk state, mutated by ``cli_execute`` while visiting the hierarchy.
    cli_first: bool = True
    cli_state: Any = None
    cli_parent: Any = None
    cli_parents: list = field(default_factory=list)
    cli_children: dict = field(default_factory=dict)
    cli_last: bool = False
    cli_hooks: dict = field(default_factory=dict)
    cli_index: int = 0
    # Published by mixins (also under ``ctx.plugins``), see ``clak.comp``.
    work_dir: str | None = None  # WorkDirMixin
    config: dict | None = None  # XDGConfFileMixin, else None
    interactive: bool | None = None  # RuntimeOptMixin
    assume_yes: bool | None = None  # RuntimeOptMixin

    def __post_init__(self):
        # Copy so callers' dicts are never shared with the context.
        self.data = {} if self.data is None else dict(self.data)
        self.plugins = {} if self.plugins is None else dict(self.plugins)

    @property
    def facts(self):
        """OS/process facts (:class:`~clak.runtime.facts.FactsInfo`), built on first use."""
        facts = self.__dict__.get("facts")
        if facts is None:
            from clak.runtime.facts import detect_facts

            facts = self.__dict__["facts"] = detect_facts()
        return facts

    @property
    def view_settings(self) -> dict:
        """View render settings: terminal facts, then view mixin settings.

        Mixin settings live in ``ctx.plugins['view_settings']``; ``term_width``
        / ``stdout_tty`` come from ``ctx.runtime`` and ``clak_colors`` from
        ``ctx.settings`` unless a mixin set them.
        """
        out = {}
        if self.runtime is not None:
            out["term_width"] = self.runtime.term_width
            out["stdout_tty"] = self.runtime.stdout_tty
        if self.settings is not None:
            out["clak_colors"] = self.settings.colors
        out.update(self.plugins.get("view_settings") or {})
        return out

    @property
    def ui_settings(self) -> dict:
        """Copy of UI settings (also in ``ctx.plugins['ui_settings']``)."""
        return dict(self.plugins.get(UI_SETTINGS_KEY) or {})

    def as_kwargs(self) -> dict:
        """Context fields as a dict (same keys as ``__dict__``)."""
        return dict(self.__dict__)
