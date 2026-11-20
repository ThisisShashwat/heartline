"""What the 10 million row pass measures about a stage: time, memory and the disk (T075).

Memory is the working set of this process sampled while the stage runs, because Windows has no
`resource.getrusage` and a process peak only ever grows, so it could not tell one stage from the
one before. DuckDB keeps what it has read in its buffer pool, so a stage that runs after another
starts from the memory that one left; the baseline is recorded beside the peak for that reason.
"""

import ctypes
import json
import os
import shutil
import sys
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

SAMPLE_INTERVAL_S = 0.05
REPEAT_UNDER_S = 60.0  # a stage that took longer than this on its first run is not repeated


def working_set_mb() -> float:
    """The resident memory of this process, in megabytes."""
    if sys.platform == "win32":
        return _windows_working_set() / 1e6
    with open("/proc/self/statm", encoding="ascii") as statm:
        return int(statm.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6


def _windows_working_set() -> int:
    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("page_faults", ctypes.c_ulong),
            ("peak_working_set", ctypes.c_size_t),
            ("working_set", ctypes.c_size_t),
            ("quota_peak_paged", ctypes.c_size_t),
            ("quota_paged", ctypes.c_size_t),
            ("quota_peak_non_paged", ctypes.c_size_t),
            ("quota_non_paged", ctypes.c_size_t),
            ("pagefile", ctypes.c_size_t),
            ("peak_pagefile", ctypes.c_size_t),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(Counters),
        ctypes.c_ulong,
    ]
    ctypes.windll.psapi.GetProcessMemoryInfo(
        kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    )
    return counters.working_set


@dataclass
class Peak:
    baseline_mb: float
    peak_mb: float = 0.0


@contextmanager
def sampled_memory():
    """A `Peak` that holds the highest working set seen while the block runs."""
    peak = Peak(working_set_mb())
    peak.peak_mb = peak.baseline_mb
    stop = threading.Event()

    def watch() -> None:
        while not stop.wait(SAMPLE_INTERVAL_S):
            peak.peak_mb = max(peak.peak_mb, working_set_mb())

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    try:
        yield peak
    finally:
        stop.set()
        thread.join()
        peak.peak_mb = max(peak.peak_mb, working_set_mb())


@dataclass
class Result:
    shape: str
    rows: int
    stage: str
    seconds: list[float] = field(default_factory=list)
    baseline_mb: float = 0.0
    peak_mb: float = 0.0
    file_mb: float | None = None
    note: str = ""

    @property
    def best(self) -> float:
        return min(self.seconds)


def run_stage(
    shape: str, rows: int, stage: str, call: Callable[[], object], runs: int = 3
) -> Result:
    """Run `call` up to `runs` times (once when the first run is over `REPEAT_UNDER_S`)."""
    result = Result(shape, rows, stage)
    with sampled_memory() as peak:
        for _ in range(runs):
            start = time.perf_counter()
            call()
            result.seconds.append(time.perf_counter() - start)
            if result.seconds[0] > REPEAT_UNDER_S:
                result.note = f"one run: the first took over {REPEAT_UNDER_S:.0f} s"
                break
    result.baseline_mb, result.peak_mb = peak.baseline_mb, peak.peak_mb
    return result


def disk_free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 1e9


def record(result: Result, sink: Path) -> None:
    """Print the result and append it to `sink`, one JSON line each, so a run that is stopped
    keeps what it measured."""
    times = ", ".join(f"{seconds:,.2f}" for seconds in result.seconds)
    print(
        f"[{result.shape} {result.rows:,}] {result.stage}: {times} s, memory "
        f"{result.baseline_mb:,.0f} -> {result.peak_mb:,.0f} MB {result.note}",
        flush=True,
    )
    with sink.open("a", encoding="utf-8") as out:
        out.write(json.dumps(asdict(result)) + "\n")
