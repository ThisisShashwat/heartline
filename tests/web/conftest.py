import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

from factories import heartbeat
from heartline.ingest.runner import import_file
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from heartline.transcripts.runs import read_runs, save_runs
from heartline.web.app import create_app

EXAMPLES = Path(__file__).parents[2] / "docs" / "examples"
DAY = EXAMPLES / "synthetic-day.json"
FLAGS = EXAMPLES / "synthetic-flags.json"
CLI = Path(__file__).parents[1] / "fixtures" / "wakatime-cli-json" / "heartbeats.json"
RUNS = Path(__file__).parents[1] / "fixtures" / "runs" / "runs.jsonl"

# Heartbeats on 14 November 2023 UTC, in and between the windows of the four runs.
OBSERVED = [
    *["09:00:30", "09:01:00", "09:30:00"],  # run 1
    *["10:40:00", "10:40:50"],  # run 2
    "11:30:00",  # in no window
    *["12:05:00", "12:05:20", "13:00:00"],  # run 3
]
PREDICTED = ["09:00:45", "09:02:00", "12:05:00", "14:05:00", "14:05:30"]


def epoch(clock: str) -> float:
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, 14, hour, minute, second, tzinfo=UTC).timestamp()


@pytest.fixture
def db_file(tmp_path):
    """A database with the synthetic day under `demo` (11 heartbeats) and the wakatime-cli fixture
    under `mixed` (5 heartbeats, 5 rows rejected)."""
    path = tmp_path / "web.duckdb"
    with connect(path) as con:
        migrate(con)
        import_file(con, DAY, "demo")
        import_file(con, CLI, "mixed")
    return path


@pytest.fixture
def empty_file(tmp_path):
    path = tmp_path / "empty.duckdb"
    with connect(path) as con:
        migrate(con)
    return path


@pytest.fixture
def client(db_file):
    """A client for the app over `db_file`, with the app's start and stop around the test."""
    with TestClient(create_app(db_file)) as client:
        yield client


@pytest.fixture
def server(db_file):
    """The base URL of the app running under uvicorn itself, on a loopback port the system picks,
    as `serve` runs it, over `db_file`. Stopped after the test."""
    config = uvicorn.Config(create_app(db_file), host="127.0.0.1", port=0, log_level="warning")
    running = uvicorn.Server(config)
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not running.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert running.started, "the server did not start"
    port = running.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    running.should_exit = True
    thread.join(10)
    assert not thread.is_alive(), "the server did not stop"


@pytest.fixture
def demo_client(tmp_path):
    """A client over a database of the synthetic day alone, as the examples in docs/web.md have."""
    path = tmp_path / "demo.duckdb"
    with connect(path) as con:
        migrate(con)
        import_file(con, DAY, "demo")
    with TestClient(create_app(path)) as client:
        yield client


@pytest.fixture
def flags_file(tmp_path):
    """The flags example of docs/flags.md under `demo`: one heartbeat 630 s after `created_at` and
    one received 172,801 s after its time."""
    path = tmp_path / "flags.duckdb"
    with connect(path) as con:
        migrate(con)
        import_file(con, FLAGS, "demo")
    return path


@pytest.fixture
def flags_client(flags_file):
    with TestClient(create_app(flags_file)) as client:
        yield client


@pytest.fixture
def runs_file(tmp_path):
    """The four runs of tests/fixtures/runs, saved, and two subjects of heartbeats in their windows
    (the figures are in tests/web/test_runs.py)."""
    path = tmp_path / "runs.duckdb"
    with connect(path) as con:
        migrate(con)
        for subject, clocks in (("obs", OBSERVED), ("pred", PREDICTED)):
            import_id = create_import(con, subject, "hackatime-export")
            rows = [heartbeat(time=epoch(c), entity=f"/f{n}.py") for n, c in enumerate(clocks)]
            insert_batch(con, import_id, subject, rows)
        save_runs(con, read_runs(RUNS).runs)
    return path


@pytest.fixture
def runs_client(runs_file):
    with TestClient(create_app(runs_file)) as client:
        yield client


@pytest.fixture
def empty_client(empty_file):
    with TestClient(create_app(empty_file)) as client:
        yield client
