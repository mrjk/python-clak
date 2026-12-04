"""Node tree and ``Meta`` configuration lookup (base of ParserNode).

A setting ``<name>`` is declared with ``meta__config__<name>`` and read, in
order, from ``self._<name>``, ``self.Meta.<name>`` then ``self.meta__<name>``.
"""

import copy
from typing import Any

from clak.common import UNSET, Sentinel
from clak.exception import ConfigurationError, MissingMetaError

__all__ = ["NOT_SET", "Node", "query_cfg"]


NOT_SET = Sentinel("<NOT_SET>")  # falsy "no value" marker, distinct from None


def query_cfg(obj, name, default=UNSET):
    """Read setting *name* on *obj* (a node or a node class), no parent walk.

    Lookup: ``_<name>``, ``Meta.<name>``, ``meta__<name>``, then *default*.
    Dict/list values are copied. Raises ``IndexError`` when nothing matches.
    """
    out = getattr(obj, f"_{name}", NOT_SET)
    if out is NOT_SET:
        out = getattr(getattr(obj, "Meta", None), name, NOT_SET)
    if out is NOT_SET:
        out = getattr(obj, f"meta__{name}", NOT_SET)
    if out is NOT_SET:
        if default is UNSET:
            raise IndexError(
                f"Setting '{name}' has not been declared before being used in '{obj!r}'"
            )
        return default

    if isinstance(out, (dict, list)):
        out = copy.copy(out)
    return out


class Node:
    "A named node in a parent/children tree with Meta settings lookup"

    name: str | None = None
    parent: "Node | None" = None

    class Meta:
        """Class-level configuration overrides (empty container)."""

    def __init__(self, name=None, parent=None):
        self.name = self.__class__.__name__ if name is None else name
        if not isinstance(self.name, str):
            raise TypeError(f"Node name must be a str, got {type(self.name).__name__}")

        self.parent = parent
        if not isinstance(self.parent, (Node, type(None))):
            raise TypeError(
                f"Node parent must be a Node or None, got {type(self.parent).__name__}"
            )

    def get_hierarchy(self):
        "Return the nodes from the root down to self"
        hierarchy = []
        current = self
        while current is not None:
            hierarchy.append(current)
            current = current.parent
        hierarchy.reverse()
        return hierarchy

    def get_fname(self, attr="name"):
        "Return the dotted full name of the node (from ``attr`` of each node)"
        return ".".join(getattr(x, attr, None) or "" for x in self.get_hierarchy())

    def query_cfg_parents(
        self, name: str, default: Any = UNSET, include_self: bool = True
    ) -> Any:
        """Query a setting from this node (or its parent) up to the root.

        The setting must be declared (``meta__config__<name>``) on at least
        one node of the lookup chain; values are then read from every node,
        closest first, so a plain subcommand's ``Meta`` overrides a setting
        declared by a mixin on an ancestor.

        Raises:
            MissingMetaError: The setting is not declared in the lookup chain
            ConfigurationError: No value found and no default provided
        """
        declare_attr = f"meta__config__{name}"
        node = self if include_self else self.parent
        if node is None:
            if default is not UNSET:
                return default
            raise ConfigurationError(self._not_declared_msg(name))

        # Single pass, closest node first: remember the first value found and
        # whether any node of the chain declares the setting.
        declared = False
        found = NOT_SET
        while node is not None:
            if not declared and getattr(node, declare_attr, None) is not None:
                declared = True
            if found is NOT_SET:
                found = node.query_cfg_inst(name, default=NOT_SET)
            if declared and found is not NOT_SET:
                return found
            node = node.parent

        if not declared:
            raise MissingMetaError(
                f"Missing '{declare_attr}', "
                f"this option has not been declared in any parents of {self!r}"
            )
        if default is UNSET:
            raise ConfigurationError(self._not_declared_msg(name))
        return default

    def _not_declared_msg(self, name: str) -> str:
        return f"Setting '{name}' has not been declared in hierarchy of '{self!r}'"

    def query_cfg_inst(self, name, default=UNSET):
        """Query a setting on this node only (dict/list values are copied).

        Lookup: ``self._<name>``, ``self.Meta.<name>``, ``self.meta__<name>``,
        then *default*. Raises ``IndexError`` when nothing matches.
        """
        return query_cfg(self, name, default)
