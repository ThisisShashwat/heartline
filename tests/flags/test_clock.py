"""The clock flags: for each, a case that fires and the near miss beside it (backlog T041).

Every time is `T` plus whole seconds, or a tick (1/1024 s) so that a difference at the edge is
exact. Each dataset is small enough that the arithmetic is in the comments.
"""

from factories import heartbeat
from flags.evaluation import TICK, T, import_at, run, seen
from heartline.durations.base import EngineParams


def put(store, *specs):
    """Store a heartbeat for each `(time offset, overrides)` and give each its own entity."""
    store([heartbeat(time=T + at, entity=f"/f{n}", **more) for n, (at, more) in enumerate(specs)])


# --- future_time: time - received_at > tolerance_s (300 s), received_at = created_at or import ---


def test_a_time_after_created_at_fires_and_one_at_the_tolerance_does_not(con, store):
    # created_at is the reference for all but the last two rows:
    #   0:    time T, created_at T + 100      ahead by -100          no
    #   1000: created_at T + 700              ahead by exactly 300   no (it has to be more)
    #   2000: created_at T + 1700 - 1 tick    ahead by 300 + 1 tick  YES
    #   5000: no created_at, import at T+4000 ahead by 1000          YES, against the import
    #   3000: no created_at, import at T+4000 ahead by -1000         no
    put(
        store,
        (0, {"created_at": T + 100}),
        (1000, {"created_at": T + 700}),
        (2000, {"created_at": T + 1700 - TICK}),
        (5000, {}),
        (3000, {}),
    )
    import_at(con, T + 4000)
    result = run(con, "future_time")
    assert result.count == 2
    assert seen(result) == [(2000, 300 + TICK), (5000, 1000.0)]
    first, second = result.evidence
    assert first.detail == "time is 300.0 s after created_at, when the server received it"
    assert second.detail == (
        "time is 1000.0 s after the moment the file that holds it was imported"
    )


def test_the_tolerance_is_a_setting(con, store):
    put(store, (1000, {"created_at": T + 700}), (0, {"created_at": T}))
    assert run(con, "future_time").count == 0  # exactly 300 s ahead is within the default
    result = run(con, "future_time", {"tolerance_s": 299.0})
    assert seen(result) == [(1000, 300.0)]  # and one second under it is not; the row at 0 is 0 s


def test_a_heartbeat_the_server_received_after_its_time_is_not_in_the_future(con, store):
    put(store, (0, {"created_at": T + 86_400}))  # received a day late: late_arrival's business
    assert run(con, "future_time").count == 0


# --- late_arrival: created_at - time > min_lag_s (86,400 s) ---


def test_a_heartbeat_received_over_a_day_late_fires_and_one_exactly_a_day_late_does_not(con, store):
    #   0:    created_at T + 86,400            lag exactly one day    no
    #   10:   created_at T + 10 + 86,400 + 1/1024   a tick over      YES (ai coding)
    #   20:   created_at T + 20 + 259,200, no category                YES (three days)
    #   30:   no created_at                                           no
    #   40:   created_at T + 35 (before its time)                     no
    put(
        store,
        (0, {"created_at": T + 86_400}),
        (10, {"created_at": T + 10 + 86_400 + TICK, "category": "ai coding"}),
        (20, {"created_at": T + 20 + 259_200, "category": None}),
        (30, {}),
        (40, {"created_at": T + 35}),
    )
    result = run(con, "late_arrival")
    assert result.count == 2
    assert seen(result) == [(10, 86_400 + TICK), (20, 259_200.0)]
    first, second = result.evidence
    assert first.detail == "created_at is 24.0 h after time (category ai coding)"
    assert second.detail == "created_at is 72.0 h after time (category none)"


def test_the_smallest_lag_is_a_setting(con, store):
    put(store, (0, {"created_at": T + 3600}), (10, {"created_at": T + 10 + 3599}))
    assert run(con, "late_arrival").count == 0
    assert seen(run(con, "late_arrival", {"min_lag_s": 3599.0})) == [(0, 3600.0)]


# --- whole_second_times: a whole second where >= 0.9 of a source's (>= 20) rows have a fraction ---


def fractional(count, source):
    return [(10 * n + 0.25, {"source_format": source}) for n in range(count)]


def whole(count, source):
    return [(1000 + n, {"source_format": source}) for n in range(count)]


def test_whole_seconds_in_a_source_that_sends_fractions_fire_at_the_share_and_not_below(con, store):
    # hackatime-api: 18 fractional + 2 whole = 20 rows, 18/20 = 0.9, which is enough: the 2 fire.
    # wakatime-cli-json: 17 fractional + 3 whole = 20 rows, 17/20 = 0.85: none fire.
    put(
        store,
        *fractional(18, "hackatime-api"),
        *whole(2, "hackatime-api"),
        *fractional(17, "wakatime-cli-json"),
        *whole(3, "wakatime-cli-json"),
    )
    result = run(con, "whole_second_times")
    assert result.count == 2
    assert seen(result) == [(1000, 0.9), (1001, 0.9)]
    assert result.evidence[0].detail == (
        "time is a whole second, where 90.0 percent of the 20 heartbeats from hackatime-api "
        "have a fraction"
    )


def test_a_source_of_whole_seconds_never_fires(con, store):
    # The Hackatime export cuts every time to a whole second: 20 whole rows, fractional share 0.
    put(store, *whole(20, "hackatime-export"))
    assert run(con, "whole_second_times").count == 0


def test_a_source_with_too_few_rows_does_not_say_what_is_normal(con, store):
    # 9 fractional + 1 whole = 10 rows at 0.9, under the 20 rows the flag wants.
    put(store, *fractional(9, "wakatime-dump"), *whole(1, "wakatime-dump"))
    assert run(con, "whole_second_times").count == 0
    assert run(con, "whole_second_times", {"min_rows": 10.0}).count == 1


def test_each_source_is_judged_by_its_own_rows(con, store):
    # 20 whole rows of one source do not lower the share of another source's 20 fractional rows,
    # and the other source's single whole row fires.
    put(
        store,
        *whole(20, "hackatime-export"),
        *fractional(19, "wakatime-dump"),
        *whole(1, "wakatime-dump"),
    )
    result = run(con, "whole_second_times")
    assert seen(result) == [(1000, 0.95)]


# --- every flag reads the rows the scope and window leave ---


def test_the_window_narrows_the_evidence(con, store):
    put(store, (0, {"created_at": T - 1000}), (100, {"created_at": T - 900}))
    assert run(con, "future_time").count == 2
    narrowed = run(con, "future_time", params=EngineParams(window=(T + 50, T + 500)))
    assert seen(narrowed) == [(100, 1000.0)]  # (T + 100) - (T - 900)
