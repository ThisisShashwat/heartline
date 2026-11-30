"""The demo's database: twelve synthetic subjects for the cohort page and one saved run set, so
every view of the dashboard has rows. All of it is made by `heartline synth` (docs/synthetic.md) and
stored by the real importer; the saved runs and the "predicted" subject are invented here and say
so.
"""

import json
import random
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb

from heartline.ingest.runner import import_file
from heartline.model.heartbeat import Heartbeat
from heartline.store import queries
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from heartline.synth.generator import PROFILES, write_export
from heartline.transcripts.runs import read_runs, save_runs

DAYS = 3
START = date(2024, 1, 1)
SEEDS = (1, 2, 3, 4)
OBSERVED = "run-observed"  # a synthetic subject the runs are about
PREDICTED = "run-predicted"  # what a transcript predictor might have made of it: invented
OBSERVED_SEED = 5
RUN_HOURS = 3
KEPT = 0.9  # of the observed heartbeats, the share the invented prediction keeps
JITTER_S = 20  # the predicted times differ from the observed ones by up to this
EXTRA = 6  # heartbeats the invented prediction adds in each run's window
MODES = ("autonomous", "autonomous", "prompted")  # the label of each invented run
SESSION_ID = "00000000-0000-4000-8000-00000000000{}"
START_KEYS = {"model": "synthetic", "claude": "synthetic", "wakatime_cli": "synthetic"}
END_KEYS = {"exit_code": 0, "is_error": False}


def build_database(
    path: Path, work: Path, seeds: tuple[int, ...] = SEEDS, days: int = DAYS
) -> list[str]:
    """Write the demo database at `path` (a file that does not exist) and return its subjects in
    name order: a subject of `days` days for each profile and seed, the observed subject of the
    invented runs and what the invented prediction made of it. The exports the generator writes go
    to the folder `work`."""
    with connect(path) as con:
        migrate(con)
        for profile in PROFILES:
            for seed in seeds:
                _import(con, work, f"{profile}-{seed}", profile, seed, days)
        _import(con, work, OBSERVED, "autonomous", OBSERVED_SEED, days)
        starts = _save_runs(con, work, days)
        _predict(con, starts)
        con.execute("CHECKPOINT")
        return queries.subjects(con)


def _import(
    con: duckdb.DuckDBPyConnection, work: Path, subject: str, profile: str, seed: int, days: int
):
    file = work / f"{subject}.json"
    write_export(file, profile, days, seed, START)
    import_file(con, file, subject)


def _save_runs(con: duckdb.DuckDBPyConnection, work: Path, days: int) -> list[float]:
    """Three invented runs spread over the observed subject's days, saved as `heartline runs load`
    would save them. Returns the start of each, in epoch seconds."""
    (first,) = con.execute(
        "SELECT min(time) FROM heartbeats WHERE subject = ?", [OBSERVED]
    ).fetchone()
    gap_s = days * 24 * 3600 / len(MODES)
    starts = [first + n * gap_s + 3600 for n in range(len(MODES))]
    lines = []
    for n, (start, mode) in enumerate(zip(starts, MODES, strict=True), 1):
        run_id = f"demo-run-{n}"
        lines.append(_event("start", run_id, start, task=f"synthetic task {n}", mode=mode))
        lines.append(
            _event("end", run_id, start + RUN_HOURS * 3600, session_id=SESSION_ID.format(n))
        )
    file = work / "runs.jsonl"
    file.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    save_runs(con, read_runs(file).runs)
    return starts


def _event(kind: str, run_id: str, at: float, **keys: str) -> str:
    when = datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    fixed = START_KEYS if kind == "start" else END_KEYS
    return json.dumps({"event": kind, "run_id": run_id, "at": when, **fixed, **keys})


def _predict(con: duckdb.DuckDBPyConnection, starts: list[float]) -> None:
    """An invented prediction of the observed subject: most of its heartbeats in each run's window
    a few seconds off, and a few that were not there. It stands in for `heartline transcripts
    predict`, whose input is a real transcript, which the demo has none of."""
    rng = random.Random(OBSERVED_SEED)
    rows = []
    for start in starts:
        end = start + RUN_HOURS * 3600
        window = con.execute(
            "SELECT time, entity, project, language FROM heartbeats "
            "WHERE subject = ? AND time >= ? AND time < ? ORDER BY time",
            [OBSERVED, start, end],
        ).fetchall()
        rows += [_predicted(rng, row) for row in window if rng.random() < KEPT]
        extra = (start + rng.uniform(0, RUN_HOURS * 3600) for _ in range(EXTRA))
        rows += [_predicted(rng, (time, "/synthetic/extra.py", None, None)) for time in extra]
    rows.sort(key=lambda beat: beat.time)
    insert_batch(con, create_import(con, PREDICTED, "synthetic"), PREDICTED, rows)


def _predicted(rng: random.Random, row: tuple) -> Heartbeat:
    time, entity, project, language = row
    return Heartbeat(
        source_format="synthetic",
        time=float(round(time + rng.uniform(-JITTER_S, JITTER_S))),
        entity=entity,
        type="file",
        category="coding",
        project=project,
        language=language,
    )
