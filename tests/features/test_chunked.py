"""The feature table computed a slice of sessions at a time is the table (T076).

One query over 10 million heartbeats ran out of memory, so `chunked_feature_table` computes the
sessions in slices into a temporary table. A feature is an aggregate over one session and every
window stays inside one, so the rows must be the ones `feature_table` gives, whatever the slices.

Eight sessions of different sizes, 5,000 s apart (more than the 900 s threshold), the heartbeats
7 s apart, with entities, projects, categories and writes that change from one to the next so that
the windows of the input columns have something to look at.
"""

from itertools import pairwise

import pytest
from hypothesis import given
from hypothesis import strategies as st

from factories import heartbeat
from features.evaluation import NINE
from heartline.durations.base import EngineParams
from heartline.durations.report import subject_relation
from heartline.features import assemble
from heartline.features.assemble import chunked_feature_table, feature_table, session_features
from heartline.features.groups import all_features

SIZES = [1, 4, 12, 2, 30, 3, 1, 9]
PARAMS = EngineParams()


@pytest.fixture
def stored(con, store):
    rows = []
    for number, size in enumerate(SIZES):
        for n in range(size):
            rows.append(
                heartbeat(
                    time=NINE + number * 5000 + 7 * n,
                    entity=f"/f{(n * 3 + number) % 4}.py",
                    project=f"p{n % 2}",
                    category="ai coding" if n % 3 == 0 else "coding",
                    is_write=n % 2 == 0,
                    ai_prompt_length=40 if n % 5 == 0 else None,
                )
            )
    store(rows)
    return con


def lazy(con, **kwargs):
    with subject_relation(con, "me") as relation:
        found = feature_table(con, relation, "me", PARAMS, all_features(), **kwargs)
        return found.columns, [list(row) for row in found.fetchall()]


def chunked(con):
    with (
        subject_relation(con, "me") as relation,
        chunked_feature_table(con, relation, "me", PARAMS, all_features()) as found,
    ):
        return found.columns, [list(row) for row in found.fetchall()]


def same(actual, expected):
    """Numbers to a billionth, which is how far the order a sum is added in can move a float;
    everything else exactly."""
    if isinstance(expected, float) and actual is not None:
        return actual == pytest.approx(expected, rel=1e-9, abs=1e-9)
    return actual == expected


def assert_tables_agree(actual, expected):
    (actual_columns, actual_rows), (expected_columns, expected_rows) = actual, expected
    assert actual_columns == expected_columns
    assert len(actual_rows) == len(expected_rows)
    for got, want in zip(actual_rows, expected_rows, strict=True):
        wrong = {
            column: (a, b)
            for column, a, b in zip(actual_columns, got, want, strict=True)
            if not same(a, b)
        }
        assert not wrong, f"session {want[1]}: (actual, expected) differ for {wrong}"


def temp_tables(con):
    return con.execute("SELECT table_name FROM duckdb_tables() WHERE temporary").fetchall()


@pytest.mark.parametrize("slice_size", [1, 3, 7, 13, 1_000_000])
def test_the_slices_give_the_rows_of_the_table(stored, monkeypatch, slice_size):
    # 1 makes a slice of each session, 7 and 13 put the 12 and the 30 heartbeat sessions in a
    # slice with others or alone, and one million keeps everything in a single one.
    monkeypatch.setattr(assemble, "SLICE_HEARTBEATS", slice_size)
    whole = lazy(stored)
    assert len(whole[1]) == len(SIZES)  # the comparison has every session to look at
    assert_tables_agree(chunked(stored), whole)


def test_no_heartbeats_give_an_empty_table_with_the_columns(con, monkeypatch):
    monkeypatch.setattr(assemble, "SLICE_HEARTBEATS", 3)
    columns, rows = lazy(con)
    assert rows == []
    assert chunked(con) == (columns, [])


def test_the_temporary_tables_are_dropped_when_the_block_ends_or_fails(stored):
    with subject_relation(stored, "me") as relation:
        with chunked_feature_table(stored, relation, "me", PARAMS, all_features()):
            assert len(temp_tables(stored)) == 2
        assert temp_tables(stored) == []
        with (
            pytest.raises(ZeroDivisionError),
            chunked_feature_table(stored, relation, "me", PARAMS, all_features()),
        ):
            1 / 0  # noqa: B018
    assert temp_tables(stored) == []


@given(sizes=st.lists(st.integers(1, 40), min_size=1, max_size=30), size=st.integers(1, 60))
def test_the_slices_are_consecutive_cover_all_and_hold_about_the_size(shared, sizes, size):
    shared.execute("CREATE OR REPLACE TEMP TABLE numbered (session BIGINT)")
    numbers = [n for n, count in enumerate(sizes) for _ in range(count)]
    shared.execute("INSERT INTO numbered SELECT unnest(?)", [numbers])
    ranges = assemble._slices(shared, "numbered", size)
    assert ranges[0][0] == 0
    assert ranges[-1][1] == len(sizes) - 1
    for (_, before), (after, _) in pairwise(ranges):
        assert after == before + 1  # no session is left out and none is in two slices
    for first, last in ranges:
        # a slice takes sessions until it holds `size`, so without its last one it is under it
        assert first == last or sum(sizes[first:last]) < size


def test_a_range_of_sessions_is_the_lazy_table_for_those_sessions(stored):
    whole = lazy(stored)
    columns, rows = lazy(stored, sessions=(2, 4))
    assert columns == whole[0]
    assert_tables_agree((columns, rows), (columns, whole[1][2:5]))


def test_one_session_is_the_row_of_the_whole_table(stored):
    # The dashboard asks for one session of a subject that can have millions of heartbeats; the
    # sessions are cut before the windows so it does not compute the rest.
    with subject_relation(stored, "me") as relation:
        one = session_features(stored, relation, PARAMS, all_features(), sessions=(4, 4))
        every = session_features(stored, relation, PARAMS, all_features())
        columns = one.columns
        got = [list(row) for row in one.fetchall()]
        want = [list(row) for row in every.fetchall() if row[0] == 4]
    assert len(got) == 1
    assert_tables_agree((columns, got), (columns, want))


def test_the_table_made_once_holds_numbers_and_no_stored_column(stored, monkeypatch):
    # With all 36 stored columns it made a 10 million heartbeat subject peak at 6 GB, with the 11
    # the features name it still needed 3 to 4 GB (T076), and with numbers only the same subject
    # runs inside 1 GB (T076a). The SQL given to `temp_table` first is the timeline: the
    # sessionizer's columns and the credits, and no stored column but `seq` and `time`.
    queries = []
    real = assemble.temp_table

    def spy(con, name, query):
        queries.append(query)
        return real(con, name, query)

    monkeypatch.setattr(assemble, "temp_table", spy)
    chunked(stored)
    rows_query = queries[0]
    assert "credit_hackatime" in rows_query
    assert "credit_wakapi" in rows_query
    for column in ("entity", "project", "ai_input_tokens", "user_agent", "dedupe_key"):
        assert f'"{column}"' not in rows_query
    assert "h.*" not in rows_query


def test_a_slice_joins_only_the_stored_columns_the_features_name(stored, monkeypatch):
    # The stored columns come from the heartbeats a slice at a time: the 11 the features name,
    # not the 36 stored, and the same ones for every slice.
    monkeypatch.setattr(assemble, "SLICE_HEARTBEATS", 13)
    joined = []
    real = assemble._with_stored

    def spy(rows, stored_rows, named):
        joined.append(named)
        return real(rows, stored_rows, named)

    monkeypatch.setattr(assemble, "_with_stored", spy)
    chunked(stored)
    assert len(joined) > 2  # the empty table's and then one for each slice
    assert all(named == joined[0] for named in joined)
    assert {"entity", "ai_input_tokens"} <= set(joined[0])
    assert not {"user_agent", "dedupe_key"} & set(joined[0])
    assert len(joined[0]) < 36


def test_the_timeline_with_its_stored_columns_is_the_stored_rows(stored):
    # `_stored_rows` is the one query the lazy table reads; the slices read the timeline and join
    # the stored columns on, which must give the same rows (the columns are in another order).
    plain = EngineParams()
    with subject_relation(stored, "me") as relation:
        named = assemble._columns_named(all_features(), stored.table(relation).columns)
        whole = assemble._stored_rows(stored, relation, plain, 900.0, named)
        joined = assemble._with_stored(
            assemble._timeline(stored, relation, plain, 900.0),
            stored.sql(f"SELECT * FROM {relation}"),
            named,
        )
        columns = sorted(whole.columns)
        assert sorted(joined.columns) == columns
        project = ", ".join(f'"{column}"' for column in columns)
        assert joined.project(project).order("seq").fetchall() == (
            whole.project(project).order("seq").fetchall()
        )


def test_the_columns_named_are_in_the_order_stored_and_always_have_seq_and_time():
    stored = ["time", "branch", "seq", "entity", "is_write"]
    named = assemble._columns_named(all_features(), stored)
    assert named == ["time", "seq", "entity", "is_write"]


def test_a_range_with_no_session_is_empty(stored):
    assert lazy(stored, sessions=(50, 60))[1] == []
