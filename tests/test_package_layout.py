"""Package layout: public surface, removed legacy paths, ui portability."""

import importlib
from importlib.metadata import version

import pytest

import clak

pytestmark = pytest.mark.tags("unit-tests")


def test_version_matches_package_metadata():
    dist_version = version("mrjk.clak")
    assert clak.__version__ == dist_version
    assert dist_version
    assert dist_version != "0.0.0"


@pytest.mark.parametrize(
    "module",
    [
        "clak.argparse_",
        "clak.descriptors",
        "clak.facts",
        "clak.log_levels",
        "clak.nodes",
        "clak.parser",
        "clak.plugins",
        "clak.settings",
        "clak.table_formatter",
        "clak.views.rich_style",
        "clak.core.argparse_",
    ],
)
def test_legacy_shim_modules_are_removed(module):
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(module)


def test_legacy_aliases_are_removed():
    for name in ("ArgumentParser", "SubCommand", "Cmd"):
        assert not hasattr(clak, name)
    assert clak.Command is clak.SubParser


def test_ui_package_is_portable():
    """clak.ui must stay copy-pasteable: no import of the rest of clak."""
    import ast
    from pathlib import Path

    ui_dir = Path(clak.__file__).parent / "ui"
    for path in ui_dir.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("clak"), path
                assert node.level >= 1 or node.module in {
                    "__future__",
                    "typing",
                    "dataclasses",
                    "itertools",
                    "os",
                    "sys",
                    "threading",
                    "time",
                    "re",
                    "collections.abc",
                }, (path, node.module)
            elif isinstance(node, ast.Import):
                assert not any(a.name.startswith("clak") for a in node.names), path


def test_core_does_not_import_views_or_comp_at_module_level():
    """clak.core stays the bottom layer: views/comp only via lazy imports."""
    import ast
    from pathlib import Path

    core_dir = Path(clak.__file__).parent / "core"
    for path in core_dir.rglob("*.py"):
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(("clak.views", "clak.comp")), (
                    path,
                    node.module,
                )


def test_optional_components_are_imported_lazily():
    """``import clak`` must not pull the heavy optional components."""
    import subprocess
    import sys

    code = (
        "import sys, clak\n"
        "heavy = [m for m in ('clak.comp.logging', 'logging.config')"
        " if m in sys.modules]\n"
        "assert not heavy, heavy\n"
        "assert clak.LoggingOptMixin.__module__ == 'clak.comp.logging'\n"
        "assert 'clak.comp.logging' in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_lazy_exports_resolve_and_unknown_names_raise():
    import clak.comp

    for name in clak.__all__:
        assert getattr(clak, name) is not None
    assert clak.comp.ui_session is not None
    assert not hasattr(clak, "NoSuchThing")
    assert not hasattr(clak.comp, "NoSuchThing")


def test_distribution_exposes_colors_and_aggregate_extras():
    from importlib.metadata import metadata

    extras = set(metadata("mrjk.clak").get_all("Provides-Extra") or [])
    assert {"colors", "config", "markdown", "rst", "extra", "full"} <= extras
