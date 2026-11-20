"""Heartbeats as heartline writes them: the `.json` and `.parquet` of `heartline privacy export`.

A `.json` file is a top-level array of objects and a `.parquet` file is a table, both with
heartline's own column names (docs/formats.md). The rows are read back as the heartbeats they were:

- The file says which format each row was read from, in `source_format`, and the row keeps it.
  Flags and features look at the source (`whole_second_times` asks whether a source writes
  fractions), so a row must not become `heartline-export` when it was a Hackatime row. Only the
  import is `heartline-export`.
- `seq`, `import_id`, `subject` and `dedupe_key` are the store's. The importer chooses the subject
  and the store assigns the rest, so the file's values are dropped.
- `source_row_id` is read when the file has it (a `--raw` export does, a redacted one does not).
- A column that is not a heartbeat column is a reject by name, as in every other format.

The report beside an export (`out.parquet.report.json`) is kept in `imports.meta` when it is there,
without its per-column detail, and a file made by `features export` is refused.
"""

import json
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import BinaryIO

import duckdb

from heartline.ingest.rows import Rejected, map_row
from heartline.ingest.stream import iter_items
from heartline.model.heartbeat import Heartbeat

SOURCE_FORMAT = "heartline-export"
PREFIX = "item"
PARQUET_MAGIC = b"PAR1"
REPORT_SUFFIX = ".report.json"  # privacy/export.py REPORT_SUFFIX, which ingest may not import
FETCH_ROWS = 10_000

STORE_COLUMNS = frozenset({"seq", "import_id", "subject", "dedupe_key"})
IGNORED = STORE_COLUMNS | {"source_format"}
ACCEPTED = frozenset(Heartbeat.model_fields) | STORE_COLUMNS
REQUIRED = ("time", "source_format")
REPORT_KEYS = (
    "heartline_version",
    "redacted",
    "kind",
    "format",
    "rows",
    "subject",
    "salt_id",
    "options",
)


class ExportFileError(ValueError):
    """The file is not a heartbeat export of heartline, or cannot be read as one."""


def read(stream: BinaryIO) -> Iterator[Heartbeat | Rejected]:
    """Yield a `Heartbeat` or a `Rejected` for each element of the JSON array, in order."""
    for index, raw in enumerate(iter_items(stream, PREFIX)):
        yield parse_row(index, raw)


def parse_row(index: int, raw: object) -> Heartbeat | Rejected:
    if not isinstance(raw, dict):
        return Rejected(index, "row is not a JSON object", raw)
    original = raw.get("source_format")
    if not isinstance(original, str) or not original:
        reason = "source_format: an export names the format each row was read from"
        return Rejected(index, reason, raw)
    return map_row(index, raw, original, ACCEPTED, ignored=IGNORED)


def is_parquet(path: Path) -> bool:
    with open(path, "rb") as file:
        return file.read(len(PARQUET_MAGIC)) == PARQUET_MAGIC


def read_parquet(path: Path) -> Iterator[Heartbeat | Rejected]:
    """Yield a `Heartbeat` or a `Rejected` for each row of the Parquet file, in file order.

    Raises ExportFileError when the file is not Parquet or lacks a column every export has. A
    NULL is a missing value, as in the JSON.
    """
    with closing(duckdb.connect()) as con:
        cursor = _open(con, path)
        names = [column[0] for column in cursor.description]
        _check_columns(path, names)
        index = 0
        while rows := cursor.fetchmany(FETCH_ROWS):
            for row in rows:
                raw = {name: _plain(value) for name, value in zip(names, row, strict=True)}
                yield parse_row(index, raw)
                index += 1


def parquet_time_range(path: Path) -> tuple[float, float] | None:
    """Earliest and latest `time` of the Parquet file, None when no row has one."""
    with closing(duckdb.connect()) as con:
        try:
            ((low, high),) = con.execute(
                "SELECT min(time), max(time) FROM read_parquet(?)", [path.as_posix()]
            ).fetchall()
        except duckdb.Error as error:
            raise ExportFileError(_unreadable(path, error)) from None
    return None if low is None else (low, high)


def read_meta(path: Path) -> dict:
    """What `imports.meta` keeps of the report beside the file, `{}` when there is none.

    Raises ExportFileError for a report of something other than heartbeats (a feature export).
    A report that cannot be read is no reason to refuse the file: it is noted in the meta.
    """
    report = path.with_name(path.name + REPORT_SUFFIX)
    if not report.is_file():
        return {}
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:  # the last: nested very deep
        return {"export_report_error": f"{report.name}: {error}"}
    if not isinstance(data, dict):
        return {"export_report_error": f"{report.name} is not a JSON object"}
    if data.get("kind", "heartbeats") != "heartbeats":
        raise ExportFileError(
            f"{path.name} is a {data['kind']} export, not heartbeats: heartline imports the "
            "files of `privacy export`"
        )
    return {"export_report": {key: data[key] for key in REPORT_KEYS if key in data}}


def _open(con: duckdb.DuckDBPyConnection, path: Path) -> duckdb.DuckDBPyConnection:
    try:
        return con.execute("SELECT * FROM read_parquet(?)", [path.as_posix()])
    except duckdb.Error as error:
        raise ExportFileError(_unreadable(path, error)) from None


def _check_columns(path: Path, names: list[str]) -> None:
    missing = [column for column in REQUIRED if column not in names]
    if missing:
        raise ExportFileError(
            f"{path.name} is a Parquet file but not a heartbeat export of heartline: "
            f"it has no column {', '.join(missing)}"
        )


def _unreadable(path: Path, error: duckdb.Error) -> str:
    return f"{path.name} cannot be read as Parquet: {str(error).splitlines()[0]}"


def _plain(value: object) -> object:
    """A value as JSON would carry it, so that a reject's raw row can be stored. Anything a
    heartbeat column cannot hold (a timestamp, a decimal) becomes its text and is then rejected by
    the model with the reason."""
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return str(value)
