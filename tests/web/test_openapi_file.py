"""web/openapi.json, which the frontend's TypeScript types are generated from, is the schema the API
serves, and scripts/dump_openapi.py writes it."""

import json
import runpy
from pathlib import Path

import httpx2

ROOT = Path(__file__).parents[2]
COMMITTED = ROOT / "web" / "openapi.json"
SCRIPT = ROOT / "scripts" / "dump_openapi.py"
FIX = "run `uv run python scripts/dump_openapi.py`, then `npm run generate` in web/"


def committed() -> dict:
    return json.loads(COMMITTED.read_text(encoding="utf-8"))


def test_the_committed_schema_is_what_the_running_api_serves(client):
    assert committed() == client.get("/openapi.json").json(), FIX


def test_a_server_over_http_serves_it_too(server):
    # What `npx openapi-typescript http://127.0.0.1:8000/openapi.json` would read.
    assert committed() == httpx2.get(f"{server}/openapi.json").json(), FIX


def test_the_script_writes_that_schema(tmp_path):
    out = tmp_path / "openapi.json"
    runpy.run_path(str(SCRIPT), run_name="dump")["main"](out)
    assert json.loads(out.read_text(encoding="utf-8")) == committed(), FIX
