import json
from pathlib import Path

import ijson
import pytest

from heartline.ingest import detect, runner
from heartline.ingest.formats.wakatime_dump import load_user_agents
from heartline.ingest.runner import READERS, OverlapError, UnknownFormat, import_file
from heartline.store.imports import sha256_of_file

FIXTURES = Path(__file__).parents[1] / "fixtures"
EXPORT = FIXTURES / "hackatime-export" / "export.json"
API = FIXTURES / "hackatime-api" / "listing.json"
DUMP = FIXTURES / "wakatime-dump" / "dump.json"
USER_AGENTS = FIXTURES / "wakatime-dump" / "user-agents.json"
CLI = FIXTURES / "wakatime-cli-json" / "heartbeats.json"

# fixture, expected format, inserted, rejected
CASES = [
    pytest.param(EXPORT, "hackatime-export", 5, 5, id="export"),
    pytest.param(API, "hackatime-api", 4, 4, id="api"),
    pytest.param(DUMP, "wakatime-dump", 4, 5, id="dump"),
    pytest.param(CLI, "wakatime-cli-json", 5, 5, id="cli"),
]


def import_row(con, import_id):
    columns = (
        "subject, source_format, file_name, file_sha256, rows_read, rows_inserted, "
        "rows_duplicate, rows_rejected, meta"
    )
    return con.execute(f"SELECT {columns} FROM imports WHERE id = ?", [import_id]).fetchone()


def count(con, table, where="true"):
    return con.execute(f"SELECT count(*) FROM {table} WHERE {where}").fetchone()[0]


def test_the_reader_names_are_the_detected_format_names():
    names = {detect.EXPORT, detect.SYNTHETIC, detect.API, detect.DUMP, detect.CLI, detect.HEARTLINE}
    assert set(READERS) == names


@pytest.mark.parametrize(("path", "source_format", "inserted", "rejected"), CASES)
def test_each_fixture_imports_with_the_right_counts(con, path, source_format, inserted, rejected):
    summary = import_file(con, path, "me")
    assert (summary.source_format, summary.inserted, summary.duplicate, summary.rejected) == (
        source_format,
        inserted,
        0,
        rejected,
    )
    assert summary.rows_read == inserted + rejected
    assert count(con, "heartbeats") == inserted
    assert count(con, "rejects") == rejected


def test_an_import_leaves_the_connection_free_for_relation_queries(con):
    # A result read with `fetchone` stays open and `con.sql(...).fetchall()` is then refused, which
    # `heartline verify` and anything else that queries the stored rows after an import would hit.
    import_file(con, EXPORT, "me")
    assert con.sql("SELECT count(*) FROM heartbeats").fetchall() == [(5,)]


@pytest.mark.parametrize(("path", "source_format", "inserted", "rejected"), CASES)
def test_the_imports_row_accounts_for_every_row(con, path, source_format, inserted, rejected):
    summary = import_file(con, path, "run-1")
    row = import_row(con, summary.import_id)
    assert row[:4] == ("run-1", source_format, path.name, sha256_of_file(path))
    assert row[4:8] == (inserted + rejected, inserted, 0, rejected)


@pytest.mark.parametrize(("path", "source_format", "inserted", "rejected"), CASES)
def test_the_stored_rows_carry_the_import_id_and_the_subject(
    con, path, source_format, inserted, rejected
):
    summary = import_file(con, path, "me")
    rows = con.execute("SELECT DISTINCT subject, import_id, source_format FROM heartbeats")
    assert rows.fetchall() == [("me", summary.import_id, source_format)]


@pytest.mark.parametrize(("path", "source_format", "inserted", "rejected"), CASES)
def test_importing_the_same_file_again_inserts_nothing(
    con, path, source_format, inserted, rejected
):
    import_file(con, path, "me")
    again = import_file(con, path, "me")
    assert (again.inserted, again.duplicate, again.rejected) == (0, inserted, rejected)
    assert count(con, "heartbeats") == inserted
    assert count(con, "imports") == 2
    assert count(con, "rejects") == 2 * rejected


def test_the_same_file_under_another_subject_is_a_separate_set_of_rows(con):
    import_file(con, CLI, "me")
    other = import_file(con, CLI, "someone-else")
    assert other.inserted == 5
    assert count(con, "heartbeats") == 10


def test_rejects_keep_the_reason_the_index_and_the_row(con):
    summary = import_file(con, CLI, "me")
    rows = con.execute(
        "SELECT row_index, error, raw FROM rejects WHERE import_id = ? ORDER BY row_index",
        [summary.import_id],
    ).fetchall()
    assert [row[0] for row in rows] == [5, 6, 7, 8, 9]
    assert "no UTC offset" in rows[0][1]
    assert rows[1][1] == "unknown field: editor"
    assert json.loads(rows[4][2]) == [1700000230.5]


def test_the_time_range_is_that_of_the_inserted_rows(con):
    summary = import_file(con, CLI, "me")
    assert summary.time_range == (1_700_000_000.5, 1_700_000_140.5)


def test_a_file_with_no_rows_has_no_time_range(con, tmp_path):
    path = tmp_path / "empty.json"
    path.write_text("[]", encoding="utf-8")
    summary = import_file(con, path, "me")
    assert (summary.rows_read, summary.time_range) == (0, None)
    assert import_row(con, summary.import_id)[4:8] == (0, 0, 0, 0)


class TestMeta:
    def test_the_api_header_is_stored(self, con):
        summary = import_file(con, API, "me")
        meta = json.loads(import_row(con, summary.import_id)[8])
        assert meta == {
            "start_time": "2023-11-14T00:00:00.000+05:30",
            "end_time": "2023-11-14T23:59:59.999+05:30",
            "total_seconds": 90,
        }

    def test_the_export_info_is_stored(self, con):
        summary = import_file(con, EXPORT, "me")
        meta = json.loads(import_row(con, summary.import_id)[8])
        assert meta["export_info"]["total_heartbeats"] == 10
        assert meta["export_info"]["total_duration_seconds"] == 150

    def test_the_other_formats_have_no_meta(self, con):
        assert import_row(con, import_file(con, CLI, "me").import_id)[8] is None


class TestFormat:
    def test_a_given_format_beats_detection(self, con):
        summary = import_file(con, CLI, "me", format="hackatime-export")
        assert summary.source_format == "hackatime-export"
        assert (summary.inserted, summary.rejected) == (0, 0)  # an array has no `heartbeats.item`

    def test_an_unknown_format_name_is_refused_before_anything_is_stored(self, con):
        with pytest.raises(UnknownFormat, match="unknown format 'csv'"):
            import_file(con, CLI, "me", format="csv")
        assert count(con, "imports") == 0

    def test_a_file_that_matches_nothing_is_refused_and_the_message_lists_the_formats(
        self, con, tmp_path
    ):
        path = tmp_path / "what.json"
        path.write_text('{"heartbeats": [{"time": 1700000000.5}]}', encoding="utf-8")
        with pytest.raises(
            UnknownFormat, match=r"cannot tell the format, pass --format.*hackatime"
        ):
            import_file(con, path, "me")
        assert count(con, "imports") == 0

    def test_the_container_does_not_matter(self, con, tmp_path):
        import gzip

        path = tmp_path / "queue.bin"
        path.write_bytes(gzip.compress(CLI.read_bytes()))
        assert import_file(con, path, "me").source_format == "wakatime-cli-json"


class TestUserAgents:
    def test_the_lookup_fills_a_dump(self, con):
        import_file(con, DUMP, "me", user_agents=load_user_agents(USER_AGENTS))
        editors = con.execute("SELECT editor FROM heartbeats WHERE editor IS NOT NULL")
        assert sorted(row[0] for row in editors.fetchall()) == ["Claude Code", "VS Code"]

    def test_without_it_the_columns_are_null(self, con):
        import_file(con, DUMP, "me")
        assert count(con, "heartbeats", "editor IS NOT NULL") == 0

    def test_given_for_another_format_it_is_ignored_with_a_warning(self, con):
        summary = import_file(con, CLI, "me", user_agents=load_user_agents(USER_AGENTS))
        assert summary.warnings == ["the user agents file only applies to wakatime-dump, ignored"]
        assert summary.inserted == 5

    def test_no_warning_when_it_applies(self, con):
        summary = import_file(con, DUMP, "me", user_agents=load_user_agents(USER_AGENTS))
        assert summary.warnings == []


ROWS = [{"time": 1_700_000_000.5 + i, "entity": f"/f{i}.py"} for i in range(10)]


class TestBatches:
    def write(self, tmp_path, rows):
        path = tmp_path / "rows.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        return path

    @pytest.mark.parametrize("batch_size", [1, 3, 10, 11, 50_000])
    def test_the_result_does_not_depend_on_the_batch_size(self, con, tmp_path, batch_size):
        path = self.write(tmp_path, [*ROWS, 7, {"nope": 1}, *ROWS[:2]])
        summary = import_file(con, path, "me", batch_size=batch_size)
        assert (summary.inserted, summary.duplicate, summary.rejected) == (10, 2, 2)
        assert count(con, "heartbeats") == 10
        assert count(con, "rejects") == 2

    def test_a_file_made_only_of_rejects_is_counted(self, con, tmp_path):
        path = self.write(tmp_path, [1, 2, 3, {"nope": 1}])
        summary = import_file(con, path, "me", batch_size=2)
        assert (summary.inserted, summary.rejected) == (0, 4)
        assert count(con, "rejects") == 4

    def test_rows_keep_their_file_order_in_seq(self, con, tmp_path):
        shuffled = [ROWS[i] for i in (4, 1, 3, 0, 2)]
        import_file(con, self.write(tmp_path, shuffled), "me", batch_size=2)
        entities = con.execute("SELECT entity FROM heartbeats ORDER BY seq").fetchall()
        assert [row[0] for row in entities] == [f"/f{i}.py" for i in (4, 1, 3, 0, 2)]


class TestAFileThatFailsPartWay:
    def truncated(self, tmp_path):
        rows = ",".join(json.dumps({"time": 1_700_000_000.5 + i}) for i in range(5))
        path = tmp_path / "cut.json"
        path.write_text("[" + rows + ', {"time": 17000', encoding="utf-8")
        return path

    def test_the_error_is_raised_and_the_complete_batches_are_kept(self, con, tmp_path):
        with pytest.raises(ijson.JSONError):
            import_file(con, self.truncated(tmp_path), "me", batch_size=2)
        assert count(con, "heartbeats") == 4

    def test_the_imports_row_says_how_far_it_got_and_why_it_stopped(self, con, tmp_path):
        with pytest.raises(ijson.JSONError):
            import_file(con, self.truncated(tmp_path), "me", batch_size=2)
        row = con.execute("SELECT rows_inserted, meta FROM imports").fetchone()
        assert row[0] == 4
        assert json.loads(row[1])["error"].startswith("IncompleteJSONError")

    def test_importing_the_fixed_file_again_is_safe(self, con, tmp_path):
        path = self.truncated(tmp_path)
        with pytest.raises(ijson.JSONError):
            import_file(con, path, "me", batch_size=2)
        rows = [{"time": 1_700_000_000.5 + i} for i in range(5)]
        path.write_text(json.dumps(rows), encoding="utf-8")
        summary = import_file(con, path, "me", batch_size=2)
        assert (summary.inserted, summary.duplicate) == (1, 4)
        assert count(con, "heartbeats") == 5


def cli_file(tmp_path, start, rows=3, name="cli.json"):
    path = tmp_path / name
    path.write_text(json.dumps([{"time": start + i} for i in range(rows)]), encoding="utf-8")
    return path


class TestOverlap:
    """The same heartbeats through two formats get two keys, so heartline warns and refuses."""

    def test_another_format_inside_the_time_range_is_refused(self, con):
        import_file(con, CLI, "me")
        with pytest.raises(OverlapError, match=r"5 rows of subject 'me' from wakatime-cli-json"):
            import_file(con, EXPORT, "me")

    def test_a_refusal_stores_nothing(self, con):
        import_file(con, CLI, "me")
        with pytest.raises(OverlapError):
            import_file(con, EXPORT, "me")
        assert count(con, "heartbeats") == 5
        assert count(con, "imports") == 1
        assert count(con, "rejects") == 5  # those of the first import only

    def test_the_error_carries_the_facts(self, con):
        import_file(con, CLI, "me")
        with pytest.raises(OverlapError) as error:
            import_file(con, EXPORT, "me")
        assert error.value.overlap["rows"] == 5
        assert error.value.overlap["formats"] == ["wakatime-cli-json"]
        assert error.value.overlap["start"] == 1_700_000_000.0

    def test_allow_overlap_imports_with_a_warning_and_records_it(self, con):
        import_file(con, CLI, "me")
        summary = import_file(con, EXPORT, "me", allow_overlap=True)
        # The two README rows have the same key fields and the same whole-second time, but the
        # export's has an id and the queue's has none, so they are two heartbeats (a source row id
        # is part of the key, migration 0006). Every other row differs too, which is the overlap.
        assert (summary.inserted, summary.duplicate) == (5, 0)
        assert "may now be stored twice" in summary.warnings[0]
        meta = json.loads(import_row(con, summary.import_id)[8])
        assert meta["overlap"]["rows"] == 5

    def test_the_same_format_overlapping_is_just_a_dedupe(self, con):
        import_file(con, CLI, "me")
        assert import_file(con, CLI, "me").warnings == []

    def test_another_subject_is_not_an_overlap(self, con):
        import_file(con, CLI, "me")
        assert import_file(con, EXPORT, "someone-else").inserted == 5

    def test_another_format_outside_the_time_range_is_fine(self, con, tmp_path):
        import_file(con, CLI, "me")
        early = tmp_path / "early.json"
        rows = [{"time": 1_600_000_000.5}, {"time": 1_600_000_001.5}]
        early.write_text(json.dumps({"total_seconds": 1, "heartbeats": rows}), encoding="utf-8")
        summary = import_file(con, early, "me")
        assert (summary.source_format, summary.inserted, summary.warnings) == (
            "hackatime-api",
            2,
            [],
        )

    def test_only_rows_inside_the_range_are_counted(self, con, tmp_path):
        import_file(con, cli_file(tmp_path, 1_700_000_000.5, rows=10, name="a.json"), "me")
        other = tmp_path / "b.json"
        rows = [{"time": 1_700_000_003.5}, {"time": 1_700_000_004.5}]
        other.write_text(json.dumps({"total_seconds": 1, "heartbeats": rows}), encoding="utf-8")
        with pytest.raises(OverlapError) as error:
            import_file(con, other, "me")
        assert error.value.overlap["rows"] == 2  # of the 10 stored, the ones at 3.5 and 4.5

    def test_a_file_with_no_readable_time_cannot_overlap(self, con, tmp_path):
        import_file(con, CLI, "me")
        path = tmp_path / "bad.json"
        path.write_text('{"days": [{"heartbeats": [{"nope": 1}, 5]}]}', encoding="utf-8")
        summary = import_file(con, path, "me")
        assert (summary.inserted, summary.rejected) == (0, 2)

    def test_the_first_import_of_a_subject_never_scans_for_a_range(self, con, monkeypatch):
        def scan(*_):
            raise AssertionError("the file was scanned for nothing")

        monkeypatch.setattr(runner, "_file_time_range", scan)
        assert import_file(con, CLI, "me").inserted == 5


class TestCountWarning:
    def export_with(self, tmp_path, total):
        document = json.loads(EXPORT.read_text(encoding="utf-8"))
        document["export_info"]["total_heartbeats"] = total
        path = tmp_path / "export.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_a_matching_count_has_no_warning(self, con):
        assert import_file(con, EXPORT, "me").warnings == []

    def test_a_different_count_is_a_warning_and_the_import_goes_on(self, con, tmp_path):
        summary = import_file(con, self.export_with(tmp_path, 99), "me")
        assert summary.warnings == ["export_info says 99 heartbeats but the file has 10 rows"]
        assert summary.inserted == 5

    @pytest.mark.parametrize("total", [None, "ten", True])
    def test_a_missing_or_odd_count_is_not_a_warning(self, con, tmp_path, total):
        assert import_file(con, self.export_with(tmp_path, total), "me").warnings == []


class TestAFileWithNoRows:
    def empty(self, tmp_path, text="[]"):
        path = tmp_path / "empty.json"
        path.write_text(text, encoding="utf-8")
        return path

    def test_it_is_a_warning_and_the_import_is_recorded(self, con, tmp_path):
        summary = import_file(con, self.empty(tmp_path), "me")
        assert summary.warnings == ["the file holds no heartbeats"]
        assert (summary.inserted, summary.duplicate, summary.rejected) == (0, 0, 0)
        assert count(con, "imports") == 1

    def test_a_file_of_duplicates_is_not_empty(self, con):
        import_file(con, CLI, "me")
        assert import_file(con, CLI, "me").warnings == []

    def test_an_export_that_says_it_holds_rows_has_the_count_warning_only(self, con, tmp_path):
        document = {"export_info": {"total_heartbeats": 3}, "heartbeats": []}
        path = self.empty(tmp_path, json.dumps(document))
        summary = import_file(con, path, "me", format="hackatime-export")
        assert summary.warnings == ["export_info says 3 heartbeats but the file has 0 rows"]
