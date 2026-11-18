from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from heartline.ingest.runner import import_file
from heartline.store.connect import connect
from heartline.store.migrate import migrate
from heartline.web.app import create_app

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
CLI = Path(__file__).parents[1] / "fixtures" / "wakatime-cli-json" / "heartbeats.json"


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
def demo_client(tmp_path):
    """A client over a database of the synthetic day alone, as the examples in docs/web.md have."""
    path = tmp_path / "demo.duckdb"
    with connect(path) as con:
        migrate(con)
        import_file(con, DAY, "demo")
    with TestClient(create_app(path)) as client:
        yield client


@pytest.fixture
def empty_client(empty_file):
    with TestClient(create_app(empty_file)) as client:
        yield client
