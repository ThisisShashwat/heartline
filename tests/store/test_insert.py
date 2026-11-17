from itertools import pairwise

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from factories import heartbeat
from heartline.model.heartbeat import Heartbeat
from heartline.store.imports import create_import
from heartline.store.insert import MODEL_COLUMNS, BatchResult, insert_batch

BASE = 1_700_000_000.0


@pytest.fixture
def migrated(shared):
    """Shadows the conftest fixture: the module's shared database with its heartbeats cleared."""
    shared.execute("DELETE FROM heartbeats")
    return shared


def stored(con, columns="time"):
    return con.execute(f"SELECT {columns} FROM heartbeats ORDER BY seq").fetchall()


def beats(*times, **overrides):
    return [heartbeat(time=BASE + t, **overrides) for t in times]


def test_new_rows_are_inserted(migrated, import_id):
    result = insert_batch(migrated, import_id, "me", beats(0, 1, 2))
    assert result == BatchResult(inserted=3, duplicate=0)
    assert stored(migrated) == [(BASE,), (BASE + 1,), (BASE + 2,)]


def test_store_columns_are_filled(migrated, import_id):
    insert_batch(migrated, import_id, "me", beats(0))
    row = migrated.execute(
        "SELECT subject, import_id, length(dedupe_key), source_format FROM heartbeats"
    ).fetchone()
    assert row == ("me", import_id, 32, "hackatime-export")


def test_importing_the_same_rows_again_inserts_nothing(migrated, import_id):
    rows = beats(0, 1, 2)
    insert_batch(migrated, import_id, "me", rows)
    again = insert_batch(migrated, import_id, "me", rows)
    assert again == BatchResult(inserted=0, duplicate=3)
    assert len(stored(migrated)) == 3


def test_a_repeat_inside_one_batch_keeps_the_first(migrated, import_id):
    first, second = beats(0, 0)
    first = first.model_copy(update={"source_row_id": "first"})
    second = second.model_copy(update={"source_row_id": "second"})
    result = insert_batch(migrated, import_id, "me", [first, second])
    assert result == BatchResult(inserted=1, duplicate=1)
    assert stored(migrated, "source_row_id") == [("first",)]


def test_the_same_heartbeat_is_kept_once_per_subject(migrated, import_id):
    insert_batch(migrated, import_id, "me", beats(0))
    other = insert_batch(migrated, import_id, "someone-else", beats(0))
    assert other == BatchResult(inserted=1, duplicate=0)


def test_null_and_empty_string_are_the_same_heartbeat(migrated, import_id):
    insert_batch(migrated, import_id, "me", [heartbeat(branch=None)])
    result = insert_batch(migrated, import_id, "me", [heartbeat(branch="")])
    assert result == BatchResult(inserted=0, duplicate=1)


def test_an_empty_batch_does_nothing(migrated, import_id):
    assert insert_batch(migrated, import_id, "me", []) == BatchResult(0, 0)
    assert stored(migrated) == []


def test_rows_can_come_from_a_generator(migrated, import_id):
    result = insert_batch(migrated, import_id, "me", (b for b in beats(0, 1)))
    assert result.inserted == 2


def test_seq_follows_file_order_and_storage_follows_time(migrated, import_id):
    insert_batch(migrated, import_id, "me", beats(5, 3, 9, 1))
    assert stored(migrated) == [(BASE + 5,), (BASE + 3,), (BASE + 9,), (BASE + 1,)]
    on_disk = migrated.execute("SELECT time FROM heartbeats ORDER BY rowid").fetchall()
    assert on_disk == [(BASE + 1,), (BASE + 3,), (BASE + 5,), (BASE + 9,)]


def test_seq_keeps_increasing_across_batches(migrated, import_id):
    insert_batch(migrated, import_id, "me", beats(2, 1))
    insert_batch(migrated, import_id, "me", beats(4, 3))
    assert stored(migrated) == [(BASE + t,) for t in (2, 1, 4, 3)]


def test_equal_times_stay_in_file_order(migrated, import_id):
    rows = [heartbeat(time=BASE, entity=f"/f{i}.py") for i in range(50)]
    insert_batch(migrated, import_id, "me", rows)
    assert stored(migrated, "entity") == [(f"/f{i}.py",) for i in range(50)]


def test_a_failed_batch_leaves_nothing_behind_and_the_next_one_works(migrated, import_id):
    with pytest.raises(duckdb.ConversionException):
        insert_batch(migrated, "not an id", "me", beats(0))
    assert stored(migrated) == []
    temp_tables = migrated.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = 'batch_stage'"
    ).fetchone()
    assert temp_tables == (0,)
    assert insert_batch(migrated, import_id, "me", beats(0)).inserted == 1


FULL = {
    "source_format": "hackatime-export",
    "source_row_id": "42",
    "time": 1_700_000_000.123456,
    "created_at": 1_700_000_100.5,
    "origin": "direct_entry",
    "entity": '/home/u/proj/src/modé "q" \\ \U0001f600.py',
    "type": "file",
    "category": "ai coding",
    "project": "proj",
    "branch": "main",
    "language": "Python",
    "editor": "claude-code",
    "operating_system": "linux",
    "machine": "box",
    "user_agent": "wakatime/v2.28.4 (linux) go1.24 claude-code/2.1",
    "is_write": True,
    "lineno": 12,
    "lines": 340,
    "cursorpos": 7,
    "line_additions": 5,
    "line_deletions": 2,
    "project_root_count": 3,
    "dependencies": ["numpy", "pandas"],
    "ai_model": "claude-sonnet-5-5",
    "ai_session": "abc-123",
    "ai_subscription_plan": "max",
    "ai_input_tokens": 2**40,
    "ai_output_tokens": 77,
    "ai_cached_input_tokens": 0,
    "ai_prompt_length": 250,
    "ai_line_changes": -4,
    "human_line_changes": 9,
}


def test_the_full_fixture_sets_every_model_field():
    assert set(FULL) == set(MODEL_COLUMNS)


def stored_models(con):
    rows = con.execute(f"SELECT {', '.join(MODEL_COLUMNS)} FROM heartbeats ORDER BY seq").fetchall()
    return [Heartbeat(**dict(zip(MODEL_COLUMNS, row, strict=True))) for row in rows]


def test_every_field_round_trips_through_the_store(migrated, import_id):
    beat = Heartbeat(**FULL)
    insert_batch(migrated, import_id, "me", [beat])
    assert stored_models(migrated) == [beat]


def test_missing_fields_are_stored_as_null_not_defaults(migrated, import_id):
    beat = Heartbeat(source_format="wakatime-cli-json", time=BASE)
    insert_batch(migrated, import_id, "me", [beat])
    assert stored_models(migrated) == [beat]


# NUL is stripped by the model, and the unit and record separators are the dedupe key's joiners.
characters = st.characters(codec="utf-8", exclude_characters="\x00\x1e\x1f")
texts = st.text(characters, max_size=30) | st.none()
small_ints = st.integers(-(2**31), 2**31 - 1) | st.none()
epoch_seconds = st.floats(1e9, 2e9, exclude_max=True)
heartbeats = st.builds(
    Heartbeat,
    source_format=st.sampled_from(["hackatime-export", "wakatime-dump"]),
    time=epoch_seconds,
    created_at=epoch_seconds | st.none(),
    entity=texts,
    project=texts,
    is_write=st.booleans() | st.none(),
    lineno=small_ints,
    ai_input_tokens=st.integers(-(2**63), 2**63 - 1) | st.none(),
    dependencies=st.lists(st.text(characters, max_size=10), max_size=3) | st.none(),
)
KEY_FREE_FIELDS = {"source_format", "source_row_id", "created_at", "origin"}

# Each insert_batch call costs about 50 ms of DuckDB planning however small the batch is, so the
# properties below run 25 examples on one shared connection instead of the profile's 100 or 200.
SLOW_PROPERTY = settings(deadline=None, max_examples=25)


def empty(con) -> int:
    """Clear the shared database and return a fresh import id."""
    con.execute("DELETE FROM heartbeats")
    return create_import(con, "me", "x")


@SLOW_PROPERTY
@given(
    st.lists(heartbeats, max_size=8, unique_by=lambda h: h.model_dump_json(exclude=KEY_FREE_FIELDS))
)
def test_arbitrary_distinct_heartbeats_round_trip_exactly(shared, rows):
    result = insert_batch(shared, empty(shared), "me", rows)
    assert result == BatchResult(inserted=len(rows), duplicate=0)
    assert stored_models(shared) == rows


# Few distinct values, so a list of these repeats rows often enough to exercise the dedupe.
repeating = st.builds(
    Heartbeat,
    source_format=st.just("hackatime-export"),
    time=st.sampled_from([BASE, BASE + 1, BASE + 2]),
    entity=st.sampled_from(["/a.py", "/b.py", None]),
    branch=st.sampled_from(["main", None]),
)


def import_in_pieces(con, rows, cuts):
    """Insert `rows` split at `cuts`. Return what is stored, in seq order, and the summed counts."""
    import_id = empty(con)
    bounds = [0, *sorted(cuts), len(rows)]
    results = [
        insert_batch(con, import_id, "me", rows[start:end]) for start, end in pairwise(bounds)
    ]
    columns = ", ".join(MODEL_COLUMNS)
    contents = con.execute(f"SELECT dedupe_key, {columns} FROM heartbeats ORDER BY seq").fetchall()
    return contents, sum(r.inserted for r in results), sum(r.duplicate for r in results)


@SLOW_PROPERTY
@given(st.lists(repeating, max_size=12), st.lists(st.integers(0, 12), max_size=2))
def test_importing_in_any_split_equals_importing_whole(shared, rows, cuts):
    cuts = [cut for cut in cuts if cut <= len(rows)]
    assert import_in_pieces(shared, rows, cuts) == import_in_pieces(shared, rows, [])


@SLOW_PROPERTY
@given(st.lists(repeating, max_size=12))
def test_importing_twice_inserts_nothing_the_second_time(shared, rows):
    import_id = empty(shared)
    first = insert_batch(shared, import_id, "me", rows)
    second = insert_batch(shared, import_id, "me", rows)
    assert first.inserted == len({row.model_dump_json() for row in rows})
    assert second == BatchResult(inserted=0, duplicate=len(rows))


class TestBatchTimeRange:
    """The duplicate check only looks at stored rows inside the batch's time range (T006b).

    Equal keys have equal times, so nothing outside the range can be a duplicate. These tests make
    sure the range never hides one: wide, single instant, edges, and stored rows beyond the edges.
    """

    YEARS = 3 * 365 * 86_400

    def test_a_wide_range_counts_its_duplicates_and_inserts_the_rest(self, migrated, import_id):
        insert_batch(migrated, import_id, "me", beats(0, 1, self.YEARS // 2, self.YEARS))
        insert_batch(
            migrated, import_id, "me", beats(-1_000, self.YEARS + 1_000)
        )  # beyond the edges
        batch = beats(0, self.YEARS // 2, self.YEARS, 5)
        assert insert_batch(migrated, import_id, "me", batch) == BatchResult(1, 3)

    def test_a_single_instant_counts_its_duplicates(self, migrated, import_id):
        at_once = [heartbeat(time=BASE + 7, entity=f"/f{i}.py") for i in range(4)]
        insert_batch(migrated, import_id, "me", [*at_once[:2], *beats(6, 8)])
        assert insert_batch(migrated, import_id, "me", at_once) == BatchResult(2, 2)

    def test_a_single_row_is_its_own_range(self, migrated, import_id):
        insert_batch(migrated, import_id, "me", beats(0, 1, 2))
        assert insert_batch(migrated, import_id, "me", beats(1)) == BatchResult(0, 1)

    def test_fractional_times_at_both_edges_of_the_range_are_duplicates(self, migrated, import_id):
        edges = [BASE + 0.1234567, BASE + 86_400.7654321]
        rows = [heartbeat(time=t) for t in edges]
        insert_batch(migrated, import_id, "me", rows)
        assert insert_batch(migrated, import_id, "me", rows) == BatchResult(0, 2)

    def test_stored_rows_outside_the_range_do_not_count(self, migrated, import_id):
        insert_batch(migrated, import_id, "me", beats(0, 100))
        assert insert_batch(migrated, import_id, "me", beats(50, 60)) == BatchResult(2, 0)


spread = st.builds(
    Heartbeat,
    source_format=st.just("hackatime-export"),
    time=st.sampled_from([BASE, BASE + 0.5, BASE + 1e6, BASE + 9e7]),
    entity=st.sampled_from(["/a.py", None]),
)


@SLOW_PROPERTY
@given(st.lists(spread, max_size=12), st.lists(st.integers(0, 12), max_size=3))
def test_importing_in_any_split_equals_importing_whole_over_a_wide_time_range(shared, rows, cuts):
    cuts = [cut for cut in cuts if cut <= len(rows)]
    assert import_in_pieces(shared, rows, cuts) == import_in_pieces(shared, rows, [])
