"""Dataset: the single data contract between ``cli_run`` results and formatters.

Like cliff's ``(columns, rows)``: every formatter consumes a validated
:class:`Dataset` instead of guessing at free-form payloads.

``kind="list"`` is many rows (cliff ``Lister``); ``kind="one"`` is a single
row (cliff ``ShowOne``). Values are kept untouched (no display adaptation);
a cell absent from its source row is :data:`MISSING`.

:meth:`Dataset.from_payload` accepts the shapes the views accept today, plus
the cliff-style ``(columns, rows)`` tuple.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from clak.exception import ClakAppError

Kind = Literal["list", "one"]
KINDS = frozenset({"list", "one"})


class ViewDataError(ClakAppError, ValueError):
    """A ``cli_run`` payload does not fit the view contract (developer bug)."""


class _Missing:
    """Sentinel: the cell does not exist in its source row."""

    __slots__ = ()

    def __repr__(self):
        return "MISSING"

    def __bool__(self):
        return False


MISSING: Any = _Missing()


def _is_seq(value) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes))


@dataclass(frozen=True)
class Dataset:
    """Validated tabular data.

    Attributes:
        columns: unique column names (``str``) or positions (``int``).
        rows: one tuple per row, each as wide as *columns*.
        kind: ``"list"`` (many rows) or ``"one"`` (exactly one row).
        index: optional row labels (dict keys / positions), same length as *rows*.
    """

    columns: tuple
    rows: tuple
    kind: Kind = "list"
    index: tuple | None = None

    def __post_init__(self):
        object.__setattr__(self, "columns", tuple(self.columns))
        object.__setattr__(self, "rows", tuple(tuple(row) for row in self.rows))
        if self.index is not None:
            object.__setattr__(self, "index", tuple(self.index))
        self.validate()

    def validate(self) -> None:
        """Raise :class:`ViewDataError` if the invariants do not hold."""
        if self.kind not in KINDS:
            raise ViewDataError(f"kind must be one of {sorted(KINDS)}, got {self.kind!r}")
        for col in self.columns:
            if isinstance(col, bool) or not isinstance(col, (str, int)):
                raise ViewDataError(
                    f"column names must be str or int, got {type(col).__name__}: {col!r}"
                )
        if len(set(self.columns)) != len(self.columns):
            dupes = sorted({str(c) for c in self.columns if self.columns.count(c) > 1})
            raise ViewDataError(f"duplicate columns: {dupes}")
        width = len(self.columns)
        for idx, row in enumerate(self.rows):
            if len(row) != width:
                raise ViewDataError(
                    f"row {idx} has {len(row)} cells, expected {width} "
                    f"(columns: {list(self.columns)})"
                )
        if self.kind == "one" and len(self.rows) != 1:
            raise ViewDataError(f"kind 'one' needs exactly 1 row, got {len(self.rows)}")
        if self.index is not None and len(self.index) != len(self.rows):
            raise ViewDataError(
                f"index has {len(self.index)} labels for {len(self.rows)} rows"
            )

    def __len__(self) -> int:
        return len(self.rows)

    def to_records(self) -> list[dict]:
        """Rows as dicts keyed by column; :data:`MISSING` cells are omitted."""
        return [
            {col: val for col, val in zip(self.columns, row) if val is not MISSING}
            for row in self.rows
        ]

    # Constructors
    # ==============================

    @classmethod
    def from_payload(cls, payload: Any, kind: Kind = "list") -> "Dataset":
        """Normalize *payload* (see module docstring) or raise ViewDataError.

        ``kind="list"``: ``(columns, rows)``; a list of mappings / sequences;
        a mapping of mappings (keys become *index*); a mapping of scalars
        (single ``Value`` column, keys as *index*).

        ``kind="one"``: ``(columns, values)``; a mapping (one column per key)
        or a sequence (one column per position).
        """
        if kind not in KINDS:
            raise ViewDataError(f"kind must be one of {sorted(KINDS)}, got {kind!r}")
        if isinstance(payload, cls):
            if payload.kind != kind:
                raise ViewDataError(
                    f"Dataset is kind {payload.kind!r}, view expects {kind!r}"
                )
            return payload
        if isinstance(payload, tuple) and len(payload) == 2 and _is_seq(payload[0]):
            return cls._from_pair(payload[0], payload[1], kind)
        if kind == "one":
            return cls._one(payload)
        return cls._list(payload)

    @classmethod
    def _from_pair(cls, columns, data, kind) -> "Dataset":
        if kind == "one":
            if isinstance(data, Mapping):
                data = [data.get(col, MISSING) for col in columns]
            if not _is_seq(data):
                raise ViewDataError(
                    f"values must be a sequence, got {type(data).__name__}"
                )
            return cls(columns, [data], "one")
        if not isinstance(data, Iterable) or isinstance(data, (str, bytes, Mapping)):
            raise ViewDataError(
                f"rows must be an iterable of rows, got {type(data).__name__}"
            )
        rows = []
        for idx, row in enumerate(data):
            if isinstance(row, Mapping):
                row = [row.get(col, MISSING) for col in columns]
            elif not _is_seq(row):
                raise ViewDataError(
                    f"row {idx} must be a sequence or mapping, got {type(row).__name__}"
                )
            rows.append(row)
        return cls(columns, rows, "list")

    @classmethod
    def _one(cls, payload) -> "Dataset":
        if isinstance(payload, Mapping):
            return cls(list(payload.keys()), [list(payload.values())], "one")
        if _is_seq(payload):
            return cls(list(range(len(payload))), [list(payload)], "one")
        raise ViewDataError(
            f"A 'one' payload must be a mapping, a sequence or (columns, values), "
            f"got {type(payload).__name__}"
        )

    @classmethod
    def _list(cls, payload) -> "Dataset":
        if isinstance(payload, Mapping):
            index, items = list(payload.keys()), list(payload.values())
        elif _is_seq(payload):
            index, items = None, list(payload)
        else:
            raise ViewDataError(
                "A 'list' payload must be a sequence, a mapping or "
                f"(columns, rows), got {type(payload).__name__}"
            )
        if not items:
            return cls((), (), "list", index)

        if all(isinstance(item, Mapping) for item in items):
            columns: list = []
            for item in items:
                columns.extend(key for key in item if key not in columns)
            rows = [[item.get(col, MISSING) for col in columns] for item in items]
            return cls(columns, rows, "list", index)

        if all(_is_seq(item) for item in items):
            width = max(len(item) for item in items)
            rows = [list(item) + [MISSING] * (width - len(item)) for item in items]
            return cls(list(range(width)), rows, "list", index)

        if isinstance(payload, Mapping) and not any(
            isinstance(item, Mapping) or _is_seq(item) for item in items
        ):
            return cls(["Value"], [[item] for item in items], "list", index)

        kinds = sorted({type(item).__name__ for item in items})
        raise ViewDataError(
            f"Rows must all be mappings or all be sequences, got mixed/unsupported: {kinds}"
        )
