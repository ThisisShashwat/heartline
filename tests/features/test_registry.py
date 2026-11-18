"""The `Feature` record refuses what would break a column name, a type or the one-sentence rule."""

import pytest

from heartline.features.registry import Feature, check_unique


def feature(**overrides):
    fields = {
        "name": "heartbeats",
        "version": 1,
        "dtype": "BIGINT",
        "definition": "The number of heartbeats in the session.",
        "sql": "count(*)",
    }
    return Feature(**{**fields, **overrides})


def test_a_well_formed_feature_is_accepted():
    assert feature().name == "heartbeats"


@pytest.mark.parametrize("name", ["", "Heartbeats", "1st", "a b", "a-b", 'a"b', "a;b"])
def test_a_name_that_is_not_a_plain_identifier_is_refused(name):
    with pytest.raises(ValueError, match="lower case letters, digits and _"):
        feature(name=name)


@pytest.mark.parametrize("dtype", ["", "INTEGER", "double", "VARCHAR"])
def test_a_type_outside_the_two_the_export_writes_is_refused(dtype):
    with pytest.raises(ValueError, match="dtype"):
        feature(dtype=dtype)


@pytest.mark.parametrize("version", [0, -1])
def test_the_version_starts_at_one(version):
    with pytest.raises(ValueError, match="version starts at 1"):
        feature(version=version)


@pytest.mark.parametrize("definition", ["", "No full stop", "Two lines.\nOf text."])
def test_a_definition_is_one_sentence_ending_in_a_full_stop(definition):
    with pytest.raises(ValueError, match="one sentence"):
        feature(definition=definition)


def test_two_features_with_one_name_are_refused():
    with pytest.raises(ValueError, match="repeated: heartbeats"):
        check_unique([feature(), feature(version=2)])


def test_distinct_names_pass_through_unchanged():
    both = [feature(), feature(name="wall_s", dtype="DOUBLE")]
    assert check_unique(both) is both
