"""Typing base shared by component mixins.

Mixins are combined with ``Parser`` at class-definition time and call its
methods (``query_cfg_parents``, ``_prepare_argument``, ``cli_run``...). For
type checkers, ``MixinBase`` is ``ParserNode``; at runtime it is ``object`` so
the MRO of user classes is unchanged.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from clak.core.parser import ParserNode as MixinBase
else:
    MixinBase = object

__all__ = ["MixinBase"]
