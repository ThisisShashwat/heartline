"""What holds for every feature group at once: the order they are registered in, the names, the
definitions and the columns the features read."""

import pytest

from heartline.durations.registry import ENGINES
from heartline.features.groups import (
    all_columns,
    all_features,
    entity,
    prompt,
    source,
    timeofday,
    timing,
)
from heartline.features.registry import InputColumn, check_unique, credit_column
from heartline.model.heartbeat import Heartbeat

GROUPS = [timing, prompt, entity, timeofday, source]
SESSION_COLUMNS = {"session", "gap_s", "starts", "seq", "subject", "local_time"}


def test_each_group_is_one_block_in_the_order_the_table_lists_them():
    names = [f.name for f in all_features()]
    expected = [f.name for group in GROUPS for f in group.FEATURES]
    assert names == expected


def test_no_two_features_or_columns_share_a_name():
    names = [f.name for f in all_features()]
    assert len(names) == len(set(names))
    columns = [c.name for c in all_columns()]
    assert len(columns) == len(set(columns))


def test_every_registered_feature_has_a_one_sentence_definition():
    features = all_features()
    assert features
    for feature in features:
        assert ". " not in feature.definition, feature.name
        assert feature.definition[0].isupper(), feature.name


def test_an_input_column_does_not_shadow_a_stored_or_a_session_column():
    stored = set(Heartbeat.model_fields) | SESSION_COLUMNS
    stored |= {credit_column(name) for name in ENGINES}
    taken = [c.name for c in all_columns() if c.name in stored]
    assert taken == []


def test_a_feature_is_not_named_like_a_column_it_could_read():
    columns = set(Heartbeat.model_fields) | SESSION_COLUMNS | {c.name for c in all_columns()}
    columns |= {credit_column(name) for name in ENGINES}
    assert [f.name for f in all_features() if f.name in columns] == []


def test_duplicate_input_columns_are_refused():
    twice = [InputColumn("a", "1"), InputColumn("a", "2")]
    with pytest.raises(ValueError, match="repeated: a"):
        check_unique(twice)


@pytest.mark.parametrize("name", ["", "Prev", "a b", "a;b"])
def test_an_input_column_name_must_be_a_plain_identifier(name):
    with pytest.raises(ValueError, match="column name"):
        InputColumn(name, "1")
