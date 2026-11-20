"""The query strings of the HTTP API (docs/robustness.md).

The dashboard's server listens on the loopback address, and its parameters are typed models, so a
misspelt one is a 422. Whatever text a parameter holds (a zone that does not exist, `nan`, a number
of 400 digits, a NUL), every endpoint that reads a subject answers with a status below 500: a
result, or a client error that says what is wrong. The endpoints and their parameters are read
from the app's own OpenAPI document, so a new read endpoint is fuzzed without being listed here.
"""

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from heartline.ingest.runner import import_file
from heartline.store.connect import connect
from heartline.store.migrate import migrate
from heartline.web.app import create_app
from robustness.imports import FIXTURES

DAY = FIXTURES.parents[1] / "docs" / "examples" / "synthetic-day.json"

TEXT = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=30)
NUMBERS = st.sampled_from(["nan", "inf", "-inf", "-1", "0", "1e999", "9" * 400, "0.5", "1_000"])
# What a parameter plausibly holds, so that one hostile value reaches the code behind the others.
PLAUSIBLE = st.sampled_from(
    ["UTC", "Asia/Kolkata", "all", "coding_only", "demo", "1700000000", "5", "120", "hackatime"]
)
VALUE = st.none() | PLAUSIBLE | TEXT | NUMBERS  # None leaves the parameter out


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    path = tmp_path_factory.mktemp("web") / "web.duckdb"
    with connect(path) as con:
        migrate(con)
        import_file(con, DAY, "demo")
    with TestClient(create_app(path), raise_server_exceptions=False) as test_client:
        yield test_client


def read_endpoints(client) -> dict[str, list[str]]:
    """Each GET path that takes no path parameter, with the names of its query parameters."""
    found = {}
    for path, methods in client.get("/openapi.json").json()["paths"].items():
        parameters = methods.get("get", {}).get("parameters", [])
        if methods.get("get") and "{" not in path:
            found[path] = [p["name"] for p in parameters if p["in"] == "query"]
    return found


def test_the_endpoints_are_found(client):
    paths = read_endpoints(client)
    assert {"/api/sessions", "/api/durations", "/api/heartbeats", "/api/flags"} <= set(paths)


@given(data=st.data())
def test_any_query_string_is_an_answer_or_a_client_error(client, data):
    endpoints = read_endpoints(client)
    path = data.draw(st.sampled_from(sorted(endpoints)))
    drawn = data.draw(st.fixed_dictionaries(dict.fromkeys([*endpoints[path], "unknown"], VALUE)))
    params = {name: value for name, value in drawn.items() if value is not None}
    response = client.get(path, params=params)
    assert response.status_code < 500, (path, params, response.text[:200])
