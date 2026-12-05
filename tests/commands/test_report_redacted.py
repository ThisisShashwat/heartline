"""`heartline report --redact` through the CLI (T072).

The subject is `alice-smith` of tests/report/named.py, in a database with a salt. What the command
adds to the library's `redacted_report` (tested in tests/report/test_redact.py) is what is held
here: the files it writes and what is in them, the options that only a redacted report has, and
that a salt that is missing or a name found leaves nothing behind.

The property that makes a redacted report safe to send is checked at the command level too: someone
who is given only the export and imports it makes, with a plain `report`, the same two files, less
the notice at the top that says what each one is.
"""

import json
import re
from contextlib import closing

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.privacy import scan as scanner
from heartline.privacy.salt import default_salt_file, read_salt, salt_id
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from report.named import REAL_NAMES, SUBJECT, plant, stored_rows

runner = CliRunner(env={"COLUMNS": "200"})
BANNER_PARAGRAPH = re.compile(r"(?m)^> \*\*.*\n\n")
BANNER_NOTE = re.compile(r'<p class="banner" role="note">.*?</p>')


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("redacted") / "alice.duckdb"
    with closing(connect(path)) as con:
        migrate(con)
        import_id = create_import(con, SUBJECT, "hackatime-export")
        insert_batch(con, import_id, SUBJECT, stored_rows())
    result = runner.invoke(app, ["privacy", "init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def report(db, *args):
    return runner.invoke(app, ["report", *args, "--db", str(db)])


def written(folder):
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.iterdir())}


def test_it_writes_both_files_with_no_real_name_in_either_and_its_own_notice(db, tmp_path):
    result = report(db, "--redact", "--out", str(tmp_path))
    assert result.exit_code == 0, result.output
    files = written(tmp_path)
    assert list(files) == ["report.html", "report.md"]
    for text in files.values():
        assert [name for name in REAL_NAMES if name in text.lower()] == []
        assert "Redacted report." in text
        assert "Raw report" not in text
        assert salt_id(read_salt(default_salt_file(db))) in text
    assert files["report.md"].startswith("# Report for subject-")


def test_it_says_what_its_own_scan_checked_after_the_files(db, tmp_path):
    result = report(db, "--redact", "--out", str(tmp_path))
    lines = result.output.replace("\n", "").split("wrote ")
    assert "leak scan: clean, " in lines[-1]
    assert " strings against " in lines[-1]


def test_the_scan_line_is_the_same_whatever_this_computers_names_are(db, tmp_path, monkeypatch):
    """A Mac's host name has two forms (`Mac-1.local`, `Mac-1`) and a user name may be too short to
    look for: the line says that this computer's names were looked for and counts the stored ones,
    so that the guide's example is the output on every machine (it was not, on a GitHub macOS
    runner)."""
    lines = []
    for user, host in [("tester", "testbox"), ("me", "Mac-1234.local")]:
        monkeypatch.setattr(scanner.getpass, "getuser", lambda user=user: user)
        monkeypatch.setattr(scanner.socket, "gethostname", lambda host=host: host)
        folder = tmp_path / user
        folder.mkdir()
        result = report(db, "--redact", "--out", str(folder))
        assert result.exit_code == 0, result.output
        lines.append(result.output.replace("\n", "").split("leak scan: ")[-1])
    assert lines[0] == lines[1]
    assert "stored names, this computer's user and host names and 9 patterns" in lines[0]


def test_someone_given_only_the_export_makes_the_same_report_less_its_notice(db, tmp_path):
    mine, theirs = tmp_path / "mine", tmp_path / "theirs"
    mine.mkdir()
    theirs.mkdir()
    assert report(db, "--redact", "--out", str(mine)).exit_code == 0
    shared = tmp_path / "shared.parquet"
    exported = runner.invoke(app, ["privacy", "export", str(shared), "--db", str(db)])
    assert exported.exit_code == 0, exported.output
    subject = json.loads(shared.with_name("shared.parquet.report.json").read_text())["subject"]
    their_db = tmp_path / "theirs.duckdb"
    imported = runner.invoke(
        app, ["import", str(shared), "--subject", subject, "--db", str(their_db)]
    )
    assert imported.exit_code == 0, imported.output
    assert report(their_db, "--out", str(theirs)).exit_code == 0
    mine_files, their_files = written(mine), written(theirs)
    assert "Raw report" in their_files["report.md"]
    assert BANNER_PARAGRAPH.sub("", mine_files["report.md"]) == BANNER_PARAGRAPH.sub(
        "", their_files["report.md"]
    )
    assert BANNER_NOTE.sub("", mine_files["report.html"]) == BANNER_NOTE.sub(
        "", their_files["report.html"]
    )


def test_json_prints_the_redacted_report_and_nothing_else(db):
    result = report(db, "--redact", "--json")
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["subject"].startswith("subject-")
    assert [name for name in REAL_NAMES if name in result.output.lower()] == []


def test_a_project_is_named_by_its_real_name_and_printed_by_its_pseudonym(db):
    result = report(db, "--redact", "--json", "--project", "tiny-one")
    data = json.loads(result.output)
    (named,) = data["projects"]["named"]
    assert named.startswith("proj-")
    assert data["projects"]["unmatched"] == []
    assert "tiny-one" not in result.output


def test_the_options_of_a_redacted_report_reach_the_notice_and_never_a_number_of_weeks(
    db, tmp_path
):
    args = ["--redact", "--shift-weeks", "6", "--whole-seconds", "--subject-label", "reviewer-one"]
    args += ["--keep-branch", "release", "--out", str(tmp_path), "--format", "md"]
    assert report(db, *args).exit_code == 0
    text = written(tmp_path)["report.md"]
    assert text.startswith("# Report for reviewer-one\n\n> **Redacted report.**")
    assert "Branches kept as they are: dev, develop, main, master, release, trunk." in text
    assert "The subject is a label its author chose." in text
    assert "Every time was moved by whole weeks: the dates are not the real ones." in text
    assert "Every time was cut to a whole second." in text
    assert "6 week" not in text
    assert "42 days" not in text


@pytest.mark.parametrize(
    "option",
    [["--shift-weeks", "1"], ["--whole-seconds"], ["--keep-branch", "x"], ["--subject-label", "x"]],
)
def test_an_option_that_only_a_redacted_report_has_is_an_error_without_redact(db, tmp_path, option):
    result = report(db, *option, "--out", str(tmp_path))
    assert result.exit_code == 1
    assert f"error: {option[0]} apply to --redact, which was not given" in result.output
    assert list(tmp_path.iterdir()) == []


def test_no_salt_is_an_error_and_writes_nothing(db, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    result = report(db, "--redact", "--out", str(out), "--salt-file", str(tmp_path / "none.salt"))
    assert result.exit_code == 1
    assert "no salt at" in result.output
    assert list(out.iterdir()) == []


def test_a_name_found_in_the_report_is_an_error_and_writes_nothing(db, tmp_path, monkeypatch):
    plant(monkeypatch, "quoted secret-thing in a sentence")
    result = report(db, "--redact", "--out", str(tmp_path))
    assert result.exit_code == 1
    assert "error: the scan found what must not get out" in result.output
    assert "column detail: 1 value(s) hold a stored value" in result.output.replace("\n", " ")
    assert "secret-thing" not in result.output.replace("quoted secret-thing in", "")
    assert list(tmp_path.iterdir()) == []


def test_an_existing_file_stops_a_redacted_report_before_any_export_is_made(db, tmp_path):
    (tmp_path / "report.html").write_text("mine", encoding="utf-8")
    result = report(db, "--redact", "--out", str(tmp_path))
    assert result.exit_code == 1
    assert "exists; pass --overwrite" in result.output
    assert [p.name for p in tmp_path.iterdir()] == ["report.html"]


def test_without_redact_the_report_is_still_raw_with_its_banner(db, tmp_path):
    assert report(db, "--out", str(tmp_path), "--format", "md").exit_code == 0
    text = written(tmp_path)["report.md"]
    assert text.startswith(f"# Report for {SUBJECT}\n\n> **Raw report.**")
    assert "secret-thing" in text
