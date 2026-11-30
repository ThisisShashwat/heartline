"""The leakage guards of architecture.md section 10.

A detector must learn how a session behaves, not which run it came from, who made it or when. So
`run_id`, `ai_session`, `subject` and absolute times are never features: not by name, not read by
a feature's SQL, and not through the values. The last is checked by shifting every heartbeat by
four whole weeks (the same hour and weekday in UTC) and requiring every feature to stay as it was,
which a feature that exposes an absolute time cannot do. The guard is itself tested on a feature
that does expose one.
"""

import re

import duckdb
import pytest

from factories import heartbeat
from features.evaluation import NINE, assert_same, evaluate
from heartline.features.assemble import META_COLUMNS
from heartline.features.groups import all_columns, all_features
from heartline.features.labels import LABEL_COLUMNS
from heartline.features.registry import Feature
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

# Columns that identify a run, a person, a machine or a stored row, and so must not be read.
IDENTIFYING = (
    "run_id",
    "ai_session",
    "subject",
    "source_row_id",
    "import_id",
    "dedupe_key",
    "machine",
    "dependencies",
)
NOT_FEATURES = {*IDENTIFYING, *META_COLUMNS, *LABEL_COLUMNS, "time"}
FOUR_WEEKS_S = 28 * 86_400

LEAKY = Feature("first_time", 1, "DOUBLE", "The time of the first heartbeat.", "min(time)")


def test_no_feature_is_named_like_an_identifier_a_label_or_a_time():
    assert [f.name for f in all_features() if f.name in NOT_FEATURES] == []


def test_the_identity_and_label_columns_are_not_features():
    names = {f.name for f in all_features()}
    assert names.isdisjoint(META_COLUMNS)
    assert names.isdisjoint(LABEL_COLUMNS)
    assert {"run_id", "subject", "ai_session"} <= {*META_COLUMNS, *LABEL_COLUMNS, *IDENTIFYING}


# The one way an identifying column may appear: counted or tested for presence, so that its values
# (which name a run) never reach a number. `ai_session` is the Claude session id.
COUNTED = {"ai_session": ("count(DISTINCT ai_session)", "ai_session IS NOT NULL")}


def reads_of(column: str, sql: str) -> bool:
    """Whether `sql` names `column` other than in the uses `COUNTED` allows for it."""
    for use in COUNTED.get(column, ()):
        sql = sql.replace(use, "")
    return re.search(rf"\b{column}\b", sql) is not None


@pytest.mark.parametrize("column", IDENTIFYING)
def test_no_feature_and_no_input_column_reads_an_identifying_column(column):
    sources = [(f.name, f.sql) for f in all_features()]
    sources += [(c.name, c.sql) for c in all_columns()]
    assert [name for name, sql in sources if reads_of(column, sql)] == []


def test_the_guard_for_a_counted_column_catches_a_bare_read():
    assert not reads_of("ai_session", "count(DISTINCT ai_session) / 2")
    assert reads_of("ai_session", "min(ai_session)")
    assert reads_of("ai_session", "count(DISTINCT ai_session) + length(max(ai_session))")


# `created_at` is a time, so a feature may read it only as a difference from `time` (the lag the
# source features measure) or to ask whether it is there. Take those uses out and none may remain.
CREATED_AT_USES = ("created_at - time", "count(created_at)", "created_at IS NOT NULL")


def test_created_at_is_read_only_as_a_lag_or_to_ask_whether_it_is_there():
    reads = re.compile(r"\bcreated_at\b")
    left = []
    for name, sql in [(f.name, f.sql) for f in all_features()] + [
        (c.name, c.sql) for c in all_columns()
    ]:
        for use in CREATED_AT_USES:
            sql = sql.replace(use, "")
        if reads.search(sql):
            left.append(name)
    assert left == []


def rows_shifted_by(shift_s: float, features: list[Feature]) -> list[dict]:
    """The features of two sessions of varied heartbeats, every time moved by `shift_s`, those
    that were received at some moment (`created_at`) included."""
    con = duckdb.connect()
    try:
        migrate(con)
        beats = [
            heartbeat(
                time=NINE + 0 + shift_s,
                created_at=NINE + 70 + shift_s,
                entity="/a.py",
                type="app",
                ai_prompt_length=30,
            ),
            heartbeat(
                time=NINE + 20 + shift_s,
                created_at=NINE + 85 + shift_s,
                entity="/b.go",
                project="q",
                ai_line_changes=4,
            ),
            heartbeat(time=NINE + 70 + shift_s, entity="/a.py", is_write=True, ai_input_tokens=9),
            heartbeat(
                time=NINE + 4000 + shift_s,
                created_at=NINE + 4003 + shift_s,
                entity="/c.rs",
                human_line_changes=2,
                lineno=4,
            ),
            heartbeat(time=NINE + 4010 + shift_s, entity="/c.rs", is_write=False),
        ]
        insert_batch(con, create_import(con, "me", "hackatime-export"), "me", beats)
        return evaluate(con, features)
    finally:
        con.close()


def moved_by_a_shift(features: list[Feature]) -> list[str]:
    """The features whose values change when every heartbeat moves by four whole weeks."""
    before = rows_shifted_by(0, features)
    after = rows_shifted_by(FOUR_WEEKS_S, features)
    assert len(before) == len(after) == 2
    moved = set()
    for first, second in zip(before, after, strict=True):
        for name, value in first.items():
            try:
                assert_same(second, {name: value})
            except AssertionError:
                moved.add(name)
    return sorted(moved)


def test_no_feature_changes_when_every_time_moves_by_whole_weeks():
    assert moved_by_a_shift(all_features()) == []


def test_the_guard_catches_a_feature_that_exposes_an_absolute_time():
    assert moved_by_a_shift([*all_features(), LEAKY]) == ["first_time"]


def test_the_guard_catches_a_feature_that_exposes_the_moment_of_receipt():
    received = Feature(
        "first_received", 1, "DOUBLE", "The first moment of receipt.", "min(created_at)"
    )
    assert moved_by_a_shift([*all_features(), received]) == ["first_received"]
