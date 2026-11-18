"""The app under uvicorn itself, on a loopback port the system picks, as `serve` runs it."""

import httpx2


def test_the_api_answers_over_http(server):
    health = httpx2.get(f"{server}/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    summary = httpx2.get(f"{server}/api/summary", params={"subject": "demo"})
    assert summary.json()["heartbeats"] == 11


def test_an_unknown_path_is_a_404(server):
    assert httpx2.get(f"{server}/api/nothing").status_code == 404
