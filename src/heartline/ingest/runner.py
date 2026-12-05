"""Import one file into the store (architecture.md section 3, docs/formats.md).

The file is opened by its first bytes, its format is detected or given, its rows are validated by
the format's reader and inserted in batches, and everything that was read is accounted for in an
`imports` row: every row read is inserted, a duplicate, or a reject.
"""

import gzip
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

import duckdb
import ijson

from heartline.ingest.container import ContainerError, open_dump
from heartline.ingest.detect import detect_format
from heartline.ingest.formats import (
    hackatime_api,
    hackatime_export,
    heartline_export,
    synthetic,
    wakatime_cli,
    wakatime_dump,
)
from heartline.ingest.rows import Rejected
from heartline.ingest.stream import iter_items
from heartline.model.heartbeat import Heartbeat
from heartline.model.time import normalize_time
from heartline.store.imports import create_import, finish_import, record_rejects, sha256_of_file
from heartline.store.insert import insert_batch

BATCH_SIZE = 50_000

READERS = {
    module.SOURCE_FORMAT: module
    for module in (
        hackatime_export,
        synthetic,
        hackatime_api,
        wakatime_dump,
        wakatime_cli,
        heartline_export,
    )
}


class UnknownFormat(ValueError):
    """The format is not one of `READERS`, or the file matches none of them."""


class OverlapError(ValueError):
    """Rows of another format already cover this file's time range, see `overlap`."""

    def __init__(self, subject: str, overlap: dict):
        super().__init__(_overlap_message(subject, overlap))
        self.overlap = overlap


# What `import_file` raises when the file or the request is wrong, as opposed to a bug. The
# commands turn these into a message and an exit code, anything else keeps its traceback.
# `zlib.error` is a deflate stream that does not decode, in a gzip file or in a zip member, and
# `UnicodeDecodeError` is a file that is not UTF-8 text (docs/robustness.md).
IMPORT_ERRORS = (
    UnknownFormat,
    OverlapError,
    ContainerError,
    heartline_export.ExportFileError,
    ijson.JSONError,
    EOFError,
    zipfile.BadZipFile,
    gzip.BadGzipFile,
    zlib.error,
    UnicodeDecodeError,
)


class ImportSummary(NamedTuple):
    import_id: int
    source_format: str
    inserted: int
    duplicate: int
    rejected: int
    time_range: tuple[float, float] | None  # of the rows this import inserted
    warnings: list[str]

    @property
    def rows_read(self) -> int:
        return self.inserted + self.duplicate + self.rejected


def import_file(
    con: duckdb.DuckDBPyConnection,
    path: str | Path,
    subject: str,
    format: str | None = None,
    allow_overlap: bool = False,
    user_agents: wakatime_dump.UserAgents | None = None,
    batch_size: int = BATCH_SIZE,
) -> ImportSummary:
    """Read the file at `path` into `subject`'s heartbeats and say what happened to every row.

    The same heartbeats arriving through two formats get different dedupe keys (the export has
    whole seconds), so rows of another format inside this file's time range are an `OverlapError`
    unless `allow_overlap` is given, and nothing is stored in that case. A file that fails
    part-way (truncated JSON, a bad gzip) keeps the batches that were complete, its `imports` row
    says how many rows those were and what went wrong in `meta.error`, and the error is raised.
    Importing the file again is safe, because duplicates are skipped.
    """
    path = Path(path)
    source_format = format or _detect(path)
    reader = _reader(source_format)
    warnings = _option_warnings(source_format, user_agents)
    meta = _file_meta(path, source_format)
    if overlap := _overlap(con, path, subject, source_format, reader):
        if not allow_overlap:
            raise OverlapError(subject, overlap)
        meta["overlap"] = overlap
        warnings.append(_overlap_message(subject, overlap))
    import_id = create_import(con, subject, source_format, path.name, sha256_of_file(path))
    counts = [0, 0, 0]  # inserted, duplicate, rejected
    try:
        with open_dump(path) as stream:
            results = _read(reader, stream, user_agents, path)
            for beats, rejects in _chunks(results, batch_size):
                result = insert_batch(con, import_id, subject, beats)
                record_rejects(con, import_id, [(r.index, r.reason, r.raw) for r in rejects])
                counts[0] += result.inserted
                counts[1] += result.duplicate
                counts[2] += len(rejects)
    except Exception as error:
        meta["error"] = f"{type(error).__name__}: {error}"
        finish_import(con, import_id, *counts, meta)
        raise
    finish_import(con, import_id, *counts, meta or None)
    warnings += _count_warnings(meta, sum(counts)) or _no_rows_warning(sum(counts))
    return ImportSummary(import_id, source_format, *counts, _time_range(con, import_id), warnings)


def _detect(path: Path) -> str:
    if heartline_export.is_parquet(path):
        return heartline_export.SOURCE_FORMAT
    with open_dump(path) as stream:
        found = detect_format(stream)
    if found is None:
        raise UnknownFormat(
            f"cannot tell the format of {path.name}, pass one of: {', '.join(sorted(READERS))}"
        )
    return found


def _reader(source_format: str):
    if source_format not in READERS:
        raise UnknownFormat(
            f"unknown format {source_format!r}, expected one of: {', '.join(sorted(READERS))}"
        )
    return READERS[source_format]


def _option_warnings(source_format: str, user_agents) -> list[str]:
    if user_agents is not None and source_format != wakatime_dump.SOURCE_FORMAT:
        return [f"the user agents file only applies to {wakatime_dump.SOURCE_FORMAT}, ignored"]
    return []


def _read(reader, stream, user_agents, path: Path) -> Iterator[Heartbeat | Rejected]:
    if reader is wakatime_dump:
        return reader.read(stream, user_agents)
    if reader is heartline_export and reader.is_parquet(path):
        return reader.read_parquet(path)  # a table and not a stream: DuckDB reads the file itself
    return reader.read(stream)


def _chunks(
    results: Iterable[Heartbeat | Rejected], size: int
) -> Iterator[tuple[list[Heartbeat], list[Rejected]]]:
    """Groups of up to `size` heartbeats, each with the rejects met while collecting them."""
    beats: list[Heartbeat] = []
    rejects: list[Rejected] = []
    for result in results:
        (rejects if isinstance(result, Rejected) else beats).append(result)
        if len(beats) >= size or len(rejects) >= size:
            yield beats, rejects
            beats, rejects = [], []
    if beats or rejects:
        yield beats, rejects


def _file_meta(path: Path, source_format: str) -> dict:
    """What the file says about itself ahead of its rows, kept in `imports.meta`."""
    if source_format == heartline_export.SOURCE_FORMAT:
        return heartline_export.read_meta(path)
    with open_dump(path) as stream:
        if source_format == hackatime_api.SOURCE_FORMAT:
            return hackatime_api.read_header(stream)
        if source_format in (hackatime_export.SOURCE_FORMAT, synthetic.SOURCE_FORMAT):
            info = next(iter_items(stream, "export_info"), None)
            return {} if info is None else {"export_info": info}
    return {}


def _overlap(con, path: Path, subject: str, source_format: str, reader) -> dict | None:
    """Rows of the subject from another format inside the file's time range, or None.

    Another format means another kind of import, not another `source_format` on the row: the rows
    of a `heartline-export` keep the format they were read from, and must not count as another
    format's when the same export is imported again.

    The file is only scanned for its time range when the subject has rows of another format at
    all, so the first import of a subject never pays for it.
    """
    elsewhere = (
        "FROM heartbeats h JOIN imports i ON h.import_id = i.id "
        "WHERE h.subject = ? AND i.source_format <> ?"
    )
    if not con.execute(f"SELECT count(*) {elsewhere}", [subject, source_format]).fetchone()[0]:
        return None
    span = _file_time_range(path, reader)
    if span is None:
        return None
    rows, formats = con.execute(
        f"SELECT count(*), list(DISTINCT i.source_format) {elsewhere} AND h.time BETWEEN ? AND ?",
        [subject, source_format, *span],
    ).fetchone()
    return (
        {"rows": rows, "formats": sorted(formats), "start": span[0], "end": span[1]}
        if rows
        else None
    )


def _file_time_range(path: Path, reader) -> tuple[float, float] | None:
    """Earliest and latest time among the rows of the file that have a readable one."""
    if reader is heartline_export and reader.is_parquet(path):
        return reader.parquet_time_range(path)
    times = []
    with open_dump(path) as stream:
        for raw in iter_items(stream, reader.PREFIX):
            if (seconds := _time_of(raw)) is not None:
                times.append(seconds)
    return (min(times), max(times)) if times else None


def _time_of(raw: object) -> float | None:
    try:
        return normalize_time(raw.get("time")) if isinstance(raw, dict) else None
    except ValueError:
        return None


def _overlap_message(subject: str, overlap: dict) -> str:
    return (
        f"{overlap['rows']} rows of subject {subject!r} from {', '.join(overlap['formats'])} "
        f"fall inside this file's time range ({overlap['start']:.0f} to {overlap['end']:.0f}), "
        "so the same heartbeats may now be stored twice under different keys"
    )


def _count_warnings(meta: dict, rows_read: int) -> list[str]:
    """A hackatime export says how many heartbeats it holds, and so does the report beside a
    heartline export. Either should be the rows read."""
    info = meta.get("export_info")
    expected = info.get("total_heartbeats") if isinstance(info, dict) else None
    if isinstance(expected, int) and not isinstance(expected, bool) and expected != rows_read:
        return [f"export_info says {expected} heartbeats but the file has {rows_read} rows"]
    report = meta.get("export_report")
    expected = report.get("rows") if isinstance(report, dict) else None
    if isinstance(expected, int) and not isinstance(expected, bool) and expected != rows_read:
        return [f"the export's report says {expected} heartbeats but the file has {rows_read} rows"]
    return []


def _no_rows_warning(rows_read: int) -> list[str]:
    """A file with no row at all is usually an export of a range with nothing in it, or a `--format`
    the file is not in, and its summary is otherwise a row of zeros that says `Imported`."""
    return [] if rows_read else ["the file holds no heartbeats"]


def _time_range(con: duckdb.DuckDBPyConnection, import_id: int) -> tuple[float, float] | None:
    # `fetchall` and not `fetchone`: a result that is not read to its end blocks the next
    # relation query on this connection, and this is the last query of an import.
    ((low, high),) = con.execute(
        "SELECT min(time), max(time) FROM heartbeats WHERE import_id = ?", [import_id]
    ).fetchall()
    return None if low is None else (low, high)
