"""Migration 0006: the stored rows that have a source row id get the key the importer computes now.

A database made before it holds export rows keyed without the id, so importing the same export
again would have inserted every row a second time. The migration re-keys them; a row with no id
keeps its key.
"""

import re
from importlib.resources import files

from factories import heartbeat
from heartline.store.insert import KEY_COLUMNS, BatchResult, _key_part, insert_batch

SQL = files("heartline.store").joinpath("migrations/0006_dedupe_key_row_id.sql").read_text("utf-8")


def keys(con):
    return con.execute("SELECT source_row_id, dedupe_key FROM heartbeats ORDER BY seq").fetchall()


def old_keys(con):
    """What a database from before the migration holds: the id is not in the key."""
    con.execute(
        "UPDATE heartbeats SET dedupe_key = md5('old' || coalesce(source_row_id, '')) "
        "WHERE source_row_id IS NOT NULL"
    )


def test_the_migration_lists_the_key_columns_in_order():
    listed = re.sub(r"\s+", " ", SQL)
    parts = ", ".join(_key_part(column) for column in KEY_COLUMNS)
    assert f"[ CAST(subject AS VARCHAR), {parts} ]" in listed


def test_it_gives_rows_with_an_id_the_key_the_importer_computes(migrated, import_id):
    rows = [
        heartbeat(time=1_700_000_000.0 + n, source_row_id=str(n), entity=f"/f{n}") for n in (7, 8)
    ]
    insert_batch(migrated, import_id, "me", rows)
    wanted = keys(migrated)
    old_keys(migrated)
    assert keys(migrated) != wanted
    migrated.execute(SQL)
    assert keys(migrated) == wanted


def test_it_leaves_rows_with_no_id_alone(migrated, import_id):
    insert_batch(migrated, import_id, "me", [heartbeat(entity="/a"), heartbeat(entity="/b")])
    wanted = keys(migrated)
    migrated.execute(SQL)
    assert keys(migrated) == wanted


def test_importing_an_export_again_after_it_inserts_nothing(migrated, import_id):
    rows = [heartbeat(source_row_id="41"), heartbeat(source_row_id="42")]
    insert_batch(migrated, import_id, "me", rows)
    old_keys(migrated)
    migrated.execute(SQL)
    assert insert_batch(migrated, import_id, "me", rows) == BatchResult(inserted=0, duplicate=2)


def test_the_database_it_runs_on_is_the_one_the_runner_migrates():
    from heartline.store.migrate import load_migrations

    assert [m.name for m in load_migrations()][-1] == "0006_dedupe_key_row_id.sql"
