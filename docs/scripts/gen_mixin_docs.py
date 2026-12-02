"""Generate the mixin reference pages into ``content/references/comp/``.

Everything is introspected from ``clak.comp`` (flags, Meta settings, hooks,
parents, ``--help``). Optional per-class extras live next to the code in a
``__doc_meta__`` dict, merged along the MRO (keys: ``category``, ``requires``,
``ctx``, ``example``, ``variants``, ``help_variants``, ``samples``).

Categories: ``views`` (illustrated with the rendered output of fake data),
``options`` (mixins adding CLI flags, illustrated with ``--help``) and a
temporary ``other`` bucket for what is not categorized yet.

Usage: ``python scripts/gen_mixin_docs.py [OUTPUT_DIR]``
"""

from __future__ import annotations

import inspect
import io
import os
import sys
from contextlib import redirect_stderr, redirect_stdout, suppress
from pathlib import Path

os.environ.setdefault("CLAK_COLORS", "false")
os.environ.setdefault("NO_COLOR", "1")
os.environ.setdefault("COLUMNS", "88")
sys.argv[0] = "app"  # stable ``usage:`` prog name in generated help

from importlib import import_module  # noqa: E402

from clak import Parser  # noqa: E402
from clak.comp import _LAZY_EXPORTS  # noqa: E402
from clak.core.descriptors import Argument, MetaSetting, SubParser  # noqa: E402
from clak.core.parser import CLI_HOOK_PREFIX  # noqa: E402

META_PREFIX = "meta__config__"
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "content/references/comp"

CATEGORIES = {
    "views": ("Views", "Render command results: tables, text and structured data."),
    "options": ("Options", "Mixins that add CLI flags and settings to an app."),
    "other": ("Other", "Not categorized yet."),
}

# Fallback when a class carries no ``__doc_meta__["category"]``.
CATEGORY_BY_MODULE = {
    "clak.comp.views": "views",
    "clak.comp.config": "options",
    "clak.comp.logging": "options",
    "clak.comp.runtime": "options",
    "clak.comp.inspect": "options",
    "clak.comp.completion": "options",
    "clak.comp.help": "options",
    "clak.comp.api": "options",
}

# Categories rendered as one page per family (others: a single page).
SPLIT_BY_FAMILY = {"options"}

FAMILIES = {
    "clak.comp.views": "Views",
    "clak.comp.config": "Config & XDG paths",
    "clak.comp.completion": "Completion",
    "clak.comp.logging": "Logging",
    "clak.comp.runtime": "Runtime",
    "clak.comp.inspect": "Inspect",
    "clak.comp.help": "Help",
    "clak.comp.api": "API",
}

USERS = [
    {"name": "ada", "role": "admin", "city": "London"},
    {"name": "linus", "role": "dev", "city": "Helsinki"},
    {"name": "grace", "role": "dev", "city": "New York"},
]
RECORD = {"name": "ada", "role": "admin", "tags": ["math", "engines"]}
MARKUP = "# Release notes\n\nVersion **1.2** adds:\n\n- tables\n- `--format json`"


def _composite():
    from clak.views import CompositeView, ListView, RawView

    return CompositeView(
        [("users", ListView(USERS)), ("notes", RawView("3 users, 2 roles"))]
    )


# Default fake data and runs per view mixin (override: ``__doc_meta__["samples"]``).
# ``data`` may be a callable returning the payload of ``cli_run``.
DEFAULT_SAMPLES = {
    "ListViewMixin": {
        "data": USERS,
        "runs": [[], ["--columns", "name,role"], ["--add-index"], ["--format", "json"]],
    },
    "ShowViewMixin": {
        "data": {"name": "ada", "role": "admin", "city": "London"},
        "runs": [[], ["--format", "json"]],
    },
    "DataViewMixin": {
        "data": RECORD,
        "runs": [
            ["--format", "json"],
            ["--format", "yaml"],
            ["--format", "json", "--compact"],
        ],
    },
    "PprintViewMixin": {"data": RECORD, "runs": [[], ["--line-length", "30"]]},
    "RawViewMixin": {"data": "plain text, printed as is", "runs": [[]]},
    "MarkdownViewMixin": {"data": MARKUP, "runs": [[], ["--format", "raw"]]},
    "RstViewMixin": {
        "data": "Release notes\n=============\n\nVersion **1.2** adds tables.",
        "runs": [[], ["--format", "raw"]],
    },
    "CompositeViewMixin": {"data": _composite, "runs": [[], ["--format", "json"]]},
}


def doc_meta(cls: type) -> dict:
    """``__doc_meta__`` merged along the MRO (subclass keys win)."""
    merged: dict = {}
    for base in reversed(cls.__mro__):
        merged.update(vars(base).get("__doc_meta__") or {})
    return merged


def category_of(cls: type) -> str:
    return doc_meta(cls).get("category") or CATEGORY_BY_MODULE.get(
        cls.__module__, "other"
    )


def load_classes() -> dict[str, type]:
    """Public classes of ``clak.comp`` (aliases collapsed on the real name)."""
    seen: dict[type, str] = {}
    for name, module in _LAZY_EXPORTS.items():
        obj = getattr(import_module(module), name)
        if not inspect.isclass(obj):
            continue
        # Keep the canonical class name (``ClakInspect`` is an alias).
        seen.setdefault(obj, obj.__name__)
    return {name: cls for cls, name in seen.items()}


def summary(cls: type) -> tuple[str, str]:
    """(first line, rest) of the class own docstring."""
    doc = inspect.cleandoc(vars(cls).get("__doc__") or "")
    head, _, rest = doc.partition("\n")
    return head.strip(), rest.strip()


def own_items(cls: type, kind: type) -> dict:
    return {k: v for k, v in vars(cls).items() if isinstance(v, kind)}


def _blank_before_lists(text: str) -> str:
    """Markdown needs a blank line before a list that follows a paragraph line."""
    out: list[str] = []
    for line in text.splitlines():
        is_item = (
            line.lstrip().startswith(("- ", "* "))
            or line.lstrip()[:2].rstrip(".").isdigit()
        )
        if (
            is_item
            and out
            and out[-1].strip()
            and not out[-1].lstrip().startswith(("- ", "* "))
            and not out[-1][:1].isspace()
        ):
            out.append("")
        out.append(line)
    return "\n".join(out)


def md_escape(text: object) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def parent_chain(cls: type) -> list[type]:
    """Direct bases that belong to ``clak.comp`` (private ones included)."""
    return [
        b
        for b in cls.__bases__
        if b.__module__.startswith("clak.comp") and b is not object
    ]


def _scrub(text: str) -> str:
    """Drop machine-specific paths and trailing blanks from captured help."""
    return text.replace(str(Path.home()), "~").rstrip()


def render_help(cls: type, argv: list[str] | None = None) -> str:
    """``--help`` of ``cls`` mixed into a bare Parser (flags of this mixin only)."""
    base = (
        cls
        if issubclass(cls, Parser)
        else type("app", (cls, Parser), {"__doc__": "App."})
    )
    buf = io.StringIO()
    try:
        app = base(parse=False)
        if argv:
            with redirect_stdout(buf), redirect_stderr(buf), suppress(SystemExit):
                app.dispatch(argv)
            return _scrub(buf.getvalue())
        return _scrub(app.parser.format_help())
    except Exception as err:  # noqa: BLE001 - docs must not crash on one mixin
        return f"(help unavailable: {type(err).__name__}: {err})"


def render_sample(cls: type, data, argv: list[str]) -> str:
    """Output of ``cls`` rendering ``data`` (what ``cli_run`` returns) with ``argv``."""
    payload = data() if callable(data) else data
    app_cls = type(
        "app", (cls, Parser), {"__doc__": "App.", "cli_run": lambda _self, **_: payload}
    )
    buf = io.StringIO()
    try:
        with redirect_stdout(buf), redirect_stderr(buf), suppress(SystemExit):
            app_cls(parse=False).dispatch(argv)
        return _scrub(buf.getvalue())
    except Exception as err:  # noqa: BLE001
        return f"(sample unavailable: {type(err).__name__}: {err})"


def samples_for(name: str, cls: type) -> dict | None:
    return doc_meta(cls).get("samples") or DEFAULT_SAMPLES.get(name)


def _fenced(text: str, indent: str = "") -> list[str]:
    return [
        f"{indent}```text",
        *(f"{indent}{ln}".rstrip() for ln in text.splitlines()),
        f"{indent}```",
    ]


def render_class(name: str, cls: type, known: dict[str, type], level: int = 2) -> str:
    head, rest = summary(cls)
    extra = doc_meta(cls)
    is_view = category_of(cls) == "views"
    out = ["#" * level + f" `{name}` {{#{name.lower()}}}", ""]
    out.append(head or "*No description yet.*")
    out.append("")
    if rest:
        out += [_blank_before_lists(rest), ""]
    if extra.get("requires"):
        out += [f'!!! note "Requires"\n    {extra["requires"]}', ""]

    parents = parent_chain(cls)
    if parents:
        links = ", ".join(
            f"[`{p.__name__}`](#{p.__name__.lower()})"
            if p.__name__ in known
            else f"`{p.__name__}`"
            for p in parents
        )
        out += [f"**Builds on:** {links}", ""]
    if extra.get("variants"):
        out += ["**Variants:** " + ", ".join(f"`{v}`" for v in extra["variants"]), ""]

    flags = own_items(cls, Argument)
    if flags:
        out += ["| Flag | Default | Description |", "|---|---|---|"]
        for dest, arg in flags.items():
            names = ", ".join(arg.flag_strings(dest)) or dest
            kw = arg.kwargs
            default = kw.get("default", "")
            out.append(
                f"| `{md_escape(names)}` | {md_escape(default)} | {md_escape(kw.get('help', ''))} |"
            )
        out.append("")

    meta = {
        k[len(META_PREFIX) :]: v
        for k, v in own_items(cls, MetaSetting).items()
        if k.startswith(META_PREFIX)
    }
    meta_defaults = {
        k[len("meta__") :]: v
        for k, v in vars(cls).items()
        if k.startswith("meta__") and not k.startswith(META_PREFIX)
    }
    if meta or meta_defaults:
        out += ["| Meta setting | Default | Description |", "|---|---|---|"]
        for key, setting in meta.items():
            out.append(
                f"| `{key}` | {md_escape(meta_defaults.get(key, ''))} "
                f"| {md_escape(setting.kwargs.get('help', ''))} |"
            )
        for key, value in meta_defaults.items():
            if key not in meta:
                out.append(f"| `{key}` | {md_escape(value)} | Set by this mixin |")
        out.append("")

    cmds = own_items(cls, SubParser)
    if cmds:
        out += ["**Sub-commands:** " + ", ".join(f"`{c}`" for c in cmds), ""]
    hooks = sorted(k for k in vars(cls) if k.startswith(CLI_HOOK_PREFIX))
    if hooks:
        out += ["**Hooks:** " + ", ".join(f"`{h}`" for h in hooks), ""]
    if extra.get("ctx"):
        out += [
            "**Publishes on ctx:** " + ", ".join(f"`{c}`" for c in extra["ctx"]),
            "",
        ]
    if extra.get("example"):
        out += ["```python", extra["example"].strip("\n"), "```", ""]

    samples = samples_for(name, cls) if is_view else None
    if samples:
        out += ["**Example** (fake data):", ""]
        for argv in samples["runs"]:
            label = " ".join(["app", *argv])
            out += [f'=== "`{label}`"', ""]
            out += _fenced(render_sample(cls, samples["data"], argv), "    ") + [""]
    elif not is_view:
        helps = extra.get("help_variants") or [None]
        if flags or cmds or extra.get("help_variants"):
            for argv in helps:
                label = "app " + " ".join(argv) if argv else "app --help"
                out += [f'??? example "`{label}`"', ""]
                out += _fenced(render_help(cls, argv), "    ") + [""]
    return "\n".join(out)


def build(out_dir: Path) -> list[str]:
    classes = load_classes()
    by_category: dict[str, dict[str, list[str]]] = {}
    for name, cls in classes.items():
        by_category.setdefault(category_of(cls), {}).setdefault(
            cls.__module__, []
        ).append(name)

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.md"):
        old.unlink()

    index = [
        "# Components reference",
        "",
        "<!-- Generated by docs/scripts/gen_mixin_docs.py: do not edit. -->",
        "",
        "Mixins are listed before `Parser`: `class App(LoggingOptMixin, Parser)`.",
        "",
    ]
    nav: list[str] = ["  - index.md"]
    pages: list[str] = []

    def write_page(
        slug: str,
        title: str,
        blurb: str,
        modules: list[str],
        families: dict,
        level: int,
    ):
        page = [f"# {title}", "", "<!-- Generated: do not edit. -->", "", blurb, ""]
        rows = []
        for module in modules:
            for name in sorted(families[module]):
                cls = classes[name]
                head, _ = summary(cls)
                flags = ", ".join(
                    f"`{a.flag_strings(d)[0]}`"
                    for d, a in own_items(cls, Argument).items()
                    if a.flag_strings(d)
                )
                rows.append((name, head, flags))
                page += [render_class(name, cls, classes, level), ""]
        (out_dir / f"{slug}.md").write_text("\n".join(page).rstrip() + "\n")
        pages.append(slug)
        return rows

    for cat, (cat_title, cat_blurb) in CATEGORIES.items():
        families = by_category.get(cat)
        if not families:
            continue
        modules = [m for m in FAMILIES if m in families]
        index += [f"## {cat_title}", "", cat_blurb, ""]
        if cat in SPLIT_BY_FAMILY:
            nav.append(f"  - {cat_title}:")
            index += ["| Mixin | Description | Flags |", "|---|---|---|"]
            for module in modules:
                slug = module.rsplit(".", 1)[1]
                rows = write_page(
                    slug, FAMILIES[module], cat_blurb, [module], families, 2
                )
                nav.append(f"      - {FAMILIES[module]}: {slug}.md")
                for name, head, flags in rows:
                    index.append(
                        f"| [`{name}`]({slug}.md#{name.lower()}) | {md_escape(head)} | {flags} |"
                    )
        else:
            rows = write_page(cat, cat_title, cat_blurb, modules, families, 2)
            nav.append(f"  - {cat_title}: {cat}.md")
            index += ["| Mixin | Description |", "|---|---|"]
            for name, head, _ in rows:
                index.append(
                    f"| [`{name}`]({cat}.md#{name.lower()}) | {md_escape(head)} |"
                )
        index.append("")

    # Inheritance tree (private bases shown too).
    tree = ["## Hierarchy", "", "```text"]
    roots = [c for c in classes.values() if not parent_chain(c)]

    def walk(cls: type, depth: int) -> None:
        tree.append("  " * depth + cls.__name__)
        for other in classes.values():
            if cls in other.__bases__:
                walk(other, depth + 1)

    for root in sorted(roots, key=lambda c: c.__name__):
        walk(root, 0)
    tree += ["```", ""]
    index += tree
    (out_dir / "index.md").write_text("\n".join(index).rstrip() + "\n")
    (out_dir / ".nav.yml").write_text("---\nnav:\n" + "\n".join(nav) + "\n")
    return pages


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    pages = build(out)
    print(f"Generated {len(pages) + 1} pages in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
