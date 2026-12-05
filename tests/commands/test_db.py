import json
import re

import duckdb
import pytest
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app
from heartline.store.connect import connect
from heartline.store.migrate import load_migrations, migrate

runner = CliRunner()


@pytest.fixture
def db(tmp_path):
    return tmp_path / "test.duckdb"


VERSIONS = [migration.version for migration in load_migrations()]
LATEST = max(VERSIONS)


def run(*args, **kwargs):
    return runner.invoke(app, ["db", *args], **kwargs)


def test_init_creates_the_database(db):
    result = run("init", "--db", str(db))
    assert result.exit_code == 0, result.output
    assert f"applied migrations {VERSIONS}, schema version {LATEST}" in result.output
    assert db.exists()


def test_init_twice_is_idempotent(db):
    run("init", "--db", str(db))
    with connect(db) as con:
        con.execute("INSERT INTO imports (subject, source_format) VALUES ('kept', 'f')")
    result = run("init", "--db", str(db))
    assert result.exit_code == 0, result.output
    assert f"already up to date, schema version {LATEST}" in result.output
    with connect(db) as con:
        assert con.execute("SELECT subject FROM imports").fetchall() == [("kept",)]
        assert con.execute("SELECT count(*) FROM schema_version").fetchone() == (len(VERSIONS),)


def test_init_refuses_a_database_from_a_newer_heartline(db):
    run("init", "--db", str(db))
    with connect(db) as con:
        con.execute("INSERT INTO schema_version (version, name) VALUES (9, '0009_future.sql')")
    result = run("init", "--db", str(db))
    assert result.exit_code == 1
    assert "[9]" in result.output
    assert "Upgrade heartline" in result.output


def test_info_on_a_fresh_database(db):
    run("init", "--db", str(db))
    result = run("info", "--db", str(db))
    assert result.exit_code == 0, result.output
    assert f"duckdb:          {duckdb.__version__}" in result.output
    assert re.search(r"storage version: +v\d+\.\d+\.\d+\+", result.output)
    assert f"schema version:  {LATEST}" in result.output
    for table in ("heartbeats", "imports", "rejects"):
        assert f"{table}:{' ' * (16 - len(table))}0" in result.output


def test_info_as_json(db):
    run("init", "--db", str(db))
    with connect(db) as con:
        con.execute("INSERT INTO imports (subject, source_format) VALUES ('s', 'f')")
        assert con.execute("SELECT count(*) FROM imports").fetchone() == (1,)
    result = run("info", "--json", "--db", str(db))
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["database"] == str(db)
    assert report["duckdb_version"] == duckdb.__version__
    assert report["schema_version"] == LATEST
    assert re.fullmatch(r"v\d+\.\d+\.\d+\+", report["storage_version"])
    assert report["row_counts"] == {"heartbeats": 0, "imports": 1, "rejects": 0}


def test_info_counts_rows(db):
    run("init", "--db", str(db))
    with connect(db) as con:
        con.execute("INSERT INTO imports (subject, source_format) VALUES ('s', 'f')")
        con.execute("INSERT INTO rejects VALUES (1, 0, 'bad', NULL), (1, 1, 'worse', NULL)")
    result = run("info", "--db", str(db))
    assert "imports:         1" in result.output
    assert "rejects:         2" in result.output
    assert "heartbeats:      0" in result.output


def test_info_leaves_the_database_unchanged_and_readable_by_a_writer(db):
    run("init", "--db", str(db))
    run("info", "--db", str(db))
    with connect(db) as con:
        migrate(con)
        con.execute("INSERT INTO imports (subject, source_format) VALUES ('s', 'f')")


def test_info_on_a_missing_file_fails_without_creating_it(db):
    result = run("info", "--db", str(db))
    assert result.exit_code == 1
    assert "no database at" in result.output
    assert not db.exists()


def test_info_on_a_foreign_duckdb_file_fails(db):
    with connect(db) as con:
        con.execute("CREATE TABLE unrelated (a INTEGER)")
    result = run("info", "--db", str(db))
    assert result.exit_code == 1
    assert "not a heartline database" in result.output


def test_db_comes_from_the_environment(db):
    result = run("init", env={"HEARTLINE_DB": str(db)})
    assert result.exit_code == 0, result.output
    assert db.exists()


def test_db_option_beats_the_environment(tmp_path):
    from_env, from_option = tmp_path / "env.duckdb", tmp_path / "option.duckdb"
    run("init", "--db", str(from_option), env={"HEARTLINE_DB": str(from_env)})
    assert from_option.exists()
    assert not from_env.exists()


def test_db_defaults_to_heartline_duckdb_in_the_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("HEARTLINE_DB", raising=False)
    result = run("init")
    assert result.exit_code == 0, result.output
    assert (tmp_path / "heartline.duckdb").exists()


def test_info_sees_heartbeats_inserted_by_the_store(db):
    run("init", "--db", str(db))
    beat = heartbeat()
    with connect(db) as con:
        con.execute(
            "INSERT INTO heartbeats (subject, import_id, dedupe_key, source_format, time) "
            "VALUES ('s', 1, 'k', ?, ?)",
            [beat.source_format, beat.time],
        )
    assert "heartbeats:      1" in run("info", "--db", str(db)).output


def store_subjects(db, names):
    """A database with one heartbeat for each of `names`."""
    run("init", "--db", str(db))
    beat = heartbeat()
    with connect(db) as con:
        for number, name in enumerate(names):
            con.execute(
                "INSERT INTO heartbeats (subject, import_id, dedupe_key, source_format, time) "
                "VALUES (?, 1, ?, ?, ?)",
                [name, f"k{number}", beat.source_format, beat.time],
            )


class TestSubjects:
    def test_a_fresh_database_has_none(self, db):
        run("init", "--db", str(db))
        assert "subjects:        0\n" in run("info", "--db", str(db)).output
        assert json.loads(run("info", "--json", "--db", str(db)).output)["subjects"] == []

    def test_they_are_counted_and_named_in_name_order(self, db):
        store_subjects(db, ["human", "auto"])
        assert "subjects:        2: auto, human\n" in run("info", "--db", str(db)).output

    def test_ten_are_named_and_the_rest_counted(self, db):
        names = [f"s{number:02d}" for number in range(12)]
        store_subjects(db, names)
        shown = ", ".join(names[:10])
        assert f"subjects:        12: {shown} and 2 more\n" in run("info", "--db", str(db)).output

    def test_json_has_every_subject(self, db):
        names = [f"s{number:02d}" for number in range(12)]
        store_subjects(db, names)
        assert json.loads(run("info", "--json", "--db", str(db)).output)["subjects"] == names

    def test_a_name_with_a_control_character_is_shown_as_text(self, db):
        store_subjects(db, ["\x1b[2J"])
        output = run("info", "--db", str(db)).output
        assert "\x1b" not in output
        assert r"subjects:        1: \x1b[2J" in output
