"""The generated mixin reference must cover every public ``clak.comp`` class."""

import importlib.util
import os
from pathlib import Path
from unittest import mock

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "docs/scripts/gen_mixin_docs.py"


@pytest.fixture(autouse=True)
def _isolate_env():
    """The generator sets NO_COLOR/CLAK_COLORS/COLUMNS at import: don't leak them."""
    with mock.patch.dict(os.environ):
        yield


def _load():
    spec = importlib.util.spec_from_file_location("gen_mixin_docs", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_mixin_has_a_summary():
    gen = _load()
    missing = [n for n, c in gen.load_classes().items() if not gen.summary(c)[0]]
    assert not missing, f"Mixins without a docstring summary: {missing}"


def test_generation(tmp_path):
    gen = _load()
    pages = gen.build(tmp_path)
    assert "views" in pages
    index = (tmp_path / "index.md").read_text()
    assert "LoggingOptMixin" in index and "ListViewMixin" in index
    assert "help unavailable" not in "".join(
        p.read_text() for p in tmp_path.glob("*.md")
    )


def test_every_mixin_is_categorized_and_views_have_samples():
    gen = _load()
    classes = gen.load_classes()
    cats = {n: gen.category_of(c) for n, c in classes.items()}
    assert set(cats.values()) <= set(gen.CATEGORIES)
    views = [n for n, c in cats.items() if c == "views"]
    assert "ListViewMixin" in views
    for name in views:
        samples = gen.samples_for(name, classes[name])
        assert samples, f"view mixin {name} has no fake-data sample"
        for argv in samples["runs"]:
            out = gen.render_sample(classes[name], samples["data"], argv)
            assert out.strip() and "unavailable" not in out, (name, argv, out)
