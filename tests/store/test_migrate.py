import duckdb
import pytest

from heartline.store import migrate as migrate_module
from heartline.store.connect import connect
from heartline.store.migrate import (
    Migration,
    SchemaTooNew,
    applied_versions,
    current_version,
    has_schema_version,
    load_migrations,
    migrate,
)

TABLES = {"heartbeats", "imports", "rejects", "runs", "schema_version"}
ALL = [migration.version for migration in load_migrations()]


@pytest.fixture
def con(tmp_path):
    connection = connect(tmp_path / "test.duckdb")
    yield connection
    connection.close()


def table_names(con):
    rows = con.execute("SELECT table_name FROM information_schema.tables").fetchall()
    return {name for (name,) in rows}


def test_bundled_migrations_start_at_one_and_have_no_gaps():
    versions = [migration.version for migration in load_migrations()]
    assert versions == list(range(1, len(versions) + 1))


def test_migrate_creates_the_tables(con):
    assert migrate(con) == ALL
    assert table_names(con) == TABLES


def test_migrate_records_each_migration_once(con):
    migrate(con)
    assert applied_versions(con) == set(ALL)
    rows = con.execute("SELECT name FROM schema_version ORDER BY version").fetchall()
    names = [name for (name,) in rows]
    assert names == [migration.name for migration in load_migrations()]


def test_migrate_twice_applies_nothing_the_second_time(con):
    migrate(con)
    assert migrate(con) == []
    assert current_version(con) == max(ALL)


def test_migrate_survives_reopening_the_file(tmp_path):
    path = tmp_path / "reopen.duckdb"
    first = connect(path)
    migrate(first)
    first.close()
    second = connect(path)
    assert migrate(second) == []
    second.close()


def test_has_schema_version_is_false_before_migrate(con):
    assert not has_schema_version(con)
    migrate(con)
    assert has_schema_version(con)


def test_current_version_of_an_empty_history_is_zero(con):
    con.execute("CREATE TABLE schema_version (version INTEGER)")
    assert current_version(con) == 0


def test_sequences_start_at_one(con):
    migrate(con)
    assert con.execute("SELECT nextval('seq'), nextval('imports_id')").fetchone() == (1, 1)


def test_heartbeat_defaults_assign_seq_in_insert_order(con):
    migrate(con)
    con.execute("INSERT INTO imports (subject, source_format) VALUES ('s', 'f')")
    for time in (3.0, 1.0):
        con.execute(
            "INSERT INTO heartbeats (subject, import_id, dedupe_key, source_format, time) "
            "VALUES ('s', 1, 'k', 'f', ?)",
            [time],
        )
    assert con.execute("SELECT time FROM heartbeats ORDER BY seq").fetchall() == [(3.0,), (1.0,)]


def test_a_failing_migration_leaves_nothing_behind(con, monkeypatch):
    broken = [Migration(1, "0001_broken.sql", "CREATE TABLE half (a INTEGER); SELECT * FROM nope;")]
    monkeypatch.setattr(migrate_module, "load_migrations", lambda: broken)
    with pytest.raises(duckdb.CatalogException):
        migrate(con)
    assert table_names(con) == {"schema_version"}
    assert applied_versions(con) == set()


def test_a_later_migration_applies_on_top_of_an_earlier_one(con, monkeypatch):
    first = Migration(1, "0001_a.sql", "CREATE TABLE a (x INTEGER);")
    second = Migration(2, "0002_b.sql", "CREATE TABLE b (y INTEGER);")
    monkeypatch.setattr(migrate_module, "load_migrations", lambda: [first])
    assert migrate(con) == [1]
    monkeypatch.setattr(migrate_module, "load_migrations", lambda: [first, second])
    assert migrate(con) == [2]
    assert {"a", "b"} <= table_names(con)


def test_a_database_from_a_newer_heartline_is_refused(con, monkeypatch):
    only_first = [Migration(1, "0001_a.sql", "CREATE TABLE a (x INTEGER);")]
    monkeypatch.setattr(migrate_module, "load_migrations", lambda: only_first)
    migrate(con)
    con.execute("INSERT INTO schema_version (version, name) VALUES (7, '0007_future.sql')")
    with pytest.raises(SchemaTooNew, match=r"\[7\]"):
        migrate(con)
