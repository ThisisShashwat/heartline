"""Files for the robustness tests of `import_file`, and what must hold after any import of them."""

import itertools
import json
from pathlib import Path

from heartline.ingest.runner import IMPORT_ERRORS, import_file
from ingest.exports import stored_export, stored_rows
from robustness.sources import FIXTURES, load

_subjects = itertools.count()


def synthetic_text() -> bytes:
    """The export fixture, labelled as generated data in its `export_info`."""
    document = load(FIXTURES / "hackatime-export" / "export.json")
    document["export_info"]["synthetic"] = {"profile": "human", "seed": 1}
    return json.dumps(document).encode()


def json_sources(folder: Path) -> dict[str, bytes]:
    """Every JSON format's small file, by the name of the format. The heartline export is made
    here, from stored rows, so that the file is one `privacy export` could have written."""
    sources = {
        "hackatime-export": FIXTURES / "hackatime-export" / "export.json",
        "hackatime-api": FIXTURES / "hackatime-api" / "listing.json",
        "wakatime-dump": FIXTURES / "wakatime-dump" / "dump.json",
        "wakatime-cli-json": FIXTURES / "wakatime-cli-json" / "heartbeats.json",
    }
    files = {name: path.read_bytes() for name, path in sources.items()}
    files["synthetic"] = synthetic_text()
    files["heartline-export"] = stored_export(folder, stored_rows(4), name="out.json").read_bytes()
    return files


def parquet_source(folder: Path) -> bytes:
    return stored_export(folder, stored_rows(4), name="out.parquet").read_bytes()


def fresh_subject() -> str:
    return f"s{next(_subjects)}"


def count(con, table: str, import_id: int) -> int:
    return con.execute(f"SELECT count(*) FROM {table} WHERE import_id = ?", [import_id]).fetchone()[
        0
    ]


def check_import(con, path: Path, batch_size: int = 2, format: str | None = None) -> str:
    """Import the file and check what has to be true however it ended, then say how it ended.

    It ended in a summary or in an error `import_file` documents. Whatever it did, every row it
    read is in the tables as the `imports` row says: inserted, duplicate or rejected, never lost
    and never counted twice, and an import that stopped part-way says so in its `meta`. A small
    `batch_size` makes a file that fails late keep the batches before the failure.
    """
    subject = fresh_subject()
    try:
        summary = import_file(con, path, subject, format=format, batch_size=batch_size)
    except IMPORT_ERRORS as error:
        ended = type(error).__name__
        rows = con.execute(
            "SELECT id, rows_read, rows_inserted, rows_duplicate, rows_rejected, meta "
            "FROM imports WHERE subject = ?",
            [subject],
        ).fetchall()
        for import_id, read, inserted, duplicate, rejected, meta in rows:
            assert read == inserted + duplicate + rejected
            assert count(con, "heartbeats", import_id) == inserted
            assert count(con, "rejects", import_id) == rejected
            assert json.loads(meta)["error"].startswith(ended)
        assert len(rows) <= 1
        return ended
    row = con.execute(
        "SELECT rows_read, rows_inserted, rows_duplicate, rows_rejected FROM imports WHERE id = ?",
        [summary.import_id],
    ).fetchone()
    assert row == (
        summary.rows_read,
        summary.inserted,
        summary.duplicate,
        summary.rejected,
    )
    assert summary.rows_read == summary.inserted + summary.duplicate + summary.rejected
    assert count(con, "heartbeats", summary.import_id) == summary.inserted
    assert count(con, "rejects", summary.import_id) == summary.rejected
    return "summary"
