"""JSON / YAML / CSV text serialization shared by every view.

JSON / YAML helpers return text without a trailing newline; CSV keeps the
line endings written by :mod:`csv`.
"""

from __future__ import annotations

import csv
import io
import json

from clak._optional import require

STRUCTURED_FORMATS = frozenset({"json", "yaml"})


def unsupported_format(fmt, choices) -> ValueError:
    """The error for a format outside *choices*."""
    return ValueError(f"Unsupported format {fmt!r}, choose one of: {sorted(choices)}")


def check_format(fmt, allowed, choices=None) -> None:
    """Raise ``ValueError`` unless *fmt* is in *allowed*.

    The message lists *choices* (default: *allowed*).
    """
    if fmt not in allowed:
        raise unsupported_format(fmt, allowed if choices is None else choices)


def require_yaml():
    """Import PyYAML or raise ClakUserError with the config extra hint."""
    return require("yaml", "YAML output")


def dump_json(obj, *, compact: bool = False) -> str:
    """JSON text; unknown objects are stringified."""
    return json.dumps(obj, indent=None if compact else 2, default=str)


_NO_ALIAS_DUMPERS: dict = {}


def _safe_dumper(yaml, anchors: bool):
    """Safe dumper class; the no-anchor variant is built once, not per call.

    The pure-Python ``SafeDumper`` is kept on purpose: libyaml's
    ``CSafeDumper`` is faster but escapes non-BMP characters (emoji) and drops
    the ``...`` end marker of top-level scalars, so its output differs.
    """
    base = yaml.SafeDumper
    if anchors:
        return base
    dumper = _NO_ALIAS_DUMPERS.get(base)
    if dumper is None:

        class _NoAliasDumper(base):
            def ignore_aliases(self, _data):
                """Always expand shared references."""
                return True

        dumper = _NO_ALIAS_DUMPERS[base] = _NoAliasDumper
    return dumper


def dump_yaml(obj, *, anchors: bool = True, yaml=None, **kwargs) -> str:
    """Block-style YAML text in insertion order (safe dumper).

    ``anchors=False`` expands shared references instead of emitting
    ``&anchor`` / ``*alias``. Extra *kwargs* go to ``yaml.dump``.
    """
    yaml = yaml or require_yaml()
    dumper = _safe_dumper(yaml, anchors)
    text = yaml.dump(
        obj, Dumper=dumper, sort_keys=False, default_flow_style=False, **kwargs
    )
    return text.rstrip("\n")


def dump(obj, fmt: str, **kwargs) -> str:
    """Serialize *obj* as ``json`` or ``yaml``."""
    if fmt == "json":
        return dump_json(obj, **kwargs)
    if fmt == "yaml":
        return dump_yaml(obj, **kwargs)
    raise unsupported_format(fmt, STRUCTURED_FORMATS)


def dump_csv(rows, headers) -> str:
    """CSV text with a header row (``\\r\\n`` line endings, as csv writes)."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue()
