"""`heartline serve`, with uvicorn replaced by a function that records what it was asked to run."""

import socket
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from heartline.cli import app
from heartline.commands.serve import BUILD_STEPS, is_loopback, port_is_taken

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"

runner = CliRunner()


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("serve") / "serve.duckdb"
    args = ["import", str(DAY), "--subject", "demo", "--db", str(path)]
    assert runner.invoke(app, args).exit_code == 0
    return path


@pytest.fixture
def uvicorn_run(monkeypatch, tmp_path):
    """The calls the command makes to `uvicorn.run`, as (app, options). The dashboard counts as
    built, so that what a test finds on stderr does not depend on whether this checkout has run
    `npm run build`. Nothing is listening on a port as far as the command can tell, so that a
    server of the developer's on 8000 does not fail the tests; `real_probe` undoes that."""
    calls = []

    def record(asgi, **options):
        calls.append((asgi, options))

    built = tmp_path / "static"
    built.mkdir()
    (built / "index.html").write_text("<!doctype html>")
    monkeypatch.setattr("heartline.commands.serve.BUNDLED", built)
    monkeypatch.setattr("heartline.commands.serve.uvicorn.run", record)
    monkeypatch.setattr("heartline.commands.serve.port_is_taken", lambda host, port: False)
    return calls


@pytest.fixture
def real_probe(monkeypatch, uvicorn_run):
    monkeypatch.setattr("heartline.commands.serve.port_is_taken", port_is_taken)
    return uvicorn_run


def listening(host="127.0.0.1"):
    """A socket that holds a free port of `host`, as another dev server would."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        return socket.create_server((host, 0), family=family)
    except OSError:
        pytest.skip(f"this machine cannot listen on {host}")


def free_port():
    with listening() as holder:
        return holder.getsockname()[1]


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


class TestTheDashboard:
    def test_a_built_dashboard_needs_no_note(self, db, uvicorn_run):
        result = runner.invoke(app, ["serve", "--db", str(db)])
        assert result.exit_code == 0, result.output
        assert "dashboard" not in result.stderr

    def test_a_checkout_without_one_is_told_to_build_it_and_still_serves_the_api(
        self, db, uvicorn_run, monkeypatch, tmp_path
    ):
        monkeypatch.setattr("heartline.commands.serve.BUNDLED", tmp_path / "not-built")
        result = runner.invoke(app, ["serve", "--db", str(db)])
        assert result.exit_code == 0, result.output
        assert "note: the dashboard is not built here" in result.stderr
        assert len(uvicorn_run) == 1

    def test_the_note_names_both_steps_in_the_order_the_readme_gives_them(
        self, db, uvicorn_run, monkeypatch, tmp_path
    ):
        """`npm --prefix web run build` alone fails on a fresh checkout: there is no `tsc` until
        `npm ci` has installed the packages."""
        monkeypatch.setattr("heartline.commands.serve.BUNDLED", tmp_path / "not-built")
        note = runner.invoke(app, ["serve", "--db", str(db)]).stderr
        readme = (Path(__file__).parents[2] / "README.md").read_text(encoding="utf-8")
        assert [step in note for step in BUILD_STEPS] == [True, True]
        assert note.index(BUILD_STEPS[0]) < note.index(BUILD_STEPS[1])
        assert all(f"`{step}`" in readme for step in BUILD_STEPS)
        assert readme.index(BUILD_STEPS[0]) < readme.index(BUILD_STEPS[1])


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


class TestAPortThatIsTaken:
    @pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
    def test_it_is_one_line_that_says_what_to_pass_and_nothing_starts(self, db, real_probe, host):
        with listening("::1" if host == "::1" else "127.0.0.1") as holder:
            port = holder.getsockname()[1]
            args = ["serve", "--host", host, "--port", str(port), "--db", str(db)]
            result = runner.invoke(app, args)
        assert result.exit_code == 1
        assert result.stderr == (
            f"error: port {port} is in use on {host}, pass --port with another number\n"
        )
        assert result.stdout == ""
        assert real_probe == []

    def test_a_free_port_starts_and_the_probe_does_not_keep_it(self, db, real_probe):
        port = free_port()
        result = runner.invoke(app, ["serve", "--port", str(port), "--db", str(db)])
        assert result.exit_code == 0, result.output
        assert len(real_probe) == 1
        socket.create_server(("127.0.0.1", port)).close()

    @pytest.mark.parametrize("host", ["192.0.2.1", "not a host name"])
    def test_any_other_failure_to_bind_is_left_to_uvicorn(self, db, real_probe, host):
        result = runner.invoke(app, ["serve", "--host", host, "--port", "8000", "--db", str(db)])
        assert result.exit_code == 0, result.output
        assert len(real_probe) == 1

    def test_a_missing_database_is_reported_before_a_taken_port(self, tmp_path, real_probe):
        with listening() as holder:
            port = holder.getsockname()[1]
            result = runner.invoke(
                app, ["serve", "--port", str(port), "--db", str(tmp_path / "none.duckdb")]
            )
        assert "error: no database at" in result.stderr
