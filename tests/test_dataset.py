"""Tests for the Dataset view data contract."""

import pytest

from clak.views.dataset import MISSING, Dataset, ViewDataError

pytestmark = pytest.mark.tags("unit-tests")


def test_list_of_mappings():
    ds = Dataset.from_payload([{"a": 1, "b": 2}, {"a": 3, "c": 4}])
    assert ds.columns == ("a", "b", "c")
    assert ds.rows[1] == (3, MISSING, 4)
    assert ds.to_records() == [{"a": 1, "b": 2}, {"a": 3, "c": 4}]
    assert ds.index is None


def test_list_of_sequences_pads_short_rows():
    ds = Dataset.from_payload([[1, 2], [3]])
    assert ds.columns == (0, 1)
    assert ds.rows == ((1, 2), (3, MISSING))


def test_mapping_of_mappings_keeps_keys_as_index():
    ds = Dataset.from_payload({"x": {"a": 1}, "y": {"a": 2}})
    assert ds.index == ("x", "y")
    assert ds.columns == ("a",)


def test_mapping_of_scalars_uses_value_column():
    ds = Dataset.from_payload({"x": 1, "y": 2})
    assert ds.columns == ("Value",)
    assert ds.index == ("x", "y")


def test_empty_list():
    ds = Dataset.from_payload([])
    assert ds.columns == () and ds.rows == ()


def test_cliff_style_tuple():
    ds = Dataset.from_payload((["n", "r"], [("ada", "admin"), {"n": "bob"}]))
    assert ds.rows == (("ada", "admin"), ("bob", MISSING))


def test_one_from_mapping_sequence_and_tuple():
    assert Dataset.from_payload({"a": 1}, "one").rows == ((1,),)
    assert Dataset.from_payload(["x", "y"], "one").columns == (0, 1)
    ds = Dataset.from_payload((["a", "b"], [1, 2]), "one")
    assert ds.kind == "one" and ds.rows == ((1, 2),)


def test_dataset_passthrough_and_kind_mismatch():
    ds = Dataset.from_payload([{"a": 1}])
    assert Dataset.from_payload(ds) is ds
    with pytest.raises(ViewDataError, match="expects 'one'"):
        Dataset.from_payload(ds, "one")


@pytest.mark.parametrize(
    "payload, kind",
    [
        ("text", "list"),
        (42, "list"),
        ([{"a": 1}, [1]], "list"),
        ([1, 2], "list"),
        ("text", "one"),
        (None, "one"),
    ],
)
def test_bad_payloads_raise(payload, kind):
    with pytest.raises(ViewDataError):
        Dataset.from_payload(payload, kind)


def test_invariants():
    with pytest.raises(ViewDataError, match="duplicate"):
        Dataset(["a", "a"], [[1, 2]])
    with pytest.raises(ViewDataError, match="expected 2"):
        Dataset(["a", "b"], [[1]])
    with pytest.raises(ViewDataError, match="exactly 1 row"):
        Dataset(["a"], [[1], [2]], kind="one")
    with pytest.raises(ViewDataError, match="index has"):
        Dataset(["a"], [[1]], index=["x", "y"])
    with pytest.raises(ViewDataError, match="str or int"):
        Dataset([1.5], [[1]])


def test_view_data_error_is_value_error():
    with pytest.raises(ValueError):
        Dataset.from_payload("nope")


# Transforms
# ==============================

ROWS = [
    {"name": "bob", "role": "dev", "age": 30},
    {"name": "ada", "role": "admin", "age": 40},
]


def test_to_payload_roundtrip_shapes():
    for payload in (
        ROWS,
        {"x": {"a": 1}, "y": {"a": 2}},
        [[1, 2], [3, 4]],
        {"x": 1, "y": 2},
    ):
        assert Dataset.from_payload(payload).to_payload() == payload
    assert Dataset.from_payload({"a": 1}, "one").to_payload() == {"a": 1}
    assert Dataset.from_payload(["x", "y"], "one").to_payload() == ["x", "y"]


def test_select_names_and_indexes():
    ds = Dataset.from_payload(ROWS)
    assert ds.select(["age", "name"]).to_payload() == [
        {"age": 30, "name": "bob"},
        {"age": 40, "name": "ada"},
    ]
    assert ds.select([-1]).columns == ("age",)
    assert ds.select(None) is ds
    with pytest.raises(KeyError):
        ds.select(["nope"])
    assert ds.select(["nope"], strict_names=False).to_payload() == [{}, {}]


def test_sort_default_explicit_and_keeps_index():
    ds = Dataset.from_payload({"k1": ROWS[0], "k2": ROWS[1]})
    assert list(ds.sort().to_payload()) == ["k2", "k1"]  # default: 1st column
    assert list(ds.sort(["age"], "desc").to_payload()) == ["k2", "k1"]
    assert list(ds.sort([]).to_payload()) == ["k1", "k2"]  # [] keeps order


def test_sort_fields_for_one():
    ds = Dataset.from_payload({"b": 2, "a": 1}, "one")
    assert list(ds.sort_fields().to_payload()) == ["a", "b"]
    assert list(ds.sort_fields([2], "desc").to_payload()) == ["b", "a"]


def test_column_scan_union_vs_first():
    payload = [{"a": 1}, {"a": 2, "b": 3}]
    assert Dataset.from_payload(payload).columns == ("a", "b")
    first = Dataset.from_payload(payload, column_scan="first")
    assert first.columns == ("a",)
    assert first.to_payload() == [{"a": 1}, {"a": 2}]
    seq = Dataset.from_payload([[1], [2, 3]], column_scan="first")
    assert seq.to_payload() == [[1], [2]]
    with pytest.raises(ViewDataError, match="column_scan"):
        Dataset.from_payload(payload, column_scan="nope")


def test_list_view_column_scan_knob(capsys):
    from clak.views import ListView

    class Legacy(ListView):
        column_scan = "first"

    payload = [{"a": 1}, {"a": 2, "b": 3}]
    assert "b" in ListView(payload).render(format="json", stdout=False)
    assert "b" not in Legacy(payload).render(format="json", stdout=False)
