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
