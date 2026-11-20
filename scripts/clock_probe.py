"""The clock of this machine, to time a test run beside (docs/releasing.md "The machine decides the
clock"). Run it before and after the thing you time, and quote the lines with the time:

    uv run python scripts/clock_probe.py

It prints two kinds of fixed work, each alone and with a second copy at once, which is what `-n 2`
gets: `cpu` is 30 million additions in pure Python, and `files` is 300 small files written and read
back, then 10 DuckDB files made, filled and checkpointed (the work of a test that runs a command).
Run 029 found the two differ: the loop alone was the same in two runs whose suites took 1,081 s
and 1,298 s, two loops at once took 1.5 to 1.9 times as long as one (a second process added up to
nothing at its worst), and the DuckDB files, which wait for the disk at every checkpoint, took 1.5
to 3 times as long with a second process. The files are made in `.tmp/clock-probe/` (ignored by
git) and written over on the next run.
"""

import subprocess
import sys
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).parents[1]
FOLDER = ROOT / ".tmp" / "clock-probe"


LOOP = "total = 0\nfor i in range(30_000_000):\n    total += i * i\n"


def cpu() -> str:
    """The loop of run 028, run as module-level code as it was (inside a function it is 2 to 3 times
    faster, and the 6.9 s of the docs would not compare)."""
    start = time.perf_counter()
    exec(LOOP, {})
    return f"{time.perf_counter() - start:.2f} s"


def files(name: str) -> str:
    folder = FOLDER / name
    folder.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    for i in range(300):
        path = folder / f"f{i % 50}.txt"
        path.write_text("x" * 2000, encoding="utf-8")
        path.read_text(encoding="utf-8")
    small = time.perf_counter() - start
    start = time.perf_counter()
    for _ in range(10):
        with duckdb.connect(str(folder / "p.duckdb")) as con:
            con.execute("CREATE OR REPLACE TABLE t AS SELECT range AS a FROM range(50000)")
            con.execute("CHECKPOINT")
    return f"small files {small:.2f} s, duckdb files {time.perf_counter() - start:.2f} s"


def at_once(kind: str, copies: int) -> str:
    runs = [
        subprocess.Popen(
            [sys.executable, __file__, kind, f"copy{n}"], stdout=subprocess.PIPE, text=True
        )
        for n in range(copies)
    ]
    return " | ".join(run.communicate()[0].strip() for run in runs)


if __name__ == "__main__":
    if len(sys.argv) == 3:
        print(cpu() if sys.argv[1] == "cpu" else files(sys.argv[2]))
    else:
        for kind in ("cpu", "files"):
            for copies in (1, 2):
                print(f"{kind:5} {copies} at once: {at_once(kind, copies)}")
