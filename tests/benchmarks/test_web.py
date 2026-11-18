"""What the dashboard's timeline asks of the server for a window of 100,000 heartbeats (T050).

Run with `uv run pytest -m slow -s tests/benchmarks/test_web.py`. The requests go through the app
in process (no network), so these are the time to run the query and build the JSON, not the
transfer. The tests print their numbers and assert only generous ceilings.
"""

import pytest
from fastapi.testclient import TestClient

from benchmarks.bulk import bulk_insert, timed
from heartline.store.connect import connect
from heartline.store.migrate import migrate
from heartline.web.app import create_app

pytestmark = pytest.mark.slow

WINDOW = 100_000
PAGE_LIMIT = 5_000  # web/src/timeline/model.ts POINT_LIMIT


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    path = tmp_path_factory.mktemp("web") / "bench.duckdb"
    with connect(path) as con:
        migrate(con)
        bulk_insert(con, 0, WINDOW)
        con.execute("CHECKPOINT")
    with TestClient(create_app(path)) as client:
        yield client


def ask(client, path, **params):
    response, seconds = timed(lambda: client.get(path, params={"subject": "bench", **params}))
    assert response.status_code == 200, response.text
    megabytes = len(response.content) / 1e6
    print(f"{path} {params}: {seconds * 1000:,.0f} ms, {megabytes:.2f} MB", flush=True)
    return response.json(), seconds


def test_the_page_limit_gives_buckets_not_points(client):
    answer, seconds = ask(client, "/api/heartbeats", limit=PAGE_LIMIT)
    assert answer["total"] == WINDOW
    assert answer["points"] == []
    assert 0 < len(answer["buckets"]) <= PAGE_LIMIT
    assert sum(b["heartbeats"] for b in answer["buckets"]) == WINDOW
    assert seconds < 30


def test_every_heartbeat_as_a_point_at_the_most_the_api_allows(client):
    answer, seconds = ask(client, "/api/heartbeats", limit=WINDOW)
    assert (answer["total"], len(answer["points"]), answer["bucket_s"]) == (WINDOW, WINDOW, None)
    assert seconds < 60


def test_the_sessions_of_the_window(client):
    answer, seconds = ask(client, "/api/sessions")
    assert sum(s["heartbeats"] for s in answer["sessions"]) == WINDOW
    assert seconds < 60
