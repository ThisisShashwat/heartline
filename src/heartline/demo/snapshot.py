"""The demo snapshot: every answer the dashboard can ask of the API, kept as one script.

A page opened from `file://` cannot `fetch` a file, so the answers are written as a script,
`demo-data.js`, that sets `window.HEARTLINE_DEMO` to `{"<path and query>": answer, ...}` before the
dashboard starts. The dashboard built for the demo (`npm run build:demo`) reads it instead of
calling `/api`.

The requests are the ones the dashboard makes, listed here by hand: `requests` mirrors the calls of
`web/src` and the constants below are held to the front end's by `tests/demo/test_snapshot.py`. A
window the viewer zooms to is not one of them: the front end cuts it from the whole-window answer
(`web/src/demo/answer.ts`). The key of a request is `key`, and `web/src/demo/answer.ts` makes the
same one.
"""

import json
from collections.abc import Iterator
from pathlib import Path

from fastapi.testclient import TestClient

from heartline import __version__
from heartline.demo.database import OBSERVED, PREDICTED
from heartline.synth.generator import NOTE
from heartline.web.app import create_app

TZ = "UTC"  # the demo's days are UTC days, whatever zone the viewer is in
POINT_LIMIT = 5_000  # web/src/timeline/model.ts
EVIDENCE_LIMIT = 20  # web/src/session/model.ts
COLUMNS = (
    "project",
    "language",
    "category",
    "editor",
    "operating_system",
)  # overview/Breakdown.tsx
TOLERANCES = (10, 30, 60)  # web/src/runs/model.ts
FILE = "demo-data.js"
META = "_meta"
SYNTHETIC = (
    "Synthetic data made by `heartline synth`. It is not any person's time. The runs and the "
    "predicted subject are invented too."
)

Params = dict[str, object]


def text(value: object) -> str:
    """A query value as the browser writes it: whole numbers without a `.0`, booleans in lower
    case."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def key(path: str, params: Params) -> str:
    """`path?name=value&...`, the pairs in code point order, a list as one pair per item, a value
    of None left out and nothing percent-encoded. The front end builds the same string."""
    items = [
        f"{name}={text(item)}"
        for name, value in params.items()
        for item in (value if isinstance(value, list) else [value])
        if item is not None
    ]
    return f"{path}?{'&'.join(sorted(items))}" if items else path


def build_snapshot(db: Path) -> dict[str, object]:
    """Ask the app over `db` every question of `requests` and return the answers by key, with the
    snapshot's own description under `_meta`. Raises on any answer that is not a 200."""
    with TestClient(create_app(db, frontend=Path("no-frontend"))) as client:
        answers: dict[str, object] = {}
        for path, params in requests(client):
            answers[key(path, params)] = ask(client, path, params)
    subjects = [row["subject"] for row in answers["/api/subjects"]["subjects"]]
    return {META: describe(subjects, len(answers)), **answers}


def describe(subjects: list[str], requests: int) -> dict[str, object]:
    return {
        "synthetic": True,
        "note": SYNTHETIC,
        "generator_note": NOTE,
        "made_by": "heartline demo snapshot",
        "heartline_version": __version__,
        "tz": TZ,
        "subjects": subjects,
        "observed": OBSERVED,
        "predicted": PREDICTED,
        "requests": requests,
    }


def ask(client: TestClient, path: str, params: Params) -> object:
    response = client.get(path, params=params)
    if response.status_code != 200:
        raise RuntimeError(
            f"GET {key(path, params)} answered {response.status_code}: {response.text}"
        )
    return response.json()


def requests(client: TestClient) -> Iterator[tuple[str, Params]]:
    """Every request the dashboard makes, in the order it first makes them. Some depend on an
    earlier answer (a subject's sessions, the cohort's columns), which is asked for again here."""
    yield "/api/health", {}
    yield "/api/subjects", {}
    subjects = [row["subject"] for row in ask(client, "/api/subjects", {})["subjects"]]
    for subject in subjects:
        yield from subject_requests(client, subject)
    yield from cohort_requests(client)
    for tolerance in TOLERANCES:
        yield (
            "/api/runs/validation",
            {
                "observed": OBSERVED,
                "predicted": PREDICTED,
                "tolerance": tolerance,
            },
        )


def subject_requests(client: TestClient, subject: str) -> Iterator[tuple[str, Params]]:
    """The overview of one subject, its timeline and the detail of each of its sessions."""
    yield "/api/summary", {"subject": subject}
    by_day = {"subject": subject, "tz": TZ, "group_by": ["day"]}
    yield "/api/durations", by_day
    for engine in engines(ask(client, "/api/durations", by_day)):
        for column in COLUMNS:
            yield "/api/durations", {**by_day, "engine": [engine], "group_by": [column]}
    sessions = {"subject": subject}
    yield "/api/sessions", sessions
    yield "/api/heartbeats", {"subject": subject, "limit": POINT_LIMIT}
    found = ask(client, "/api/sessions", sessions)
    for session in found["sessions"]:
        number, threshold = session["session"], found["threshold_s"]
        yield (
            "/api/flags",
            {
                "subject": subject,
                "session": number,
                "threshold": threshold,
                "limit": EVIDENCE_LIMIT,
            },
        )
        yield (
            "/api/features",
            {"subject": subject, "session": number, "threshold": threshold, "tz": TZ},
        )


def engines(durations: dict) -> list[str]:
    return [engine["engine"] for engine in durations["engines"]]


def cohort_requests(client: TestClient) -> Iterator[tuple[str, Params]]:
    """The cohort table in each order a click on a column's head asks for, and its two other
    parts."""
    plain = {"tz": TZ}
    yield "/api/cohort", plain
    for column in ask(client, "/api/cohort", plain)["columns"]:
        yield "/api/cohort", {**plain, "sort": column["name"]}
    yield "/api/cohort/outliers", plain
    yield "/api/cohort/flags", plain


def script(snapshot: dict[str, object]) -> str:
    """The snapshot as the text of `demo-data.js`."""
    body = json.dumps(snapshot, separators=(",", ":"), allow_nan=False)
    return f"window.HEARTLINE_DEMO={body};\n"


def write_snapshot(db: Path, out: Path) -> Path:
    """Write `demo-data.js` into the folder `out` and return its path."""
    target = out / FILE
    target.write_text(script(build_snapshot(db)), encoding="utf-8", newline="\n")
    return target
