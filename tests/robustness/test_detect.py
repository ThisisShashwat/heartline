"""The two files the detector reads: a Parquet table of sessions and a model file
(docs/robustness.md).

Each reader answers what it was made to read, or raises the `ValueError` it documents that names
the file, whatever the bytes are. A model file is only ever read as JSON text: no byte of it is
run (`tests/scoring/test_model.py` has a pickle that would write a file if it were).
"""

import json

import duckdb
import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.detect.dataset import Dataset, load_parquet
from heartline.scoring.model import STATUS, Model, load
from robustness.sources import JSON_VALUES

VALID_MODEL = {
    "schema": "heartline.model/1",
    "kind": "logistic",
    "status": STATUS,
    "positive": "autonomous",
    "negative": "human",
    "features": [{"name": "a", "version": 1}],
    "fingerprint": "abc",
    "medians": [1.0],
    "indicators": [],
    "means": [1.0],
    "scales": [1.0],
    "coefficients": [0.5],
    "intercept": 0.0,
    "nodes": [],
    "trained": {"sessions": 4, "groups": 2, "group_by": "subject", "labels": {"x": 2, "y": 2}},
}


def refused(call, *arguments) -> ValueError | None:
    """The `ValueError` a reader raised for the file, or None when it read it."""
    try:
        call(*arguments)
    except ValueError as error:
        return error
    return None


@pytest.fixture(scope="module")
def file(tmp_path_factory):
    """`file(data, name)` writes the bytes to a file of the module's folder, which every example
    of a property rewrites (Hypothesis cannot take a function-scoped fixture)."""
    folder = tmp_path_factory.mktemp("detect")

    def write(data: bytes, name: str):
        path = folder / name
        path.write_bytes(data)
        return path

    return write


def test_the_valid_model_of_this_file_is_valid(file):
    assert isinstance(load(file(json.dumps(VALID_MODEL).encode(), "ok.json")), Model)


@given(st.binary())
def test_any_bytes_are_a_model_or_a_value_error(file, data):
    refused(load, file(data, "bytes.json"))


@given(JSON_VALUES)
def test_any_json_document_is_a_model_or_a_value_error(file, value):
    refused(load, file(json.dumps(value).encode(), "json.json"))


@given(st.sampled_from(sorted(VALID_MODEL)), JSON_VALUES)
def test_a_model_with_any_value_in_any_field_is_a_model_or_a_value_error(file, key, value):
    refused(load, file(json.dumps({**VALID_MODEL, key: value}).encode(), "field.json"))


@given(st.binary())
def test_any_bytes_are_a_table_or_a_value_error(file, data):
    refused(load_parquet, file(data, "bytes.parquet"))


def write_table(path, features: str, version: str, first: str = "1.5"):
    """A Parquet file of two sessions, a feature `a` (`first` is the SQL of its cell) and a label,
    with the metadata of a heartline export: `features` and `version` are its text."""
    features, version = (text.replace("'", "''") for text in (features, version))
    duckdb.sql(
        f"COPY (SELECT * FROM (VALUES ({first}, 'x'), ({first}, 'y')) AS t(a, label)) "
        f"TO '{path.as_posix()}' "
        f"(FORMAT parquet, KV_METADATA {{features: '{features}', feature_version: '{version}'}})"
    )
    return path


@given(
    JSON_VALUES,
    st.text(alphabet=st.characters(codec="ascii", exclude_characters="\x00"), max_size=20),
)
def test_metadata_of_any_shape_is_a_table_or_a_value_error(file, listed, version):
    path = write_table(file(b"", "meta.parquet"), json.dumps(listed), version)
    refused(load_parquet, path)


def test_metadata_nested_too_deep_for_the_json_decoder_is_a_value_error(file):
    path = write_table(file(b"", "deep.parquet"), "[" * 100_000, "fp")
    error = refused(load_parquet, path)
    assert error is not None
    assert "not JSON" in str(error)


@given(
    st.lists(
        st.fixed_dictionaries(
            {
                "name": st.sampled_from(["a", "label", "zzz"]),
                "version": st.integers(-2, 5) | st.booleans(),
            }
        ),
        max_size=4,
    )
)
def test_a_list_of_features_that_is_not_the_tables_is_a_table_or_a_value_error(file, listed):
    path = write_table(file(b"", "listed.parquet"), json.dumps(listed), "fp")
    error = refused(load_parquet, path)
    if error is None:
        assert isinstance(load_parquet(path), Dataset)


@given(st.sampled_from(["'x'", "'1.5'", "NULL", "[1, 2]", "{'k': 1}", "TRUE", "1e400::DOUBLE"]))
def test_a_feature_column_of_any_cells_is_numbers_or_a_value_error(file, cell):
    features = json.dumps([{"name": "a", "version": 1}])
    refused(load_parquet, write_table(file(b"", "cells.parquet"), features, "fp", first=cell))
