"""The server the browser tests run against: the real app and its packaged dashboard, over a
synthetic database built in a temporary directory of the repository's `.tmp/`. The directory is
removed when the server exits cleanly; Playwright kills it on Windows, which leaves about 6 MB
(`main.duckdb` and `perf.duckdb`) in `.tmp/tmp*` after each run, there and never on C:.

    uv run python web/e2e/serve.py main 8765   # four subjects, for the page tests
    uv run python web/e2e/serve.py perf 8766   # 100,000 heartbeats, for the paint timing

`main` holds `demo` (the synthetic day of docs/examples), `busy` (30 days drawn from a fixed seed:
two or three sessions a day, two quiet days a week, a share of `ai coding` heartbeats, one session
on an exact 30 s cadence so a flag has evidence) and `obs` and `pred` with the four saved runs of
tests/fixtures/runs, so every view has something to show. `perf` is the benchmark's generated
subject. None of it is real data.
"""

import os
import random
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import uvicorn

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "tests"))

from benchmarks.bulk import bulk_insert  # noqa: E402
from factories import heartbeat  # noqa: E402
from heartline.ingest.runner import import_file  # noqa: E402
from heartline.store.connect import connect  # noqa: E402
from heartline.store.imports import create_import  # noqa: E402
from heartline.store.insert import insert_batch  # noqa: E402
from heartline.store.migrate import migrate  # noqa: E402
from heartline.transcripts.runs import read_runs, save_runs  # noqa: E402
from heartline.web.app import create_app  # noqa: E402
from heartline.web.frontend import BUNDLED  # noqa: E402

TMP = ROOT / ".tmp"  # gitignored, on the checkout's drive: the database never lands on C:
DAY = ROOT / "docs" / "examples" / "synthetic-day.json"
RUNS = ROOT / "tests" / "fixtures" / "runs" / "runs.jsonl"
FIRST_DAY = datetime(2026, 10, 1, tzinfo=UTC)
DAYS = 30
PROJECTS = [("web", "TypeScript", ".ts"), ("api", "Python", ".py"), ("docs", "Markdown", ".md")]
METRONOMIC_DAY = 10  # not a quiet day: those are the days with index % 7 of 5 and 6

# The runs fixture's windows are on 14 November 2023 (tests/web/conftest.py has the same lists).
OBSERVED = ["09:00:30", "09:01:00", "09:30:00", "10:40:00", "10:40:50", "11:30:00"]
OBSERVED += ["12:05:00", "12:05:20", "13:00:00"]
PREDICTED = ["09:00:45", "09:02:00", "12:05:00", "14:05:00", "14:05:30"]


def epoch(clock: str) -> float:
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, 14, hour, minute, second, tzinfo=UTC).timestamp()


def session_times(rng: random.Random, start: float, minutes: int) -> list[float]:
    """Whole-second heartbeat times over `minutes`: 20 to 90 s apart, a gap of 130 to 400 s now
    and then (Hackatime caps those at 120 s)."""
    times, now = [], start
    while now < start + minutes * 60:
        times.append(now)
        now += rng.randint(130, 400) if rng.random() < 0.08 else rng.randint(20, 90)
    return times


def day_rows(rng: random.Random, day: datetime, index: int) -> list:
    """One day's heartbeats: two or three sessions, none on a quiet day."""
    if index % 7 in (5, 6):
        return []
    rows = []
    starts = [(9, 60), (14, 90), (21, 40)]
    for hour, minutes in starts[: rng.choice([2, 3])]:
        start = (day + timedelta(hours=hour, minutes=rng.randint(0, 30))).timestamp()
        steady = index == METRONOMIC_DAY and hour == 14
        if steady:
            times = [start + 30 * n for n in range(240)]
        else:
            times = session_times(rng, start, minutes)
        project, language, ext = rng.choice(PROJECTS)
        for n, time in enumerate(times):
            ai = rng.random() < 0.15
            rows.append(
                heartbeat(
                    time=float(time),
                    entity=f"/{project}/src/file{rng.randint(1, 12)}{ext}",
                    project=project,
                    language=language,
                    category="ai coding" if ai else "coding",
                    is_write=rng.random() < 0.4,
                    ai_prompt_length=rng.randint(20, 400) if ai and n % 5 == 0 else None,
                    ai_line_changes=rng.randint(1, 40) if ai else None,
                )
            )
    return rows


def add(con, subject: str, rows: list) -> None:
    insert_batch(con, create_import(con, subject, "hackatime-export"), subject, rows)


def build_main(con) -> None:
    import_file(con, DAY, "demo")
    rng = random.Random(2026)
    rows = [r for n in range(DAYS) for r in day_rows(rng, FIRST_DAY + timedelta(days=n), n)]
    add(con, "busy", rows)
    for subject, clocks in (("obs", OBSERVED), ("pred", PREDICTED)):
        rows = [heartbeat(time=epoch(c), entity=f"/f{n}.py") for n, c in enumerate(clocks)]
        add(con, subject, rows)
    save_runs(con, read_runs(RUNS).runs)


def build(kind: str, path: Path) -> None:
    with connect(path) as con:
        migrate(con)
        if kind == "perf":
            bulk_insert(con, 0, 100_000)
        else:
            build_main(con)
        con.execute("CHECKPOINT")


def main(kind: str, port: int) -> None:
    TMP.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TMP, ignore_cleanup_errors=True) as tmp:
        path = Path(tmp) / f"{kind}.duckdb"
        build(kind, path)
        # E2E_FRONTEND names another built dashboard than the packaged one, so that a run can use
        # a build of its own while another run reads the package's.
        frontend = Path(os.environ.get("E2E_FRONTEND", BUNDLED))
        uvicorn.run(create_app(path, frontend), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("main", "perf"):
        raise SystemExit(__doc__)
    main(sys.argv[1], int(sys.argv[2]))
