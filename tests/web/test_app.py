"""The app itself: how it opens the database, what it publishes and that it copes with threads."""

from concurrent.futures import ThreadPoolExecutor

import duckdb
import pytest
from fastapi.testclient import TestClient

from heartline.web.app import create_app


def test_the_connection_is_read_only(client):
    with pytest.raises(duckdb.Error, match="read-only"):
        client.app.state.con.execute("DELETE FROM heartbeats")


def test_the_connection_is_closed_when_the_app_stops(db_file):
    with TestClient(create_app(db_file)) as client:
        con = client.app.state.con
        con.execute("SELECT 1")
    with pytest.raises(duckdb.ConnectionException):
        con.execute("SELECT 1")


def test_a_file_that_is_not_a_heartline_database_stops_the_app(tmp_path):
    foreign = tmp_path / "foreign.duckdb"
    duckdb.connect(str(foreign)).close()
    with (
        pytest.raises(ValueError, match=r"foreign\.duckdb is not a heartline database"),
        TestClient(create_app(foreign)),
    ):
        pass


def test_a_missing_file_stops_the_app(tmp_path):
    with pytest.raises(duckdb.IOException), TestClient(create_app(tmp_path / "none.duckdb")):
        pass


def test_a_failed_start_leaves_the_file_free_for_a_writer(tmp_path):
    foreign = tmp_path / "foreign.duckdb"
    duckdb.connect(str(foreign)).close()
    with pytest.raises(ValueError, match="not a heartline"), TestClient(create_app(foreign)):
        pass
    duckdb.connect(str(foreign)).close()  # a connection that was left open would refuse this


def test_each_operation_is_named_by_its_function(client):
    schema = client.get("/openapi.json").json()
    operations = {
        path: {op["operationId"] for op in methods.values()}
        for path, methods in schema["paths"].items()
    }
    assert operations == {
        "/api/health": {"health"},
        "/api/subjects": {"subjects"},
        "/api/summary": {"summary"},
        "/api/heartbeats": {"heartbeats"},
        "/api/sessions": {"sessions"},
        "/api/durations": {"durations"},
        "/api/features": {"features"},
        "/api/flags": {"flags"},
        "/api/runs": {"runs"},
        "/api/runs/validation": {"runs_validation"},
        "/api/cohort": {"cohort"},
        "/api/cohort/outliers": {"cohort_outliers"},
        "/api/cohort/flags": {"cohort_flags"},
    }


def test_the_schema_has_a_model_for_each_answer(client):
    models = client.get("/openapi.json").json()["components"]["schemas"]
    assert {"Health", "Subject", "Subjects", "Summary", "Count"} <= set(models)


def test_requests_from_several_threads_each_get_their_own_cursor(client):
    def heartbeats(_):
        return client.get("/api/summary", params={"subject": "demo"}).json()["heartbeats"]

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(heartbeats, range(48))) == {11}
