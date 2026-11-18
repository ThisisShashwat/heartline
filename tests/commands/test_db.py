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
