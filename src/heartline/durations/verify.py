"""Check the Hackatime engine against the server's own total in a listing or an export (7.3).

`GET /api/v1/my/heartbeats` returns `{start_time, end_time, total_seconds, heartbeats}`, where
`total_seconds` is the server's `duration_seconds` over the same heartbeats. So a listing is an
oracle: import it, run the engine over its window, and the two must agree. heartline never calls the
API. The user fetches the listing, and nothing leaves the machine.

A Hackatime export is an oracle too: `export_info.total_duration_seconds` is `duration_seconds` over
exactly the exported rows (`heartbeat_export_job.rb`). But the rows' `time` is `Time.at(t).iso8601`,
whole seconds, where the server summed the full times, so the two can differ by a bounded amount.
`truncation_bound` states it.
"""

import json
import math
from pathlib import Path
from typing import NamedTuple

import duckdb

from heartline.durations.base import EngineParams, timeout_of
from heartline.durations.registry import get_engine
from heartline.durations.report import Total, build_report, subject_relation
from heartline.ingest.runner import ImportSummary, import_file
from heartline.model.time import InvalidTime, normalize_time
from heartline.store import queries
from heartline.store.migrate import migrate

SUBJECT = "verify"
ENGINE = "hackatime"
LISTING = "hackatime-api"
EXPORT = "hackatime-export"
DELETED = "deleted on the server"  # the start of the reject reason for a soft-deleted row


class Verification(NamedTuple):
    server_s: int  # the server's whole-second total: `total_seconds`, or `total_duration_seconds`
    computed_s: float  # the engine's float total over the window
    computed_whole_s: int  # the same as a server would report it
    window: tuple[float, float] | None  # a listing's, both ends included. None for an export
    heartbeats: int  # rows the engine saw
    deleted: int  # rows the server had soft-deleted. It does not count them either
    rejected: int  # rows rejected for any other reason, so missing from the computed total
    fidelity: str  # of the engine, so a mismatch is read with its trust level in mind
    timeout_s: float
    kind: str = LISTING  # LISTING or EXPORT
    tolerance_s: int = 0  # whole seconds the totals may differ by without it being a mismatch
    warnings: tuple[str, ...] = ()  # from the import, such as an export that is missing rows

    @property
    def difference_s(self) -> int:
        """Whole seconds heartline computed minus whole seconds the server reported."""
        return self.computed_whole_s - self.server_s

    @property
    def exact(self) -> bool:
        return self.difference_s == 0

    @property
    def matches(self) -> bool:
        return abs(self.difference_s) <= self.tolerance_s


def verify_listing(path: str | Path, timeout_s: float | None = None) -> Verification:
    """Raises ValueError when the file is not a listing heartline can check."""
    return _verify(path, timeout_s, LISTING)


def verify_export(path: str | Path, timeout_s: float | None = None) -> Verification:
    """Raises ValueError when the file is not an export heartline can check."""
    return _verify(path, timeout_s, EXPORT)


def verify_file(path: str | Path, timeout_s: float | None = None) -> Verification:
    """A listing or an export, told apart by its first keys. Raises ValueError for any other."""
    return _verify(path, timeout_s, None)


def _verify(path: str | Path, timeout_s: float | None, format: str | None) -> Verification:
    con = duckdb.connect()  # in memory: nothing is written anywhere
    try:
        migrate(con)
        summary = import_file(con, path, SUBJECT, format=format)
        if summary.source_format == LISTING:
            return _check_listing(con, summary, timeout_s)
        if summary.source_format == EXPORT:
            return _check_export(con, summary, timeout_s)
        raise ValueError(
            f"not a Hackatime listing or export (it looks like {summary.source_format}): "
            "only those carry the server's own total"
        )
    finally:
        con.close()


def _check_listing(
    con: duckdb.DuckDBPyConnection, summary: ImportSummary, timeout_s: float | None
) -> Verification:
    meta = _header(con, summary.import_id)
    start, end = (_instant(meta, key) for key in ("start_time", "end_time"))
    window = (start, math.nextafter(end, math.inf))  # the server selects `time <= end`
    total, fidelity, timeout = _computed(con, EngineParams(timeout_s, window=window))
    deleted = _rejects(con, summary.import_id, deleted=True)
    return Verification(
        server_s=_whole(meta["total_seconds"], "total_seconds"),
        computed_s=total.credited_s,
        computed_whole_s=total.server_s,
        window=(start, end),
        heartbeats=total.heartbeats,
        deleted=deleted,
        rejected=summary.rejected - deleted,
        fidelity=fidelity,
        timeout_s=timeout,
        warnings=tuple(summary.warnings),
    )


def _check_export(
    con: duckdb.DuckDBPyConnection, summary: ImportSummary, timeout_s: float | None
) -> Verification:
    """The engine over every row of the file against `export_info.total_duration_seconds`.

    There is no window: the server computed the total over exactly the rows it wrote.
    """
    info = _export_info(con, summary.import_id)
    params = EngineParams(timeout_s)
    total, fidelity, timeout = _computed(con, params)
    return Verification(
        server_s=_whole(info["total_duration_seconds"], "total_duration_seconds"),
        computed_s=total.credited_s,
        computed_whole_s=total.server_s,
        window=None,
        heartbeats=total.heartbeats,
        deleted=0,
        rejected=summary.rejected,
        fidelity=fidelity,
        timeout_s=timeout,
        kind=EXPORT,
        tolerance_s=truncation_bound(con, params) if total.heartbeats else 0,
        warnings=tuple(summary.warnings),
    )


def truncation_bound(con: duckdb.DuckDBPyConnection, params: EngineParams) -> int:
    """How far the whole-second total of an export can be from the server's, in whole seconds.

    Each exported time is the true time cut down to a whole second (`t - f` for a fraction `f`
    below 1). A gap that is not capped changes by `f_before - f_after`, so along a run of such
    gaps the changes cancel and leave less than 1 s, whatever the run's length. A gap that is
    capped on one side only changes by less than that, and one capped on both changes by nothing.
    So every maximal run of uncapped gaps, with the capped gap that ends it, adds less than 1 s,
    and the float totals differ by less than `c + 1` where `c` is the number of gaps capped on
    either side. A gap longer than the timeout in the true times is longer than the timeout minus
    1 s in the exported ones, so `c` is at most the number of exported gaps above that, which is
    what is counted here. Both totals are then rounded to whole seconds. The rounded numbers differ
    by less than `c + 2` and by a whole number, so by at most `c + 1`, which is returned.
    tests/durations/test_verify.py checks the bound on generated times.
    """
    engine = get_engine(ENGINE)
    timeout = timeout_of(engine, params)
    with subject_relation(con, SUBJECT) as relation:
        credits = engine.credits(con, relation, params)
        near_cap = credits.filter(f"gap_s > {timeout - 1.0!r}").count("seq").fetchall()[0][0]
    return near_cap + 1


def _computed(con: duckdb.DuckDBPyConnection, params: EngineParams) -> tuple[Total, str, float]:
    """The engine's total, its label and timeout. A listing with no usable heartbeat totals 0."""
    if not queries.subjects(con):
        engine = get_engine(ENGINE)
        return Total(0, 0.0, 0.0), engine.fidelity, timeout_of(engine, params)
    report = build_report(con, SUBJECT, ENGINE, params)
    return report.total, report.fidelity, report.timeout_s


def _header(con: duckdb.DuckDBPyConnection, import_id: int) -> dict:
    (meta,) = con.execute("SELECT meta FROM imports WHERE id = ?", [import_id]).fetchone()
    header = json.loads(meta) if meta else {}
    missing = [key for key in ("start_time", "end_time", "total_seconds") if key not in header]
    if missing:
        raise ValueError(f"not a Hackatime listing: no {', '.join(missing)} before the heartbeats")
    return header


def _export_info(con: duckdb.DuckDBPyConnection, import_id: int) -> dict:
    (meta,) = con.execute("SELECT meta FROM imports WHERE id = ?", [import_id]).fetchone()
    info = (json.loads(meta) if meta else {}).get("export_info")
    if not isinstance(info, dict) or "total_duration_seconds" not in info:
        raise ValueError("not a Hackatime export: export_info has no total_duration_seconds")
    return info


def _instant(header: dict, key: str) -> float:
    try:
        return normalize_time(header[key])
    except InvalidTime as error:
        raise ValueError(f"the listing's {key} is not a time: {error}") from None


def _whole(total: object, name: str) -> int:
    if isinstance(total, bool) or not isinstance(total, int | float) or total != int(total):
        raise ValueError(f"{name} is not a whole number of seconds: {total!r}")
    return int(total)


def _rejects(con: duckdb.DuckDBPyConnection, import_id: int, deleted: bool) -> int:
    comparison = "LIKE" if deleted else "NOT LIKE"
    sql = f"SELECT count(*) FROM rejects WHERE import_id = ? AND error {comparison} ?"
    return con.execute(sql, [import_id, f"{DELETED}%"]).fetchone()[0]
