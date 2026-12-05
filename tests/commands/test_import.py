import gzip
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.store.connect import connect
from jsondoc import unwrap

FIXTURES = Path(__file__).parents[1] / "fixtures"
EXPORT = FIXTURES / "hackatime-export" / "export.json"
API = FIXTURES / "hackatime-api" / "listing.json"
DUMP = FIXTURES / "wakatime-dump" / "dump.json"
USER_AGENTS = FIXTURES / "wakatime-dump" / "user-agents.json"
CLI = FIXTURES / "wakatime-cli-json" / "heartbeats.json"

runner = CliRunner(env={"COLUMNS": "200"})  # wide enough that Rich does not wrap a table row


@pytest.fixture
def db(tmp_path):
    return tmp_path / "test.duckdb"


def run_import(db, *args):
    return runner.invoke(app, ["import", *map(str, args), "--db", str(db)])


def cells_of(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip("│| ").replace("│", "|").split("|")]


def rows_of(output: str, name: str) -> dict[str, str]:
    """The cells of the table row for file `name`, by the heading of their column."""
    lines = output.splitlines()
    heading = next(line for line in lines if "format" in line and "inserted" in line)
    row = cells_of(next(line for line in lines if name in line))
    return dict(zip(cells_of(heading), row, strict=True))


def count(db, table, where="true"):
    with connect(db, read_only=True) as con:
        return con.execute(f"SELECT count(*) FROM {table} WHERE {where}").fetchone()[0]


@pytest.mark.parametrize(
    ("path", "source_format", "read", "inserted", "rejected"),
    [
        pytest.param(EXPORT, "hackatime-export", 10, 5, 5, id="export"),
        pytest.param(API, "hackatime-api", 8, 4, 4, id="api"),
        pytest.param(DUMP, "wakatime-dump", 9, 4, 5, id="dump"),
        pytest.param(CLI, "wakatime-cli-json", 10, 5, 5, id="cli"),
    ],
)
def test_each_fixture_imports_and_the_summary_shows_the_counts(
    db, path, source_format, read, inserted, rejected
):
    result = run_import(db, path)
    assert result.exit_code == 0, result.output
    cells = rows_of(result.output, path.name)
    assert cells | {"time range (UTC)": ""} == {
        "file": path.name,
        "subject": "default",
        "format": source_format,
        "read": str(read),
        "inserted": str(inserted),
        "duplicate": "0",
        "rejected": str(rejected),
        "time range (UTC)": "",
    }
    assert count(db, "heartbeats") == inserted
    assert count(db, "rejects") == rejected


def test_the_summary_shows_the_time_range_in_utc(db):
    result = run_import(db, CLI)
    assert "2023-11-14 22:13:20Z to 2023-11-14 22:15:40Z" in result.output


def test_the_database_is_created_and_migrated_when_it_is_missing(db):
    assert not db.exists()
    assert run_import(db, CLI).exit_code == 0
    assert db.exists()


def test_the_same_file_twice_reports_duplicates(db):
    run_import(db, CLI)
    cells = rows_of(run_import(db, CLI).output, CLI.name)
    assert [cells[name] for name in ("inserted", "duplicate", "rejected")] == ["0", "5", "5"]
    assert (
        cells["time range (UTC)"] == "-"
    )  # nothing inserted, so there is no span of inserted rows


def test_several_files_in_one_call_each_get_a_row(db):
    # The two fixtures cover the same period in different formats, which is an overlap.
    result = run_import(db, API, CLI, "--subject", "me", "--allow-overlap")
    assert result.exit_code == 0, result.output
    assert rows_of(result.output, API.name)["format"] == "hackatime-api"
    assert rows_of(result.output, CLI.name)["format"] == "wakatime-cli-json"
    # 4 + 5 rows. The README row that both fixtures have, with the same key fields and time, is two
    # heartbeats: the listing's has an id and the queue's none (a source row id is in the key).
    assert count(db, "heartbeats", "subject = 'me'") == 9


def test_the_default_subject_is_default(db):
    run_import(db, CLI)
    assert count(db, "heartbeats", "subject = 'default'") == 5


def test_the_summary_names_the_subject_the_rows_went_to(db):
    asked = run_import(db, CLI, "--subject", "alice")
    assert rows_of(asked.output, CLI.name)["subject"] == "alice"
    left_out = run_import(db, CLI)
    assert rows_of(left_out.output, CLI.name)["subject"] == "default"


def test_a_subject_with_a_control_character_is_shown_as_text(db):
    result = run_import(db, CLI, "--subject", "\x1b[2J")
    assert "\x1b" not in result.output
    assert r"\x1b[2J" in result.output


def test_the_json_names_the_subject_of_a_file_that_failed_too(db, tmp_path):
    what = tmp_path / "what.json"
    what.write_text('{"heartbeats": []}', encoding="utf-8")
    result = run_import(db, what, "--subject", "alice", "--json")
    assert result.exit_code == 1
    [outcome] = unwrap(result.stdout, "files")
    assert outcome["subject"] == "alice"
    assert outcome["error"]


def test_a_zipped_or_gzipped_file_is_read(db, tmp_path):
    packed = tmp_path / "queue.bin"
    packed.write_bytes(gzip.compress(CLI.read_bytes()))
    result = run_import(db, packed)
    assert result.exit_code == 0, result.output
    assert rows_of(result.output, "queue.bin")["format"] == "wakatime-cli-json"


def test_a_format_can_be_given(db):
    result = run_import(db, CLI, "--format", "wakatime-cli-json")
    assert result.exit_code == 0, result.output


class TestJson:
    def test_one_object_per_file_with_the_counts_of_the_table(self, db):
        result = run_import(db, CLI, "--json")
        assert result.exit_code == 0, result.output
        [outcome] = unwrap(result.stdout, "files")
        assert outcome == {
            "file": str(CLI),
            "subject": "default",
            "error": None,
            "import_id": 1,
            "format": "wakatime-cli-json",
            "read": 10,
            "inserted": 5,
            "duplicate": 0,
            "rejected": 5,
            "time_range": [1_700_000_000.5, 1_700_000_140.5],
            "warnings": [
                "5 of 10 rows were rejected, see `heartline inspect rejects --import-id 1`"
            ],
        }
        assert "Imported" not in result.output  # no table beside it

    def test_a_file_that_failed_has_its_error_and_no_counts_and_the_exit_status_is_1(
        self, db, tmp_path
    ):
        what = tmp_path / "what.json"
        what.write_text('{"heartbeats": []}', encoding="utf-8")
        result = run_import(db, CLI, what, "--json")
        assert result.exit_code == 1
        good, bad = unwrap(result.stdout, "files")
        assert good["inserted"] == 5
        assert bad["file"] == str(what)
        assert bad["error"]
        assert (bad["format"], bad["read"], bad["time_range"], bad["warnings"]) == (
            None,
            None,
            None,
            [],
        )

    def test_the_error_is_on_stderr_as_well_so_that_stdout_stays_json(self, db, tmp_path):
        every = tmp_path / "bad.json"
        every.write_text(json.dumps([1, {"nope": 1}]), encoding="utf-8")
        result = run_import(db, every, "--json")
        assert result.exit_code == 1
        assert unwrap(result.stdout, "files")[0]["rejected"] == 2
        assert "every one of the 2 rows was rejected" in result.stderr

    def test_a_file_with_no_heartbeats_is_a_warning_and_not_an_error(self, db, tmp_path):
        empty = tmp_path / "empty.json"
        empty.write_text("[]", encoding="utf-8")
        result = run_import(db, empty, "--json")
        assert result.exit_code == 0
        assert unwrap(result.stdout, "files")[0]["warnings"] == ["the file holds no heartbeats"]
        assert "warning: empty.json: the file holds no heartbeats" in result.stderr


class TestSomeRowsRejected:
    """Half the rows of a real export may be refused; the table says how many but not where to
    look, so the line after it does (it did only when every row was refused)."""

    def test_it_is_a_warning_that_points_at_the_rejects_and_the_exit_status_is_0(self, db):
        result = run_import(db, CLI)
        assert result.exit_code == 0, result.output
        assert result.stderr.strip() == (
            "warning: heartbeats.json: 5 of 10 rows were rejected, "
            "see `heartline inspect rejects --import-id 1`"
        )

    def test_the_json_has_it_in_warnings_and_stdout_stays_json(self, db):
        result = run_import(db, CLI, "--json")
        [warning] = unwrap(result.stdout, "files")[0]["warnings"]
        assert warning.startswith("5 of 10 rows were rejected, see `heartline inspect rejects")

    def test_a_file_with_no_rejected_row_has_none(self, db):
        day = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
        assert run_import(db, day).stderr == ""


class TestUserErrors:
    def test_every_row_rejected_exits_non_zero_and_points_at_the_rejects(self, db, tmp_path):
        path = tmp_path / "bad.json"
        path.write_text(json.dumps([1, 2, {"nope": 1}]), encoding="utf-8")
        result = run_import(db, path)
        assert result.exit_code == 1
        assert "every one of the 3 rows was rejected" in result.output
        assert "heartline inspect rejects --import-id 1" in result.output

    def test_a_file_with_no_rows_is_not_an_error(self, db, tmp_path):
        path = tmp_path / "empty.json"
        path.write_text("[]", encoding="utf-8")
        assert run_import(db, path).exit_code == 0

    def test_an_unknown_format_name_is_a_message_not_a_traceback(self, db):
        result = run_import(db, CLI, "--format", "csv")
        assert result.exit_code == 1
        assert "unknown format 'csv'" in result.output
        assert "Traceback" not in result.output

    def test_a_file_in_no_known_format(self, db, tmp_path):
        path = tmp_path / "what.json"
        path.write_text('{"heartbeats": []}', encoding="utf-8")
        result = run_import(db, path)
        assert result.exit_code == 1
        assert (
            "error: what.json: cannot tell the format, pass --format with one of" in result.output
        )
        assert result.output.count("what.json") == 1  # the command names the file, the message not

    def test_a_truncated_file_is_a_message_and_the_other_files_still_import(self, db, tmp_path):
        cut = tmp_path / "cut.json"
        cut.write_text('[{"time": 1700000000.5}, {"time": 17', encoding="utf-8")
        result = run_import(db, cut, CLI)
        assert result.exit_code == 1
        assert f"error: {cut.name}" in result.output
        assert rows_of(result.output, CLI.name)["inserted"] == "5"

    def test_a_missing_file_is_a_usage_error(self, db, tmp_path):
        result = run_import(db, tmp_path / "nope.json")
        assert result.exit_code == 2
        assert not db.exists()

    def test_an_overlap_is_refused_and_named(self, db):
        run_import(db, CLI)
        result = run_import(db, EXPORT)
        assert result.exit_code == 1
        assert "5 rows of subject 'default' from wakatime-cli-json" in result.output
        assert count(db, "heartbeats") == 5

    def test_allow_overlap_imports_with_a_warning(self, db):
        run_import(db, CLI)
        result = run_import(db, EXPORT, "--allow-overlap")
        assert result.exit_code == 0, result.output
        assert "warning: export.json" in result.output
        assert "may now be stored twice" in result.output

    def test_a_bad_user_agents_file_stops_before_anything_is_imported(self, db, tmp_path):
        bad = tmp_path / "agents.json"
        bad.write_text("[1, 2]", encoding="utf-8")
        result = run_import(db, DUMP, "--user-agents", bad)
        assert result.exit_code == 1
        assert "expected a list of user agents" in result.output
        assert not db.exists()

    def test_a_file_name_with_brackets_is_shown_as_it_is(self, db, tmp_path):
        path = tmp_path / "queue [1].json"
        path.write_bytes(CLI.read_bytes())
        assert "queue [1].json" in run_import(db, path).output


class TestUserAgents:
    def test_the_lookup_fills_the_editor_of_a_dump(self, db):
        result = run_import(db, DUMP, "--user-agents", USER_AGENTS)
        assert result.exit_code == 0, result.output
        assert count(db, "heartbeats", "editor IS NOT NULL") == 2

    def test_without_it_there_is_no_editor(self, db):
        run_import(db, DUMP)
        assert count(db, "heartbeats", "editor IS NOT NULL") == 0

    def test_for_another_format_it_is_ignored_with_a_warning(self, db):
        result = run_import(db, CLI, "--user-agents", USER_AGENTS)
        assert result.exit_code == 0, result.output
        assert "the user agents file only applies to wakatime-dump" in result.output
