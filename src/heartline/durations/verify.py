"""Check the Hackatime engine against the server's own total in an API listing (section 7.3).

`GET /api/v1/my/heartbeats` returns `{start_time, end_time, total_seconds, heartbeats}`, where
`total_seconds` is the server's `duration_seconds` over the same heartbeats. So a listing is an
oracle: import it, run the engine over its window, and the two must agree. heartline never calls the
API. The user fetches the listing, and nothing leaves the machine.
"""

import json
import math
from pathlib import Path
from typing import NamedTuple

import duckdb

from heartline.durations.base import EngineParams, timeout_of
from heartline.durations.registry import get_engine
from heartline.durations.report import Total, build_report
from heartline.ingest.runner import import_file
from heartline.model.time import InvalidTime, normalize_time
from heartline.store import queries
from heartline.store.migrate import migrate

SUBJECT = "verify"
ENGINE = "hackatime"
DELETED = "deleted on the server"  # the start of the reject reason for a soft-deleted row


class Verification(NamedTuple):
    server_s: int  # `total_seconds` as the server wrote it
    computed_s: float  # the engine's float total over the window
    computed_whole_s: int  # the same as a server would report it
    window: tuple[float, float]  # start and end, both included, as the server selects them
    heartbeats: int  # rows the engine saw
    deleted: int  # rows the server had soft-deleted. It does not count them either
    rejected: int  # rows rejected for any other reason, so missing from the computed total
    fidelity: str  # of the engine, so a mismatch is read with its trust level in mind
    timeout_s: float

    @property
    def difference_s(self) -> int:
        """Whole seconds heartline computed minus whole seconds the server reported."""
        return self.computed_whole_s - self.server_s

    @property
    def matches(self) -> bool:
        return self.difference_s == 0


def verify_listing(path: str | Path, timeout_s: float | None = None) -> Verification:
    """Raises ValueError when the file is not a listing heartline can check."""
    con = duckdb.connect()  # in memory: nothing is written anywhere
    try:
        migrate(con)
        return _verify(con, path, timeout_s)
    finally:
        con.close()


def _verify(con: duckdb.DuckDBPyConnection, path: str | Path, timeout_s: float | None):
    summary = import_file(con, path, SUBJECT, format="hackatime-api")
    meta = _header(con, summary.import_id)
    start, end = (_instant(meta, key) for key in ("start_time", "end_time"))
    window = (start, math.nextafter(end, math.inf))  # the server selects `time <= end`
    total, fidelity, timeout = _computed(con, EngineParams(timeout_s, window=window))
    deleted = _rejects(con, summary.import_id, deleted=True)
    return Verification(
        server_s=_whole(meta["total_seconds"]),
        computed_s=total.credited_s,
        computed_whole_s=total.server_s,
        window=(start, end),
        heartbeats=total.heartbeats,
        deleted=deleted,
        rejected=summary.rejected - deleted,
        fidelity=fidelity,
        timeout_s=timeout,
    )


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


def _instant(header: dict, key: str) -> float:
    try:
        return normalize_time(header[key])
    except InvalidTime as error:
        raise ValueError(f"the listing's {key} is not a time: {error}") from None


def _whole(total: object) -> int:
    if isinstance(total, bool) or not isinstance(total, int | float) or total != int(total):
        raise ValueError(f"total_seconds is not a whole number of seconds: {total!r}")
    return int(total)


def _rejects(con: duckdb.DuckDBPyConnection, import_id: int, deleted: bool) -> int:
    comparison = "LIKE" if deleted else "NOT LIKE"
    sql = f"SELECT count(*) FROM rejects WHERE import_id = ? AND error {comparison} ?"
    return con.execute(sql, [import_id, f"{DELETED}%"]).fetchone()[0]
