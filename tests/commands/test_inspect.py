from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.store import queries
from jsondoc import unwrap

FIXTURES = Path(__file__).parents[1] / "fixtures"
API = FIXTURES / "hackatime-api" / "listing.json"
CLI = FIXTURES / "wakatime-cli-json" / "heartbeats.json"

runner = CliRunner(env={"COLUMNS": "220"})


@pytest.fixture(scope="module")
def loaded(tmp_path_factory):
    """A database with the CLI fixture as subject `a` (twice) and the API fixture as `b`."""
    path = tmp_path_factory.mktemp("inspect") / "inspect.duckdb"
    for fixture, subject in ((CLI, "a"), (CLI, "a"), (API, "b")):
        result = runner.invoke(
            app, ["import", str(fixture), "--subject", subject, "--db", str(path)]
        )
        assert result.exit_code == 0, result.output
    return path


def inspect(db, *args):
    return runner.invoke(app, ["inspect", *args, "--db", str(db)])


def cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip("│ ").split("│")]


def table_rows(output: str) -> list[list[str]]:
    return [cells(line) for line in output.splitlines() if line.startswith("│")]


class TestStats:
    def test_totals_and_the_time_range(self, loaded):
        result = inspect(loaded, "stats", "--subject", "a")
        assert result.exit_code == 0, result.output
        assert ["5", "2023-11-14 22:13:20Z to 2023-11-14 22:15:40Z"] in table_rows(result.output)

    def test_counts_per_category_most_common_first_with_none_shown(self, loaded):
        rows = table_rows(inspect(loaded, "stats", "--subject", "a").output)
        assert ["coding", "2"] in rows
        assert ["ai coding", "2"] in rows
        assert ["(none)", "1"] in rows  # the row without a category
        assert ["file", "4"] in rows
        assert ["app", "1"] in rows
        assert ["wakatime-cli-json", "5"] in rows

    def test_the_editor_of_a_cli_row_comes_from_its_user_agent(self, loaded):
        # Of the five wakatime-cli rows two are vscode, two claude-code, and one has no user agent.
        rows = table_rows(inspect(loaded, "stats", "--subject", "a").output)
        assert ["vscode", "2"] in rows
        assert ["claude-code", "2"] in rows
        assert ["(none)", "1"] in rows

    def test_a_subject_filter_changes_the_numbers(self, loaded):
        rows = table_rows(inspect(loaded, "stats", "--subject", "b").output)
        assert ["4", "2023-11-14 22:13:20Z to 2023-11-14 22:15:10Z"] in rows
        assert ["hackatime-api", "4"] in rows

    def test_without_a_subject_every_subject_counts(self, loaded):
        rows = table_rows(inspect(loaded, "stats").output)
        assert ["9", "2023-11-14 22:13:20Z to 2023-11-14 22:15:40Z"] in rows

    def test_a_subject_without_rows_shows_zero_and_no_groups(self, loaded):
        result = inspect(loaded, "stats", "--subject", "nobody")
        assert result.exit_code == 0
        assert table_rows(result.output)[1][0] == "0"
        assert "category" not in result.output


class TestHead:
    def test_the_earliest_rows_in_time_order_with_milliseconds(self, loaded):
        result = inspect(loaded, "head", "--subject", "a", "--limit", "2")
        assert result.exit_code == 0, result.output
        rows = table_rows(result.output)
        assert [row[0] for row in rows[1:]] == [
            "2023-11-14 22:13:20.500Z",
            "2023-11-14 22:13:50.123Z",
        ]
        assert rows[1][3] == "/home/dev/demo/app.py"

    def test_the_header_has_the_columns(self, loaded):
        header = table_rows(inspect(loaded, "head", "--limit", "1").output)[0]
        assert header == [
            "time",
            "category",
            "type",
            "entity",
            "project",
            "editor",
            "source_format",
        ]

    def test_the_default_limit_is_ten(self, loaded):
        assert len(table_rows(inspect(loaded, "head").output)) == 1 + 9

    def test_a_limit_of_zero_is_a_usage_error(self, loaded):
        assert inspect(loaded, "head", "--limit", "0").exit_code == 2


class TestRejects:
    def test_every_reject_with_its_reason(self, loaded):
        result = inspect(loaded, "rejects", "--import-id", "1")
        assert result.exit_code == 0, result.output
        rows = table_rows(result.output)
        assert [row[1] for row in rows[1:]] == ["5", "6", "7", "8", "9"]
        assert "no UTC offset" in rows[1][2]
        assert rows[2][2] == "unknown field: editor"
        assert rows[5][3] == "[1700000230.5]"

    def test_an_import_id_picks_one_import(self, loaded):
        second = table_rows(inspect(loaded, "rejects", "--import-id", "2").output)
        assert {row[0] for row in second[1:]} == {"2"}

    def test_without_an_id_all_imports_in_order(self, loaded):
        rows = table_rows(inspect(loaded, "rejects", "--limit", "50").output)[1:]
        assert [row[0] for row in rows[:5]] == ["1"] * 5
        assert {row[0] for row in rows} == {"1", "2", "3"}

    def test_the_limit(self, loaded):
        assert len(table_rows(inspect(loaded, "rejects", "--limit", "3").output)) == 1 + 3

    def test_a_long_raw_row_is_shortened(self, loaded):
        raw = table_rows(inspect(loaded, "rejects", "--import-id", "1").output)[3][3]
        assert raw.endswith("...")
        assert len(raw) == 80

    def test_an_import_without_rejects_shows_just_the_header(self, loaded):
        assert len(table_rows(inspect(loaded, "rejects", "--import-id", "99").output)) == 1


class TestJson:
    def test_stats_has_the_numbers_of_the_tables(self, loaded):
        result = inspect(loaded, "stats", "--subject", "a", "--json")
        assert result.exit_code == 0, result.output
        report = unwrap(result.output)
        assert (report["rows"], report["first"], report["last"]) == (
            5,
            1_700_000_000.5,
            1_700_000_140.5,
        )
        # Two each of `coding` and `ai coding`, the tie in name order, and the row with no category.
        assert report["counts"]["category"] == [
            {"value": "ai coding", "rows": 2},
            {"value": "coding", "rows": 2},
            {"value": None, "rows": 1},
        ]
        assert report["counts"]["source_format"] == [{"value": "wakatime-cli-json", "rows": 5}]

    def test_stats_of_a_subject_with_no_rows(self, loaded):
        report = unwrap(inspect(loaded, "stats", "--subject", "nobody", "--json").output)
        assert (report["rows"], report["first"], report["last"]) == (0, None, None)
        assert all(counts == [] for counts in report["counts"].values())

    def test_head_is_a_list_of_rows_by_column_with_the_time_in_epoch_seconds(self, loaded):
        result = inspect(loaded, "head", "--subject", "a", "--limit", "2", "--json")
        rows = unwrap(result.output, "rows")
        # The table cuts these to milliseconds (22:13:20.500 and 22:13:50.123), the JSON does not.
        assert [row["time"] for row in rows] == [1_700_000_000.5, 1_700_000_030.123456]
        assert list(rows[0]) == list(queries.HEAD_COLUMNS)
        assert rows[0]["entity"] == "/home/dev/demo/app.py"

    def test_rejects_keep_the_row_as_it_was_read_in_full(self, loaded):
        rows = unwrap(inspect(loaded, "rejects", "--import-id", "1", "--json").output, "rows")
        assert [row["row_index"] for row in rows] == [5, 6, 7, 8, 9]
        assert {row["import_id"] for row in rows} == {1}
        assert rows[1]["error"] == "unknown field: editor"
        assert len(rows[2]["raw"]) > 80  # the table cuts it, the JSON does not

    def test_an_import_without_rejects_is_an_empty_list(self, loaded):
        assert (
            unwrap(inspect(loaded, "rejects", "--import-id", "99", "--json").output, "rows") == []
        )


class TestTheDatabase:
    def test_a_missing_file_is_a_message(self, tmp_path):
        result = inspect(tmp_path / "nope.duckdb", "stats")
        assert result.exit_code == 1
        assert "no database at" in result.output
        assert "Traceback" not in result.output

    def test_a_file_that_is_not_a_heartline_database(self, tmp_path):
        path = tmp_path / "other.duckdb"
        duckdb.connect(str(path)).close()
        result = inspect(path, "stats")
        assert result.exit_code == 1
        assert "is not a heartline database" in result.output

    def test_the_environment_variable_names_the_database(self, loaded):
        result = CliRunner(env={"COLUMNS": "220", "HEARTLINE_DB": str(loaded)}).invoke(
            app, ["inspect", "stats", "--subject", "b"]
        )
        assert result.exit_code == 0, result.output
        assert "hackatime-api" in result.output
