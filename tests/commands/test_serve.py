"""`heartline serve`, with uvicorn replaced by a function that records what it was asked to run."""

from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from heartline.cli import app
from heartline.commands.serve import is_loopback

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"

runner = CliRunner()


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("serve") / "serve.duckdb"
    args = ["import", str(DAY), "--subject", "demo", "--db", str(path)]
    assert runner.invoke(app, args).exit_code == 0
    return path


@pytest.fixture
def uvicorn_run(monkeypatch):
    """The calls the command makes to `uvicorn.run`, as (app, options)."""
    calls = []

    def record(asgi, **options):
        calls.append((asgi, options))

    monkeypatch.setattr("heartline.commands.serve.uvicorn.run", record)
    return calls


class TestWhatItRuns:
    def test_the_local_machine_on_port_8000_by_default(self, db, uvicorn_run):
        result = runner.invoke(app, ["serve", "--db", str(db)])
        assert result.exit_code == 0, result.output
        [(_, options)] = uvicorn_run
        assert (options["host"], options["port"]) == ("127.0.0.1", 8000)
        assert f"serving {db} at http://127.0.0.1:8000" in result.stdout

    def test_the_app_it_runs_answers_for_the_database(self, db, uvicorn_run):
        runner.invoke(app, ["serve", "--db", str(db)])
        [(asgi, _)] = uvicorn_run
        with TestClient(asgi) as client:
            assert client.get("/api/summary", params={"subject": "demo"}).json()["heartbeats"] == 11

    def test_a_host_and_port_can_be_given(self, db, uvicorn_run):
        args = ["serve", "--host", "localhost", "--port", "9001", "--db", str(db)]
        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.output
        [(_, options)] = uvicorn_run
        assert (options["host"], options["port"]) == ("localhost", 9001)

    def test_the_database_can_come_from_the_root_option(self, db, uvicorn_run):
        result = runner.invoke(app, ["--db", str(db), "serve"])
        assert result.exit_code == 0, result.output
        assert f"serving {db} " in result.stdout

    def test_the_requests_are_not_logged_on_the_terminal(self, db, uvicorn_run):
        runner.invoke(app, ["serve", "--db", str(db)])
        assert uvicorn_run[0][1]["log_level"] == "warning"


class TestTheWarning:
    @pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "127.0.0.2"])
    def test_a_loopback_host_has_none(self, db, uvicorn_run, host):
        result = runner.invoke(app, ["serve", "--host", host, "--db", str(db)])
        assert result.exit_code == 0, result.output
        assert result.stderr == ""

    @pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.20", "::", "example.com"])
    def test_any_other_host_gets_one_on_stderr_and_still_runs(self, db, uvicorn_run, host):
        result = runner.invoke(app, ["serve", "--host", host, "--db", str(db)])
        assert result.exit_code == 0, result.output
        assert f"warning: {host} is not a loopback address" in result.stderr
        assert "no authentication" in result.stderr
        assert len(uvicorn_run) == 1
        assert "warning" not in result.stdout

    def test_what_counts_as_loopback(self):
        assert [is_loopback(host) for host in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "")] == [
            True,
            True,
            True,
            False,
            False,
        ]


class TestWhatItRefuses:
    def test_a_missing_database(self, tmp_path, uvicorn_run):
        result = runner.invoke(app, ["serve", "--db", str(tmp_path / "none.duckdb")])
        assert result.exit_code == 1
        assert "error: no database at" in result.stderr
        assert uvicorn_run == []

    def test_a_file_that_is_not_a_heartline_database(self, tmp_path, uvicorn_run):
        foreign = tmp_path / "foreign.duckdb"
        duckdb.connect(str(foreign)).close()
        result = runner.invoke(app, ["serve", "--db", str(foreign)])
        assert result.exit_code == 1
        assert "is not a heartline database" in result.stderr
        assert uvicorn_run == []

    @pytest.mark.parametrize("port", ["0", "65536", "http"])
    def test_a_port_that_is_not_one(self, db, uvicorn_run, port):
        result = runner.invoke(app, ["serve", "--port", port, "--db", str(db)])
        assert result.exit_code == 2
        assert uvicorn_run == []
