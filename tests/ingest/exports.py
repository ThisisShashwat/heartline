"""Heartline's own export files for the tests of its reader and of the runner."""

from contextlib import closing
from pathlib import Path

import duckdb

from factories import heartbeat
from heartline.privacy.export import export_heartbeats
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

SALT = bytes(range(32))


def write_parquet(path: Path, select: str, *parameters) -> Path:
    with closing(duckdb.connect()) as con:
        con.execute(f"COPY ({select}) TO '{path.as_posix()}' (FORMAT PARQUET)", list(parameters))
    return path


def stored_rows(count: int = 4):
    """Heartbeats at times that are not whole seconds, with a list, a NULL and a prompt in them."""
    return [
        heartbeat(
            time=1704116694.123456 + 61 * n,
            entity=f"/src/f{n}.py",
            project="alpha",
            category="ai coding" if n % 2 else "coding",
            dependencies=["x", "y"] if n else None,
            ai_prompt_length=40 if n == 1 else None,
            is_write=bool(n % 2),
            source_row_id=str(n),
        )
        for n in range(count)
    ]


def stored_export(directory: Path, rows, redaction=None, name: str = "out.parquet") -> Path:
    """`privacy export` of `rows` stored under the subject `me`, as `directory/name`."""
    with closing(duckdb.connect()) as con:
        migrate(con)
        insert_batch(con, create_import(con, "me", "hackatime-export"), "me", rows)
        path = directory / name
        export_heartbeats(con, "me", path, redaction)
    return path
