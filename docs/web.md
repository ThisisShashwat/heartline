# The web API

`heartline serve` runs a local HTTP API over the database, read-only. It is the back end of the dashboard (T048 on); the front end is not built yet. This page is the API as it stands; T047 adds the endpoints for heartbeats, sessions, durations, flags and runs. Written by T046.

## Running it

```text
heartline serve [--host 127.0.0.1] [--port 8000] [--db heartline.duckdb]
```

- **It listens on the loopback address by default.** Any other `--host` (`0.0.0.0`, a LAN address, a name) prints a warning on stderr and still runs: other machines can reach it, it has no authentication, and it shows the raw heartbeats (file paths, project names, times). `localhost`, `127.0.0.1`, `::1` and the rest of `127.0.0.0/8` are loopback.
- **The database is opened read-only**, so another process can read the file at the same time and none can import into it while the server runs. A missing file or one that is not a heartline database is an `error:` line and exit status 1 before the server starts.
- `--db`, and the root option `--db` and `HEARTLINE_DB`, work as for every command ([cli.md](cli.md)). `--subject`, `--tz` and `--json` mean nothing to it.
- The API is under `/api`, the machine-readable schema at `/openapi.json` and the interactive documentation at `/docs` (both are FastAPI's own).

## Endpoints

Times are epoch seconds, as a float, as in the `--json` output of the commands. A subject is the label an import gave its rows.

| endpoint | answer |
|---|---|
| `GET /api/health` | `status` (`ok`), `heartline_version`, `duckdb_version` and the database's `schema_version` |
| `GET /api/subjects` | every subject that has heartbeats, in name order: `subject`, `heartbeats`, `first`, `last` |
| `GET /api/summary?subject=NAME` | what `heartline inspect stats` shows for that subject, or for every subject when `subject` is left out, and how many imports it has and how many rows they rejected. An unknown subject is a 404 whose `detail` names it |

```text
GET /api/subjects
[
  {
    "subject": "demo",
    "heartbeats": 11,
    "first": 1699952400.0,
    "last": 1699966050.0
  }
]
```

```text
GET /api/summary?subject=demo
{
  "subject": "demo",
  "heartbeats": 11,
  "first": 1699952400.0,
  "last": 1699966050.0,
  "imports": 1,
  "rejects": 0,
  "counts": {
    "category": [
      {
        "value": "coding",
        "heartbeats": 11
      }
    ],
    "type": [
      {
        "value": "file",
        "heartbeats": 11
      }
    ],
    "source_format": [
      {
        "value": "wakatime-cli-json",
        "heartbeats": 11
      }
    ],
    "editor": [
      {
        "value": null,
        "heartbeats": 11
      }
    ]
  }
}
```

The examples are the synthetic day of [durations.md](durations.md), and `tests/web/test_doc.py` compares them with what the API answers. `counts` has a list per column, the most common value first, and a `value` of `null` is the heartbeats that have none (the synthetic day has no editor).

`heartbeats` is what the sessions, gaps and durations output call them. `heartline inspect stats --json` calls the same number `rows`, because `inspect` talks about stored rows; the API follows the dashboard's word.

## How it is built

`src/heartline/web/` sits between `commands` and the feature packages in the layering (architecture.md section 4), so a route can use `sessions`, `durations`, `flags` and the rest and `commands` can start it.

- `app.py` `create_app(db)`: opens the database read-only when the app starts and closes it when it stops (FastAPI's lifespan), and refuses to start on a file that is not a heartline database. The operation id of a route is its function name, so the TypeScript client T048 generates has `summary` and not `summary_api_summary_get`.
- `deps.py` `Cursor`: a route takes a DuckDB cursor on the app's one connection. FastAPI runs a plain `def` route in a thread pool, a connection object is not safe to share between threads and a cursor on it is. A cursor also has temporary views of its own, which the engines make for a subject.
- `models.py`: the pydantic models of the answers, which are the OpenAPI schema.
- `routes/database.py`: the three endpoints above, each calling a function in `store`.

## Testing it

`tests/web/` uses FastAPI's `TestClient` (which needs `httpx2`, see below) against a temporary database, and one test starts the real server, uvicorn on a loopback port the system picks, and calls it over HTTP. `tests/commands/test_serve.py` replaces `uvicorn.run` and checks the host, the port, the warning and the refusals.

Two things the tests needed that are worth knowing:

- **`tests/conftest.py` allows connections to the loopback address.** It refused every connection, but asyncio on Windows builds the wake-up socket pair of its event loop by connecting to `127.0.0.1`, so no async test could run. A connection to anywhere else is still refused, and `tests/test_infrastructure.py` tests both.
- **The test client library is `httpx2`, not `httpx`.** Starlette 1.10 (what FastAPI 0.163.2 uses) imports `httpx2` first and warns that `httpx` is deprecated for its test client. The backlog and architecture.md named `httpx`. `httpx2` is a dev-only dependency.
