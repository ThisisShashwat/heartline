"""The app under uvicorn itself, on a loopback port the system picks, as `serve` runs it."""

import threading
import time

import httpx2
import pytest
import uvicorn

from heartline.web.app import create_app


@pytest.fixture
def server(db_file):
    """The base URL of a running server over `db_file`, stopped after the test."""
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


def test_the_api_answers_over_http(server):
    health = httpx2.get(f"{server}/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    summary = httpx2.get(f"{server}/api/summary", params={"subject": "demo"})
    assert summary.json()["heartbeats"] == 11


def test_an_unknown_path_is_a_404(server):
    assert httpx2.get(f"{server}/api/nothing").status_code == 404
