"""The 10 million row pass: every stage that reads a subject, on three shapes of data (T075).

Run with `uv run pytest -m slow -s tests/benchmarks/test_pass_10m.py`. The database is built inside
DuckDB from `range()` (`shapes.py`) in `data/bench/`, which git ignores, and is built again only
when the shape or the row count changes. Each stage runs three times (once when the first run takes
over a minute) and its time, the process's memory while it ran and the size of the database file are
printed and appended to `data/bench/results.jsonl`.

These tests assert only that a stage finishes. The numbers are the product; they are copied into
architecture.md section 5 by hand, with the machine they were taken on.

- `HEARTLINE_BENCH_PASS_ROWS`: rows per shape (10,000,000; 200,000 is a quick check)
- `HEARTLINE_BENCH_SHAPES`: comma separated, from `human`, `autonomous`, `prompted` (all)
- `HEARTLINE_BENCH_RUNS`: runs per stage (3)
- `HEARTLINE_BENCH_DIR`: where the database and the results go (`data/bench` in the repository)
- `HEARTLINE_BENCH_MEMORY`: DuckDB's memory limit ('6GB'), so that the pass cannot take the machine
- `HEARTLINE_BENCH_TEMP`: the most DuckDB may spill to temporary files ('5GB'); without it a
  stage that runs out of memory fills the drive (run 023's `feature_table` took 7.5 GiB)
"""

import os
from pathlib import Path
from time import perf_counter

import pytest
from fastapi.testclient import TestClient

from benchmarks.measure import disk_free_gb, record, run_stage
from benchmarks.shapes import BASE, CHUNK, SHAPES, SUBJECT, insert_sql
from heartline.durations import report as durations
from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.features.assemble import chunked_feature_table
from heartline.features.groups import all_features
from heartline.flags.evaluate import build_flag_report
from heartline.flags.rules import all_flags
from heartline.privacy.export import Redaction, export_heartbeats
from heartline.report.build import build_report
from heartline.sessions import breakdown, gaps, metrics, sessionize
from heartline.store.connect import connect
from heartline.store.imports import create_import, finish_import
from heartline.store.migrate import migrate
from heartline.web.app import create_app

pytestmark = pytest.mark.slow

ROWS = int(os.environ.get("HEARTLINE_BENCH_PASS_ROWS", 10_000_000))
RUNS = int(os.environ.get("HEARTLINE_BENCH_RUNS", 3))
MEMORY = os.environ.get("HEARTLINE_BENCH_MEMORY", "6GB")
TEMP = os.environ.get("HEARTLINE_BENCH_TEMP", "5GB")
HOME = Path(os.environ.get("HEARTLINE_BENCH_DIR", Path(__file__).parents[2] / "data" / "bench"))
SINK = HOME / "results.jsonl"
NAMES = os.environ.get("HEARTLINE_BENCH_SHAPES", ",".join(SHAPES)).split(",")
PARAMS = EngineParams()
SALT = bytes(range(32))
WINDOW_POINTS = 100_000  # the most the API sends as points


def tagged(shape: str) -> str:
    return f"{shape}:{ROWS}"


def limit(con) -> None:
    """Keep a stage inside the memory and the spill space this run allows."""
    con.execute(f"SET memory_limit = '{MEMORY}'")
    con.execute(f"SET max_temp_directory_size = '{TEMP}'")


def built(con, shape: str) -> bool:
    """Whether the database holds this shape at this size already."""
    found = con.execute(
        "SELECT rows_inserted FROM imports WHERE file_name = ?", [tagged(shape)]
    ).fetchall()
    return bool(found) and found[0][0] == ROWS


def build(path: Path, shape: str) -> float | None:
    """Build the shape's rows into the database file and return the seconds, or None when they
    are in it already."""
    with connect(path) as con:
        migrate(con)
        limit(con)
        if built(con, shape):
            return None
        for table in ("rejects", "heartbeats", "imports"):
            con.execute(f"DELETE FROM {table}")
        import_id = create_import(con, SUBJECT, "hackatime-export", tagged(shape))
        start = perf_counter()
        for low in range(0, ROWS, CHUNK):
            con.execute(insert_sql(SHAPES[shape], import_id, low, min(low + CHUNK, ROWS)))
        finish_import(con, import_id, ROWS, 0, 0)
        con.execute("CHECKPOINT")
        return perf_counter() - start


@pytest.fixture(scope="module", params=NAMES)
def shape(request):
    return request.param


@pytest.fixture(scope="module")
def database(shape):
    HOME.mkdir(parents=True, exist_ok=True)
    path = HOME / "bench.duckdb"
    free_before = disk_free_gb(HOME)
    seconds = build(path, shape)
    megabytes = path.stat().st_size / 1e6
    note = "already built" if seconds is None else f"built in {seconds:,.0f} s"
    print(
        f"[{shape} {ROWS:,}] {note}; file {megabytes:,.0f} MB; "
        f"disk free {free_before:.1f} GB before, {disk_free_gb(HOME):.1f} GB after",
        flush=True,
    )
    if seconds is not None:
        with SINK.open("a", encoding="utf-8") as out:
            out.write(
                f'{{"shape": "{shape}", "rows": {ROWS}, "stage": "build from range()", '
                f'"seconds": [{seconds}], "file_mb": {megabytes}}}\n'
            )
    return path


@pytest.fixture(scope="module")
def con(database):
    connection = connect(database, read_only=True)
    limit(connection)
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def client(con, database):
    with TestClient(create_app(database)) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def first_window(con):
    """The end of the first 100,000 heartbeats, for the one request that asks for points."""
    (time,) = con.execute(
        "SELECT time FROM heartbeats WHERE subject = ? ORDER BY time LIMIT 1 OFFSET ?",
        [SUBJECT, WINDOW_POINTS - 1],
    ).fetchone()
    return time


def measured(shape, stage, call, database, runs=None):
    result = run_stage(shape, ROWS, stage, call, runs or RUNS)
    result.file_mb = database.stat().st_size / 1e6
    record(result, SINK)
    return result


def with_relation(con, use):
    with durations.subject_relation(con, SUBJECT) as relation:
        return use(relation)


@pytest.mark.parametrize("engine", list(ENGINES))
@pytest.mark.parametrize("grouped", [False, True], ids=["total", "by project"])
def test_the_engines(shape, database, con, engine, grouped):
    params = EngineParams(group_by=("project",)) if grouped else PARAMS
    measured(
        shape,
        f"engine {engine} {'by project' if grouped else 'total'}",
        lambda: durations.build_report(con, SUBJECT, engine, params),
        database,
    )


def test_the_sessionizer(shape, database, con):
    measured(
        shape,
        "sessionize (sessions)",
        lambda: with_relation(con, lambda r: sessionize.sessions(con, r, PARAMS).fetchall()),
        database,
    )


def test_the_session_report(shape, database, con):
    call = lambda: metrics.build_session_report(con, SUBJECT, None, PARAMS)  # noqa: E731
    measured(shape, "build_session_report", call, database)


def test_the_gap_report(shape, database, con):
    measured(
        shape,
        "build_gap_report",
        lambda: gaps.build_gap_report(con, SUBJECT, None, PARAMS),
        database,
    )


@pytest.mark.parametrize("attribution", ["group", "owner"])
def test_the_breakdown(shape, database, con, attribution):
    measured(
        shape,
        f"build_breakdown project {attribution}",
        lambda: breakdown.build_breakdown(
            con, SUBJECT, "hackatime", "project", attribution, PARAMS
        ),
        database,
    )


def test_the_feature_table(shape, database, con):
    """The table a whole subject's export writes, in slices of sessions (T076). One query over
    every heartbeat (`assemble.feature_table`) ran out of memory at 10 million rows."""

    def call():
        def use(relation):
            with chunked_feature_table(con, relation, SUBJECT, PARAMS, all_features()) as table:
                return table.fetchall()

        return with_relation(con, use)

    measured(shape, "feature_table, in slices", call, database)


@pytest.mark.parametrize("flag", [flag.id for flag in all_flags()])
def test_each_flag(shape, database, con, flag):
    measured(
        shape, f"flag {flag}", lambda: build_flag_report(con, SUBJECT, [flag], PARAMS), database
    )


def test_every_flag_together(shape, database, con):
    measured(
        shape,
        "build_flag_report (all flags)",
        lambda: build_flag_report(con, SUBJECT, None, PARAMS),
        database,
    )


def test_the_report(shape, database, con):
    measured(shape, "report.build_report", lambda: build_report(con, SUBJECT, PARAMS), database)


@pytest.mark.parametrize(
    ("label", "path", "params"),
    [
        ("sessions", "/api/sessions", {}),
        ("heartbeats, buckets", "/api/heartbeats", {"limit": 5_000}),
        ("durations", "/api/durations", {}),
        ("features of session 0", "/api/features", {"session": 0}),
        ("flags", "/api/flags", {}),
    ],
)
def test_the_api(shape, database, client, label, path, params):
    def call():
        response = client.get(path, params={"subject": SUBJECT, **params})
        assert response.status_code == 200, response.text[:300]
        return response.content

    measured(shape, f"api {label}", call, database)


def test_the_api_heartbeats_as_points(shape, database, client, first_window):
    window = {"since": BASE - 1, "until": first_window + 1, "limit": WINDOW_POINTS}

    def call():
        response = client.get("/api/heartbeats", params={"subject": SUBJECT, **window})
        assert response.status_code == 200, response.text[:300]
        assert response.json()["points"], "the window answered with buckets"

    measured(shape, f"api heartbeats, {WINDOW_POINTS:,} points", call, database)


def test_the_redacted_export(shape, database, con):
    out = HOME / "export.parquet"

    def call():
        export_heartbeats(con, SUBJECT, out, Redaction(SALT), overwrite=True)

    result = measured(shape, "privacy export, redacted", call, database)
    print(f"  export file {out.stat().st_size / 1e6:,.0f} MB", flush=True)
    assert result.seconds
