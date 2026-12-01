"""One piece of work for each subject, one after another or several at once (backlog T083a).

A subject costs a number of statements and not much data, so the time of a cohort is mostly waiting
for statements, and subjects do not depend on each other. With `workers` above 1 each subject gets
a cursor of its own (a cursor has temporary tables of its own, which the engines make) and a pool
of threads runs them; the results come back in the order of the names either way.
"""

import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import duckdb


def check_workers(workers: int) -> None:
    """Raises ValueError unless `workers` is a whole number of at least 1."""
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise ValueError(f"workers must be a whole number of at least 1, not {workers!r}")


def per_subject[T](
    con: duckdb.DuckDBPyConnection,
    subjects: Sequence[str],
    work: Callable[[duckdb.DuckDBPyConnection, str], T],
    workers: int = 1,
) -> list[T]:
    """`work(connection, subject)` for each of `subjects`, the results in the order of `subjects`.

    One thread runs them in turn on `con` itself. More run that many at once, each on a cursor of
    its own. An error in a subject stops the rest from starting and is raised once the subjects
    running have finished: when several fail it is the first of them in `subjects`, which is the
    one a single worker would have met. Raises ValueError for `workers` below 1.
    """
    check_workers(workers)
    if workers == 1:
        return [work(con, subject) for subject in subjects]
    failed = threading.Event()

    def run(subject: str) -> T | None:
        if failed.is_set():
            return None  # a subject before this one failed, its error is raised first
        try:
            with closing(con.cursor()) as cursor:
                return work(cursor, subject)
        except BaseException:
            failed.set()
            raise

    with ThreadPoolExecutor(min(workers, len(subjects) or 1)) as pool:
        return [future.result() for future in [pool.submit(run, name) for name in subjects]]
