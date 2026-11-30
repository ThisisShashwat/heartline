"""The synthetic fixture with the shape of the first real Hackatime export (run 032).

tests/fixtures/hackatime-export/real-shape.json is made up; its README lists the nine rows.
"""

import json
from contextlib import closing
from pathlib import Path

from heartline.ingest.container import open_dump
from heartline.ingest.formats.hackatime_export import EXPORT_FIELDS, read
from heartline.ingest.rows import Rejected
from heartline.ingest.runner import import_file
from heartline.store.connect import connect
from heartline.store.migrate import migrate

FIXTURE = Path(__file__).parents[2] / "fixtures" / "hackatime-export" / "real-shape.json"
SECONDS = 1_700_000_000.0  # 2023-11-14T22:13:20Z


def read_all():
    with open_dump(FIXTURE) as stream:
        return list(read(stream))


def test_every_row_has_the_30_keys_of_the_real_export_and_none_is_rejected():
    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    expected = {*EXPORT_FIELDS, "time", "created_at", "updated_at"}
    assert len(expected) == 30
    assert all(set(row) == expected for row in document["heartbeats"])
    results = read_all()
    assert len(results) == 9
    assert not any(isinstance(result, Rejected) for result in results)


def test_times_are_whole_seconds_with_a_zero_offset_and_created_at_ends_in_z():
    first = read_all()[0]
    assert (first.time, first.created_at) == (SECONDS, SECONDS + 71.0)  # 22:14:31Z


def test_the_empty_strings_and_the_test_entry_become_null_or_stay_as_the_source_said():
    rows = {row.source_row_id: row for row in read_all()}
    assert rows["5001"].branch is None  # "" in the file
    test_entry = rows["5030"]
    assert (test_entry.origin, test_entry.editor, test_entry.operating_system) == (
        "test_entry",
        None,
        None,
    )
    assert (test_entry.user_agent, test_entry.project) == (None, None)
    lapse = rows["5020"]
    assert (lapse.category, lapse.type, lapse.editor) == ("timelapsing", "timelapse", "lapse")


def test_rows_of_one_second_that_differ_only_by_id_are_all_imported(tmp_path):
    with closing(connect(tmp_path / "real.duckdb")) as con:
        migrate(con)
        first = import_file(con, FIXTURE, "me")
        assert (first.rows_read, first.inserted, first.duplicate, first.rejected) == (9, 9, 0, 0)
        assert first.warnings == []  # total_heartbeats says 9
        again = import_file(con, FIXTURE, "me")
        assert (again.inserted, again.duplicate) == (0, 9)  # the same ids are the same rows
        pairs = con.execute(
            "SELECT time, count(*) FROM heartbeats GROUP BY time HAVING count(*) > 1 ORDER BY time"
        ).fetchall()
    assert pairs == [(SECONDS, 3), (SECONDS + 1.0, 2), (SECONDS + 400.0, 2)]
