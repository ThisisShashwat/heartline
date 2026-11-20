"""The cache of cohort tables an app keeps (T082): what it holds, what it drops, and that requests
which arrive together build once. That the routes use it is tested in test_cohort.py."""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from heartline.cohort.table import CohortTable
from heartline.durations.base import EngineParams
from heartline.web.tables import TableCache


class Builds:
    """A `build` that counts its calls and makes a table named for the call."""

    def __init__(self, seconds: float = 0.0):
        self.calls = 0
        self.seconds = seconds

    def __call__(self) -> CohortTable:
        self.calls += 1
        time.sleep(self.seconds)
        return CohortTable((), (), EngineParams(), 900.0, str(self.calls))


def test_a_table_is_built_once_for_a_key():
    cache, build = TableCache(), Builds()
    first = cache.get("a", build)
    assert cache.get("a", build) is first
    assert build.calls == 1


def test_another_key_is_another_table():
    cache, build = TableCache(), Builds()
    assert cache.get("a", build) is not cache.get("b", build)
    assert build.calls == 2


def test_the_oldest_table_goes_when_there_are_more_than_size():
    cache, build = TableCache(size=2), Builds()
    for key in ("a", "b", "c"):
        cache.get(key, build)
    assert build.calls == 3
    cache.get("b", build)
    cache.get("c", build)
    assert build.calls == 3  # both still held
    cache.get("a", build)
    assert build.calls == 4  # `a` was the oldest, so it was dropped and is built again


def test_asking_again_makes_a_table_the_newest():
    cache, build = TableCache(size=2), Builds()
    cache.get("a", build)
    cache.get("b", build)
    cache.get("a", build)  # `a` is now newer than `b`
    cache.get("c", build)  # so `b` goes
    assert build.calls == 3
    cache.get("a", build)
    assert build.calls == 3
    cache.get("b", build)
    assert build.calls == 4


def test_a_build_that_fails_keeps_nothing_and_leaves_the_cache_usable():
    cache = TableCache()

    def fails() -> CohortTable:
        raise ValueError("no such zone")

    with pytest.raises(ValueError, match="no such zone"):
        cache.get("a", fails)
    build = Builds()
    cache.get("a", build)
    cache.get("a", build)
    assert build.calls == 1


def test_requests_that_arrive_together_share_one_build():
    cache, build = TableCache(), Builds(seconds=0.2)
    with ThreadPoolExecutor(4) as pool:
        tables = list(pool.map(lambda _: cache.get("a", build), range(4)))
    assert build.calls == 1
    assert all(table is tables[0] for table in tables)
