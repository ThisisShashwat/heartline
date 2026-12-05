"""`heartline privacy scan`, and the gate that stops an export which would leak.

A scan is clean (exit 0) or it found something (exit 1, with the columns and kinds and never the
values). An export that would leak writes nothing: not the file and not its report.
"""

import json
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app
from heartline.privacy import scan as scanner
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from jsondoc import unwrap

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"

runner = CliRunner()


def invoke(*words):
    return runner.invoke(app, ["privacy", *words])


@pytest.fixture
def workspace(tmp_path):
    """The synthetic day under `demo`, with a salt."""
    db = tmp_path / "x.duckdb"
    assert (
        runner.invoke(app, ["import", str(DAY), "--subject", "demo", "--db", str(db)]).exit_code
        == 0
    )
    assert invoke("init", "--db", str(db)).exit_code == 0
    return db


def leaky_database(tmp_path, **overrides) -> Path:
    """A database whose one heartbeat has a stored name in a column the redaction keeps."""
    path = tmp_path / "leaky.duckdb"
    with connect(path) as con:
        migrate(con)
        rows = [heartbeat(project="acme-billing", **overrides)]
        insert_batch(con, create_import(con, "me", "hackatime-export"), "me", rows)
    assert invoke("init", "--db", str(path)).exit_code == 0
    return path


class TestScan:
    def test_a_redacted_export_scans_clean_against_its_database(self, workspace, tmp_path):
        out = tmp_path / "out.parquet"
        assert invoke("export", str(out), "--db", str(workspace)).exit_code == 0
        result = invoke("scan", str(out), "--db", str(workspace))
        assert result.exit_code == 0, result.output
        assert result.output.startswith("clean:")
        assert "9 patterns" in result.output

    def test_a_raw_export_is_not_clean_and_the_output_names_no_value(self, workspace, tmp_path):
        out = tmp_path / "raw.parquet"
        assert invoke("export", str(out), "--db", str(workspace), "--raw").exit_code == 0
        result = invoke("scan", str(out), "--db", str(workspace))
        assert result.exit_code == 1, result.output
        assert "column project: 1 value(s) hold a stored value" in result.output
        assert "column entity:" in result.output
        for value in ("demo", "/src/app.py", "models.py"):
            assert value not in result.output

    def test_json_says_the_same(self, workspace, tmp_path):
        out = tmp_path / "raw.json"
        assert invoke("export", str(out), "--db", str(workspace), "--raw").exit_code == 0
        result = invoke("scan", str(out), "--db", str(workspace), "--json")
        assert result.exit_code == 1
        report = unwrap(result.output)
        assert report["clean"] is False
        assert {"column": "project", "kind": "a stored value", "values": 1} in report["hits"]
        assert set(report) == {"file", "clean", "values_checked", "literals", "patterns", "hits"}

    def test_without_a_database_only_the_shapes_and_this_computer_are_checked(self, tmp_path):
        path = tmp_path / "foreign.parquet"
        with duckdb.connect() as con:
            con.execute(
                f"COPY (SELECT 'fine' AS editor, 'a@example.com' AS note) "
                f"TO '{path.as_posix()}' (FORMAT parquet)"
            )
        result = invoke("scan", str(path), "--db", str(tmp_path / "none.duckdb"))
        assert result.exit_code == 1, result.output
        assert "no database" in result.output
        assert "column note: 1 value(s) hold an email address" in result.output

    def test_a_clean_foreign_file_says_that_stored_names_were_not_checked(self, tmp_path):
        path = tmp_path / "foreign.json"
        path.write_text(json.dumps([{"editor": "vscode"}]), encoding="utf-8")
        result = invoke("scan", str(path), "--db", str(tmp_path / "none.duckdb"))
        assert result.exit_code == 0, result.output
        assert "clean:" in result.output
        assert "stored names were not checked" in result.output

    def test_the_clean_line_is_the_same_whatever_this_computers_names_are(
        self, workspace, tmp_path, monkeypatch
    ):
        """A Mac's host name has two forms and a short user name is not looked for: the line counts
        the stored names and says that the computer's were looked for, so it is the same on both."""
        out = tmp_path / "out.parquet"
        assert invoke("export", str(out), "--db", str(workspace)).exit_code == 0
        lines = []
        for user, host in [("tester", "testbox"), ("me", "Mac-1234.local")]:
            monkeypatch.setattr(scanner.getpass, "getuser", lambda user=user: user)
            monkeypatch.setattr(scanner.socket, "gethostname", lambda host=host: host)
            result = invoke("scan", str(out), "--db", str(workspace))
            assert result.exit_code == 0, result.output
            lines.append(result.output)
        assert lines[0] == lines[1]
        assert "stored names, this computer's user and host names and 9 patterns" in lines[0]

    def test_without_a_database_the_clean_line_names_only_this_computer(self, tmp_path):
        path = tmp_path / "foreign.json"
        path.write_text(json.dumps([{"editor": "vscode"}]), encoding="utf-8")
        result = invoke("scan", str(path), "--db", str(tmp_path / "none.duckdb"))
        assert "against this computer's user and host names and 9 patterns" in result.output
        assert "stored names," not in result.output

    def test_a_name_that_is_not_parquet_or_json(self, tmp_path):
        path = tmp_path / "x.csv"
        path.write_text("a,b\n", encoding="utf-8")
        result = invoke("scan", str(path))
        assert isinstance(result.exception, SystemExit)
        assert result.exit_code == 1
        assert result.output.startswith("error:")
        assert ".parquet or .json" in result.output

    def test_a_file_that_cannot_be_read_is_an_error_and_not_clean(self, tmp_path):
        path = tmp_path / "x.parquet"
        path.write_text("not parquet", encoding="utf-8")
        result = invoke("scan", str(path), "--db", str(tmp_path / "none.duckdb"))
        assert result.exit_code == 1
        assert result.output.startswith("error: cannot read")

    def test_a_missing_file_is_a_usage_error(self, tmp_path):
        assert invoke("scan", str(tmp_path / "missing.parquet")).exit_code == 2

    def test_with_two_subjects_the_database_needs_to_be_told_which(self, workspace, tmp_path):
        other = ["import", str(DAY), "--subject", "other", "--db", str(workspace)]
        assert runner.invoke(app, other).exit_code == 0
        out = tmp_path / "raw.parquet"
        assert (
            invoke(
                "export", str(out), "--db", str(workspace), "--raw", "--subject", "demo"
            ).exit_code
            == 0
        )
        result = invoke("scan", str(out), "--db", str(workspace))
        assert result.exit_code == 1
        assert "pass --subject" in result.output
        assert invoke("scan", str(out), "--db", str(workspace), "--subject", "demo").exit_code == 1


class TestWhatAnExportKeeps:
    """An export keeps `main` and the other default branches on purpose, so scanning a clean export
    against its own database must not call them leaks (found by the user guide's test: the scan
    looked for every stored branch, kept or not)."""

    def exported(self, tmp_path, branch, *options):
        db = leaky_database(tmp_path, branch=branch)  # the project name is the stored name here
        out = tmp_path / "out.parquet"
        assert invoke("export", str(out), "--db", str(db), *options).exit_code == 0
        return db, out

    @pytest.mark.parametrize("branch", ["main", "master", "develop", "dev", "trunk"])
    def test_a_default_branch_is_not_a_leak(self, tmp_path, branch):
        db, out = self.exported(tmp_path, branch)
        result = invoke("scan", str(out), "--db", str(db))
        assert result.exit_code == 0, result.output

    def test_a_branch_the_export_was_told_to_keep_is_named_to_the_scan_the_same_way(self, tmp_path):
        db, out = self.exported(tmp_path, "release", "--keep-branch", "release")
        told = invoke("scan", str(out), "--db", str(db), "--keep-branch", "release")
        assert told.exit_code == 0, told.output
        untold = invoke("scan", str(out), "--db", str(db))
        assert untold.exit_code == 1
        assert "column branch: 1 value(s) hold a stored value" in untold.output
        assert "release" not in untold.output

    def test_a_branch_that_is_not_kept_is_still_a_leak(self, tmp_path):
        db = leaky_database(tmp_path, branch="feature-acme")
        raw = tmp_path / "raw.parquet"
        assert invoke("export", str(raw), "--db", str(db), "--raw").exit_code == 0
        result = invoke("scan", str(raw), "--db", str(db))
        assert result.exit_code == 1
        assert "column branch: 1 value(s) hold a stored value" in result.output


class TestTheGate:
    def test_a_stored_name_in_a_kept_column_stops_the_export_and_leaves_no_file(self, tmp_path):
        db = leaky_database(tmp_path, editor="acme-billing-ide")
        out = tmp_path / "out.parquet"
        result = invoke("export", str(out), "--db", str(db))
        assert result.exit_code == 1, result.output
        assert result.output.startswith("error: the scan found")
        assert "column editor: 1 value(s) hold a stored value" in result.output
        assert "Nothing was written." in result.output
        assert "acme-billing" not in result.output
        assert not out.exists()
        assert not (tmp_path / "out.parquet.report.json").exists()

    @pytest.mark.parametrize(
        ("column", "value", "kind"),
        [
            ("ai_model", "alice@example.com", "an email address"),
            ("operating_system", "10.1.2.3", "an IPv4 address"),
            ("editor", "ide at /home/alice/x", "a home folder"),
            ("ai_subscription_plan", "https://x.example/p?token=abc", "a URL with a query string"),
        ],
    )
    def test_each_shape_stops_it(self, tmp_path, column, value, kind):
        db = leaky_database(tmp_path, **{column: value})
        out = tmp_path / "out.json"
        result = invoke("export", str(out), "--db", str(db))
        assert result.exit_code == 1, result.output
        assert f"column {column}: 1 value(s) hold {kind}" in result.output
        assert not out.exists()
        assert not (tmp_path / "out.json.report.json").exists()

    def test_a_raw_export_is_not_scanned(self, tmp_path):
        db = leaky_database(tmp_path, editor="acme-billing-ide")
        out = tmp_path / "raw.parquet"
        assert invoke("export", str(out), "--db", str(db), "--raw").exit_code == 0
        assert out.exists()

    def test_a_clean_export_says_so_in_its_report(self, workspace, tmp_path):
        out = tmp_path / "out.parquet"
        assert invoke("export", str(out), "--db", str(workspace)).exit_code == 0
        report = json.loads((tmp_path / "out.parquet.report.json").read_text(encoding="utf-8"))
        scan = report["scan"]
        assert scan["hits"] == 0
        assert scan["patterns"] == 9
        assert scan["literals"] > 0
        assert scan["values_checked"] >= 1

    def test_a_subject_label_equal_to_the_project_is_the_callers_choice(self, workspace, tmp_path):
        out = tmp_path / "out.parquet"
        result = invoke("export", str(out), "--db", str(workspace), "--subject-label", "demo")
        assert result.exit_code == 0, result.output
