"""Unit tests for the parser (Parser, Argument, Command).

This module contains test cases for the parser functionality including:
- Basic argument parsing
- Subcommand handling
- Help text generation
- Exception handling
- Command execution flow
"""

import argparse
import logging
import sys
from unittest.mock import patch

import pytest

from clak import Arg, Argument, Command, Opt, Parser, ParserNode
from clak.core.descriptors import first_doc_line, prepare_docstring
from clak.exception import ClakUserError

pytestmark = pytest.mark.tags("unit-tests")


# Basic Parser Tests
def test_parser_initialization():
    """Test basic parser initialization."""
    parser = ParserNode()
    parser.name = "test"  # Set name after initialization
    assert parser.name == "test"
    assert parser.key is None
    assert parser.meta__subcommands_dict == {}
    assert isinstance(parser.registry, dict)


def test_parser_with_arguments():
    """Test parser with basic arguments."""
    parser = ParserNode()
    # Create a fresh parser without default arguments
    parser.parser = argparse.ArgumentParser(add_help=False, exit_on_error=False)
    parser.meta__arguments_dict = {
        "name": Argument("--name", help="Name argument"),
        "age": Argument("--age", type=int, help="Age argument"),
    }
    parser.add_arguments()

    args = parser.parse_args(["--name", "John", "--age", "25"])
    assert args.name == "John"
    assert args.age == 25


def test_argument_destination():
    """Test argument destination handling."""
    arg = Argument("--test-name", help="Test argument")
    assert arg._get_best_dest() == "test_name"

    arg = Argument("-t", "--test", help="Test argument")
    assert arg._get_best_dest() == "test"


def test_argument_flag_helpers():
    """Flag metadata lives on Argument (propagate / strings / suppress)."""
    flag = Argument("-v", "--verbose", action="store_true")
    assert flag.propagates() is True
    assert flag.flag_strings("verbose") == ("-v", "--verbose")
    assert flag.suppress_attach_overrides()["default"] == argparse.SUPPRESS

    positional = Argument("NAME")
    assert positional.flag_strings("name") == ()

    kept = Argument("--lock", action="store_true", propagate=False)
    assert kept.propagates() is False
    extra = kept.suppress_attach_overrides(extra={"option_group": "parent options"})
    assert extra["option_group"] == "parent options"


def test_parser_owns_dispatcher():
    """ParserNode composes a Dispatcher instead of mixins."""
    from clak.core._dispatch import Dispatcher

    parser = ParserNode()
    assert isinstance(parser.dispatcher, Dispatcher)
    assert parser.ctx is None
    assert parser.dispatcher.node is parser


def test_arg_opt_public_import():
    """Arg and Opt are optional helpers exported from clak."""
    from clak import Arg as TopArg
    from clak import Opt as TopOpt

    assert TopArg is Arg
    assert TopOpt is Opt
    assert issubclass(Arg, Argument)
    assert issubclass(Opt, Argument)
    assert isinstance(Arg("NAME"), Argument)
    assert isinstance(Opt("--verbose"), Argument)


def test_arg_opt_parse_happy_path():
    """Parser accepts Opt flags and Arg positionals like Argument."""

    class App(Parser):
        verbose = Opt("-v", "--verbose", action="store_true", help="Verbose")
        name = Arg("NAME", help="Who to greet")

        def cli_run(self, **_):
            return None

    app = App(parse=False, add_help=False)
    args = app.parse_args(["-v", "Ada"])
    assert args.verbose is True
    assert args.name == "Ada"

    args = app.parse_args(["Ada"])
    assert args.verbose is False
    assert args.name == "Ada"


def test_arg_rejects_option_flags():
    """Arg must not be given option flags."""
    with pytest.raises(ValueError, match="option flag '--miss-placed-option'"):
        Arg("--miss-placed-option")
    with pytest.raises(ValueError, match="option flag '--flag'"):
        Arg("NAME", "--flag")
    with pytest.raises(ValueError, match="option flag '-v'"):
        Arg("-v")


def test_opt_rejects_positionals():
    """Opt must not be given positional names."""
    with pytest.raises(ValueError, match="positional 'miss_placed_arg'"):
        Opt("miss_placed_arg")
    with pytest.raises(ValueError, match="positional 'NAME'"):
        Opt("-v", "NAME")


def test_opt_dest_derived_flag_allowed():
    """Opt with no names still uses dest-derived flags."""
    opt = Opt(action="store_true", help="Verbose")
    assert opt.args == ()


def test_arg_empty_names_rejected():
    """Arg() with no positional name must not become a dest-derived flag."""
    with pytest.raises(ValueError, match="requires a positional name"):
        Arg()
    with pytest.raises(ValueError, match="requires a positional name"):
        Arg(help="Who to greet")


def test_option_group_reuses_same_title():
    """Same option_group title reuses one argparse argument group."""

    class App(Parser):
        a = Argument("--alpha", option_group="Custom", help="A")
        b = Argument("--beta", option_group="Custom", help="B")
        c = Argument("--gamma", help="C")

        def cli_run(self, **_):
            return None

    app = App(parse=False, add_help=True)
    groups = getattr(app.parser, "_clak_argument_groups", {})
    assert list(groups) == ["Custom"]
    help_text = app.parser.format_help()
    assert help_text.count("Custom:") == 1
    assert "--alpha" in help_text
    assert "--beta" in help_text
    assert "--gamma" in help_text
    custom_idx = help_text.index("Custom:")
    assert help_text.index("--alpha", custom_idx) > custom_idx
    assert help_text.index("--beta", custom_idx) > custom_idx


def test_argument_group_and_option_group_share_title_cache():
    """argument_group and option_group with the same title reuse one section."""

    class App(Parser):
        path = Argument("path", argument_group="Shared", help="Path")
        flag = Argument("--flag", option_group="Shared", help="Flag")

        def cli_run(self, **_):
            return None

    app = App(parse=False, add_help=True)
    groups = getattr(app.parser, "_clak_argument_groups", {})
    assert list(groups) == ["Shared"]
    assert app.parser.format_help().count("Shared:") == 1


def test_argument_group_and_option_group_both_set_raises():
    """Setting both help-group kwargs on one Argument is an error."""

    class App(Parser):
        bad = Argument(
            "--bad",
            argument_group="A",
            option_group="B",
            help="Nope",
        )

        def cli_run(self, **_):
            return None

    with pytest.raises(
        ValueError, match="cannot set both argument_group and option_group"
    ):
        App(parse=False, add_help=True)


def test_option_group_kwarg_not_passed_to_argparse():
    """option_group= is Clak-only and must not reach add_argument."""

    class App(Parser):
        output_format = Argument(
            "--format", option_group="output options", help="Format"
        )

        def cli_run(self, **_):
            return None

    # Would raise TypeError if option_group leaked into argparse.add_argument
    app = App(parse=False, add_help=True)
    assert "output options:" in app.help_renderer.format_help(full=True)
    args = app.parse_args(["--format", "x"])
    assert args.output_format == "x"


def test_exclusive_group_rejects_both_flags():
    """Same exclusive_group key enforces argparse mutual exclusion."""

    class App(Parser):
        json = Argument("--json", action="store_true", exclusive_group="format")
        yaml = Argument("--yaml", action="store_true", exclusive_group="format")

        def cli_run(self, **_):
            return None

    app = App(parse=False, add_help=True)
    args = app.parse_args(["--json"])
    assert args.json is True
    assert args.yaml is False

    with pytest.raises(argparse.ArgumentError, match="not allowed with argument"):
        app.parse_args(["--json", "--yaml"])


def test_exclusive_group_kwarg_not_passed_to_argparse():
    """exclusive_group= is Clak-only and must not reach add_argument."""

    class App(Parser):
        quiet = Argument("--quiet", action="store_true", exclusive_group="v")
        verbose = Argument("--verbose", action="store_true", exclusive_group="v")

        def cli_run(self, **_):
            return None

    app = App(parse=False, add_help=True)
    args = app.parse_args(["--quiet"])
    assert args.quiet is True


def test_exclusive_group_nests_under_option_group():
    """exclusive_group under option_group still appears in the help section."""

    class App(Parser):
        quiet = Argument(
            "--quiet",
            action="store_true",
            option_group="output options",
            exclusive_group="verbosity",
        )
        verbose = Argument(
            "--verbose",
            action="store_true",
            option_group="output options",
            exclusive_group="verbosity",
        )

        def cli_run(self, **_):
            return None

    app = App(parse=False, add_help=True)
    groups = getattr(app.parser, "_clak_argument_groups", {})
    assert list(groups) == ["output options"]
    help_text = app.help_renderer.format_help(full=True)
    assert "output options:" in help_text
    output_idx = help_text.index("output options:")
    assert help_text.index("--quiet", output_idx) > output_idx
    assert help_text.index("--verbose", output_idx) > output_idx

    with pytest.raises(argparse.ArgumentError, match="not allowed with argument"):
        app.parse_args(["--quiet", "--verbose"])


def test_command_group_kwarg_not_passed_to_argparse():
    """command_group= is Clak-only and must not reach add_parser."""

    class Child(Parser):
        def cli_run(self, **_):
            return None

    class App(Parser):
        child = Command(Child, command_group="base", help="A child")

        def cli_run(self, **_):
            return None

    app = App(parse=False, add_help=True)
    assert "child" in app.parser.format_help()
    app.parse_args(["child"])
    child = app.children["child"]
    assert child.command_group == "base"


@patch("sys.argv", ["prog", "--help"])
def test_help_display(capsys):
    """Test help text display."""
    parser = ParserNode()
    with pytest.raises(SystemExit):
        parser.parse_args()
    captured = capsys.readouterr()
    assert "usage:" in captured.out


# Subcommand Tests
def test_basic_subcommand():
    """Test basic subcommand structure."""

    def run_cmd(ctx, **kwargs):
        print("subcmd_executed")
        return "subcmd_executed"

    sub_parser = ParserNode()
    sub_parser.cli_run = run_cmd

    main_parser = ParserNode()
    # Create fresh parser without default arguments
    main_parser.parser = argparse.ArgumentParser(add_help=False, exit_on_error=False)
    main_parser.meta__subcommands_dict = {
        "sub": Command(sub_parser.__class__, sub_parser)
    }
    main_parser.add_subcommands()
    # main_parser.__dict__["cli_run"] = run_cmd
    main_parser.cli_run = run_cmd

    try:
        result = main_parser.dispatch([])
        # result = main_parser.dispatch(['sub'])
        assert result == "subcmd_executed"
    except SystemExit as e:
        pytest.fail(f"SystemExit was raised with code {e.code}")


def test_child_command_attr_overrides_parent():
    """Subclass Command attr wins over the parent (same as Argument MRO)."""

    class LeafA(Parser):
        def cli_run(self, **_):
            return "A"

    class LeafB(Parser):
        def cli_run(self, **_):
            return "B"

    class Parent(Parser):
        sub = Command(LeafA, help="parent")

        def cli_run(self, **_):
            return None

    class Child(Parent):
        sub = Command(LeafB, help="child")

    app = Child(parse=False, add_help=False)
    assert app.children["sub"].__class__ is LeafB
    assert app.dispatch(["sub"]) == "B"


def test_help_long_subcommand_name_wraps():
    """Long subcommand names put help on the next line instead of smashing."""

    class Leaf(Parser):
        "Does a useful thing."

        def cli_run(self, **_):
            return None

    class App(Parser):
        "Root."

        very_long_subcommand_name_that_overflows_help = Command(
            Leaf, help="does a useful thing"
        )

    help_text = App(parse=False, add_help=True).parser.format_help()
    name = "very_long_subcommand_name_that_overflows_help"
    assert name in help_text
    assert "does a useful thing" in help_text
    for line in help_text.splitlines():
        if name in line:
            assert "does a useful thing" not in line


def test_user_error():
    """Test handling of user errors."""

    def run_cmd(**kwargs):
        raise ClakUserError("User error")

    parser = ParserNode()
    parser.cli_run = run_cmd

    with pytest.raises(SystemExit):
        parser.dispatch([])


class _DemoAppError(Exception):
    rc = 44


def test_known_exception_uses_rc(capsys):
    """Known app exceptions exit with err.rc (Paasify-style)."""

    def run_cmd(**_):
        raise _DemoAppError("application missing")

    parser = ParserNode()
    parser.meta__known_exceptions = [_DemoAppError]
    parser.cli_run = run_cmd

    with pytest.raises(SystemExit) as exc:
        parser.dispatch([])
    assert exc.value.code == 44
    assert "application missing" in capsys.readouterr().err


def test_exception_handlers_third_party(capsys):
    """Meta.exception_handlers map library errors to clean messages."""

    class _LibError(Exception):
        pass

    def handle_lib(_app, err):
        print(f"handled: {err}")
        sys.exit(42)

    def run_cmd(**_):
        raise _LibError("bad config")

    parser = ParserNode()
    parser.meta__exception_handlers = [(_LibError, handle_lib)]
    parser.cli_run = run_cmd

    with pytest.raises(SystemExit) as exc:
        parser.dispatch([])
    assert exc.value.code == 42
    assert "handled: bad config" in capsys.readouterr().out


def test_exception_handler_return_code_honored(capsys):
    """Handler int return becomes the process exit code."""

    class _AppError(Exception):
        rc = 1

    def handle_app(_app, err):
        print(f"caught: {err}", file=sys.stderr)
        return 42

    def run_cmd(**_):
        raise _AppError("boom")

    parser = ParserNode()
    parser.meta__known_exceptions = [(_AppError, handle_app)]
    parser.cli_run = run_cmd

    with pytest.raises(SystemExit) as exc:
        parser.dispatch([])
    assert exc.value.code == 42
    assert "caught: boom" in capsys.readouterr().err


def test_os_error_exit_uses_errno_or_one(monkeypatch):
    """OSError subclasses exit with errno, falling back to 1 when unset."""

    parser = ParserNode()
    monkeypatch.setattr("clak.core._exception.logger.critical", lambda *a, **k: None)

    with pytest.raises(SystemExit) as exc:
        parser.clean_terminate(FileNotFoundError(2, "missing"))
    assert exc.value.code == 2

    err = OSError("synthetic")
    err.errno = None
    with pytest.raises(SystemExit) as exc:
        parser.clean_terminate(err)
    assert exc.value.code == 1


def test_parse_args_string_uses_shlex():
    """Quoted tokens in a string argv are preserved."""

    class App(ParserNode):
        path = Argument("path")

        def cli_run(self, **_):
            return None

    app = App()
    ns = app.parse_args('"/tmp/my file.txt"')
    assert ns.path == "/tmp/my file.txt"


def test_uncaught_error_reports_bug(monkeypatch):
    """Unhandled exceptions get the developer bug message."""

    def run_cmd(**_):
        raise RuntimeError("boom")

    messages = []

    def _critical(msg, *args, **_kwargs):
        messages.append(msg % args if args else str(msg))

    monkeypatch.setattr("clak.core._dispatch.logger.critical", _critical)
    monkeypatch.setattr("clak.core._dispatch.logger.error", lambda *a, **k: None)

    parser = ParserNode()
    parser.cli_run = run_cmd

    with pytest.raises(SystemExit) as exc:
        parser.dispatch([])
    assert exc.value.code == 1
    text = "\n".join(messages)
    assert "may be a bug" in text
    assert "report to the developer" in text


def test_clean_terminate_broken_pipe(caplog, monkeypatch):
    """BrokenPipeError exits quietly with code 1 (no bug / OS-error log)."""

    def fake_exit_broken_pipe(rc=1):
        raise SystemExit(rc)

    monkeypatch.setattr("clak.core._exception._exit_broken_pipe", fake_exit_broken_pipe)

    parser = ParserNode()
    with caplog.at_level(logging.CRITICAL):
        with pytest.raises(SystemExit) as exc:
            parser.clean_terminate(BrokenPipeError(32, "Broken pipe"))
    assert exc.value.code == 1
    assert "may be a bug" not in caplog.text
    assert "Uncaught error" not in caplog.text
    assert "Program exited with OS error" not in caplog.text


def test_broken_pipe_during_view_render(caplog, monkeypatch):
    """Pipe break during view print goes through clean_terminate, not bug path."""
    from clak.views import ListView

    def fake_exit_broken_pipe(rc=1):
        raise SystemExit(rc)

    monkeypatch.setattr("clak.core._exception._exit_broken_pipe", fake_exit_broken_pipe)

    def run_cmd(**_):
        return ListView([{"name": "a"}, {"name": "b"}])

    def boom_print(*_args, **_kwargs):
        raise BrokenPipeError(32, "Broken pipe")

    monkeypatch.setattr("builtins.print", boom_print)

    parser = ParserNode()
    parser.cli_run = run_cmd

    with caplog.at_level(logging.CRITICAL):
        with pytest.raises(SystemExit) as exc:
            parser.dispatch([])
    assert exc.value.code == 1
    assert "may be a bug" not in caplog.text
    assert "report to the developer" not in caplog.text


def test_keyboard_interrupt_exits_130(capsys):
    """Ctrl+C exits cleanly with code 130 and no traceback."""

    def run_cmd(**_):
        raise KeyboardInterrupt

    parser = ParserNode()
    parser.cli_run = run_cmd

    with pytest.raises(SystemExit) as exc:
        parser.dispatch([])
    assert exc.value.code == 130
    err = capsys.readouterr().err
    assert "Interrupted" in err
    assert "Traceback" not in err


def test_keyboard_interrupt_user_handler_overrides():
    """A user exception handler takes precedence over the default Ctrl+C exit."""

    def run_cmd(**_):
        raise KeyboardInterrupt

    parser = ParserNode()
    parser.cli_run = run_cmd

    with pytest.raises(SystemExit) as exc:
        parser.clean_terminate(
            KeyboardInterrupt(), [(KeyboardInterrupt, lambda n, e: 77)]
        )
    assert exc.value.code == 77


def test_eof_error_exits_1(capsys):
    """EOFError exits with code 1 and a short message."""

    def run_cmd(**_):
        raise EOFError

    parser = ParserNode()
    parser.cli_run = run_cmd

    with pytest.raises(SystemExit) as exc:
        parser.dispatch([])
    assert exc.value.code == 1
    assert "end of input" in capsys.readouterr().err


# Utility Function Tests
def test_first_doc_line():
    """Test first_doc_line function."""
    doc = """First line
    Second line
    Third line"""
    assert first_doc_line(doc) == "First line"
    assert first_doc_line(None) == ""
    assert first_doc_line("") == ""


def test_prepare_docstring():
    """Test prepare_docstring function."""
    doc = """Test {name}
    With {value}"""
    vars = {"name": "test", "value": 123}
    result = prepare_docstring(doc, variables=vars)
    assert "Test test" in result
    assert "With 123" in result


def test_prepare_docstring_self_doc_is_cleaned():
    """``{self.__doc__}`` is dedented the same way on every Python version."""

    class Obj:
        """First

        Indented second line"""

    result = prepare_docstring("{self.__doc__}", variables={"self": Obj()})
    assert result == "First\n\nIndented second line"


def _nested_parse_error_app():
    """Root -> group -> leaf, plus a sibling command with a required NAME."""

    class Leaf(Parser):
        foo = Argument("--foo", help="Leaf option")

        def cli_run(self, **_):
            return None

    class Group(Parser):
        leaf = Command(Leaf, help="Leaf command")

        def cli_run(self, **_):
            return None

    class Command2(Parser):
        name = Argument("NAME", help="Name")

        def cli_run(self, **_):
            return None

    class App(Parser):
        group = Command(Group, help="Group command")
        command2 = Command(Command2, help="Needs NAME")

        def cli_run(self, **_):
            return None

    return App(parse=False, proc_name="app")


def _dispatch_output(app, cli_args, capsys):
    with pytest.raises(SystemExit) as exc:
        app.dispatch(cli_args)
    captured = capsys.readouterr()
    return exc.value.code, captured.out + captured.err


def test_nested_unknown_flag_prints_leaf_usage(capsys):
    """Leftover tokens on a nested command print that leaf usage, not root."""
    app = _nested_parse_error_app()
    rc, output = _dispatch_output(app, ["group", "leaf", "--nope"], capsys)
    assert rc == 2
    assert "usage:" in output
    assert "group leaf" in output
    assert "{group" not in output
    assert "unrecognized arguments: --nope" in output


def test_nested_missing_positional_prints_leaf_usage(capsys):
    """Missing required arg on a nested command prints that command usage."""
    app = _nested_parse_error_app()
    rc, output = _dispatch_output(app, ["command2"], capsys)
    assert rc == 2
    assert "usage:" in output
    assert "command2" in output
    assert "{group" not in output
    assert "the following arguments are required: NAME" in output


def test_invalid_top_level_command_prints_root_usage(capsys):
    """Unknown top-level command still prints root usage with the command set."""
    app = _nested_parse_error_app()
    rc, output = _dispatch_output(app, ["nope"], capsys)
    assert rc == 2
    assert "usage:" in output
    assert "{group" in output
    assert "unknown command 'nope'" in output
    assert "__cli_cmd__" not in output


def test_one_level_unknown_flag_prints_root_usage(capsys):
    """A one-level CLI unknown flag still prints that parser's usage."""

    class App(Parser):
        foo = Argument("--foo", help="An option")

        def cli_run(self, **_):
            return None

    app = App(parse=False, proc_name="app")
    rc, output = _dispatch_output(app, ["--nope"], capsys)
    assert rc == 2
    assert "usage:" in output
    assert "usage: app" in output
    assert "unrecognized arguments: --nope" in output


def test_shared_argument_descriptor_is_not_mutated():
    """A class-level Argument reused by two parsers keeps its kwargs intact."""
    shared = Arg("name", help="Name")
    original = dict(shared.kwargs)

    class AppA(Parser):
        name = shared

    class AppB(Parser):
        name = shared

    AppA(parse=False)
    AppB(parse=False)
    assert shared.kwargs == original


def test_parser_positional_args_are_not_forwarded_to_dispatch(monkeypatch):
    """Parser(False) means add_help=False, not argv=False."""
    seen = {}

    class App(Parser):
        def cli_run(self, **_):
            seen["ran"] = True

    monkeypatch.setattr(sys, "argv", ["app"])
    app = App(False)
    assert app.add_help is False
    assert seen == {"ran": True}


def test_command_help_flags_false_builds_child_without_help():
    """``Command(X, help_flags=False)`` is Clak-only: never reaches argparse."""

    class Sub(Parser):
        "sub cmd"

        def cli_run(self, **_):
            return "ran"

    class App(Parser):
        sub = Command(Sub, help_flags=False)

    app = App(parse=False)
    child = app.children["sub"]
    assert child.add_help is False
    assert "-h" not in child.parser._option_string_actions
    assert app.dispatch(["sub"]) == "ran"


def test_cli_self_is_not_a_command_line_flag(capsys):
    """The leaf node is a parser default, not a settable ``--__cli_self__``."""

    class Sub(Parser):
        def cli_run(self, ctx, **_):
            return ctx.cli_self

    class App(Parser):
        sub = Command(Sub)

    app = App(parse=False)
    for parser in (app.parser, app.children["sub"].parser):
        assert "--__cli_self__" not in parser._option_string_actions
    assert app.dispatch(["sub"]) is app.children["sub"]

    with pytest.raises(SystemExit) as exc:
        app.dispatch(["sub", "--__cli_self__", "x"])
    assert exc.value.code == 2
    assert "unrecognized arguments: --__cli_self__ x" in capsys.readouterr().err
