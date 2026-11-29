"""Clak-owned usage line must match argparse's ``format_usage`` byte for byte."""

import pytest

from clak import Argument, Command, Parser
from clak.core.help_render import usage_text


class Rich(Parser):
    "Parser exercising every usage token shape."

    class Meta:
        name = "prog"

    verbose = Argument("-v", action="store_true", help="verbose")
    required = Argument("--req", required=True, help="req")
    mode = Argument("--mode", choices=["a", "b"], help="mode")
    pair = Argument("--pair", nargs=2, metavar=("K", "V"))
    many = Argument("--many", nargs="+")
    toggle = Argument("--toggle", action="store_true", exclusive_group="x")
    other = Argument("--other", action="store_true", exclusive_group="x")
    yes = Argument("--yes", action="store_true", exclusive_group="y", option_group="G")
    no = Argument("--no", action="store_true", exclusive_group="y", option_group="G")
    src = Argument("src", help="source")
    opt = Argument("opt", nargs="?")
    rest = Argument("rest", nargs="*")


class Plain(Parser):
    class Meta:
        help_usage = "custom %(prog)s [stuff]"

    a = Argument("--aaa")


class Tree(Parser):
    "Tree"

    class Sub1(Command):
        "one"

        name = Argument("name")

    class Sub2(Command):
        "two"


def _nodes(node):
    yield node
    for child in node.children.values():
        yield from _nodes(child)


@pytest.mark.parametrize("cls", [Rich, Plain, Tree])
@pytest.mark.parametrize("columns", ["30", "60", "80", "200"])
def test_usage_matches_argparse(cls, columns, monkeypatch):
    monkeypatch.setenv("COLUMNS", columns)
    root = cls(parse=False)
    for node in _nodes(root):
        assert usage_text(node) == node.parser.format_usage()
