"""The timing features on four sessions worked out by hand, then against a plain-loop spec.

The heartbeats start at 09:00:00 UTC on 14 November 2023, one entity each (all `.py`, one project),
and the default session threshold is 900 s. Offsets in seconds:

    session 0:  0, 10, 20, 40, 160, 300, 1000       gaps 10, 10, 20, 120, 140, 700; wall 1,000
    session 1:  5000                                gap into it 4,000 (> 900): one instant
    session 2:  10000, 10060                        gap into it 5,000; one gap of 60; wall 60
    session 3:  20000, 20000, 20000                 gap into it 9,940; two gaps of 0; wall 0

Session 0, the gaps 10, 10, 20, 120, 140, 700 (six, 1,000 s in all):
  credit: Hackatime (cap 120 s) gives each gap min(gap, 120): 10 + 10 + 20 + 120 + 120 + 120 = 400.
    WakaTime (900 s) gives every gap that is under 900, which is all six: 1,000. Wakapi (600 s)
    gives the five under 600 and nothing for the 700 s gap: 300. Ratios over the wall time 1,000:
    0.4, 1.0 and 0.3.
  percentiles, interpolated linearly at position (n - 1) p of the sorted gaps (10, 10, 20, 120, 140,
    700): p50 is 2.5, halfway between 20 and 120: 70. p90 is 4.5, halfway between 140 and 700: 420.
    p99 is 4.95, 95 percent of the way from 140 to 700: 140 + 0.95 x 560 = 672.
  coefficient of variation: the mean is 1,000 / 6 = 166.67; the sum of squares is 100 + 100 + 400 +
    14,400 + 19,600 + 490,000 = 524,600, so the sum of squared deviations is 524,600 - 1,000^2 / 6
    = 357,933.3, the sample variance (over 5) is 71,586.7, the deviation 267.56, the ratio 1.6053.
  capped gaps (at or above 120 s): 120, 140 and 700, three of six: 0.5.
  rate: 6 gaps over 1,000 s = 0.36 per minute (6 x 60 / 1,000).
Session 2: credit 60 under every engine and ratio 1.0; all three percentiles are 60; one gap has no
  deviation (NULL); no gap is capped (0.0); rate 1 x 60 / 60 = 1.
Session 3: wall 0, so ratios and the rate are NULL; percentiles 0; the mean gap is 0, so the
  coefficient of variation is NULL; capped 0.0.
Session 1: one heartbeat, no gaps: everything but the count, the wall (0.0) and the credit (0.0)
  is NULL.
"""

import math
from itertools import pairwise

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from factories import heartbeat, heartbeat_lists
from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.durations.report import subject_relation
from heartline.features.assemble import session_features
from heartline.features.groups import all_features, timing
from heartline.sessions.metrics import build_session_report
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch

NINE = 1_699_952_400  # 09:00:00 UTC on 14 November 2023
OFFSETS = [
    [0, 10, 20, 40, 160, 300, 1000],
    [5000],
    [10_000, 10_060],
    [20_000, 20_000, 20_000],
]
CV_ZERO = math.sqrt((524_600 - 1_000**2 / 6) / 5) / (1_000 / 6)

GOLDEN = [
    {
        "heartbeats": 7,
        "wall_s": 1000.0,
        "credited_s_hackatime": 400.0,
        "credited_s_wakatime": 1000.0,
        "credited_s_wakapi": 300.0,
        "credit_ratio_hackatime": 0.4,
        "credit_ratio_wakatime": 1.0,
        "credit_ratio_wakapi": 0.3,
        "gap_p50_s": 70.0,
        "gap_p90_s": 420.0,
        "gap_p99_s": 672.0,
        "gap_cv": CV_ZERO,
        "capped_gap_fraction": 0.5,
        "rate_per_min": 0.36,
    },
    {
        "heartbeats": 1,
        "wall_s": 0.0,
        "credited_s_hackatime": 0.0,
        "credited_s_wakatime": 0.0,
        "credited_s_wakapi": 0.0,
        "credit_ratio_hackatime": None,
        "credit_ratio_wakatime": None,
        "credit_ratio_wakapi": None,
        "gap_p50_s": None,
        "gap_p90_s": None,
        "gap_p99_s": None,
        "gap_cv": None,
        "capped_gap_fraction": None,
        "rate_per_min": None,
    },
    {
        "heartbeats": 2,
        "wall_s": 60.0,
        "credited_s_hackatime": 60.0,
        "credited_s_wakatime": 60.0,
        "credited_s_wakapi": 60.0,
        "credit_ratio_hackatime": 1.0,
        "credit_ratio_wakatime": 1.0,
        "credit_ratio_wakapi": 1.0,
        "gap_p50_s": 60.0,
        "gap_p90_s": 60.0,
        "gap_p99_s": 60.0,
        "gap_cv": None,
        "capped_gap_fraction": 0.0,
        "rate_per_min": 1.0,
    },
    {
        "heartbeats": 3,
        "wall_s": 0.0,
        "credited_s_hackatime": 0.0,
        "credited_s_wakatime": 0.0,
        "credited_s_wakapi": 0.0,
        "credit_ratio_hackatime": None,
        "credit_ratio_wakatime": None,
        "credit_ratio_wakapi": None,
        "gap_p50_s": 0.0,
        "gap_p90_s": 0.0,
        "gap_p99_s": 0.0,
        "gap_cv": None,
        "capped_gap_fraction": 0.0,
        "rate_per_min": None,
    },
]


def evaluate(con, features=None, params=None, threshold_s=900.0, subject="me"):
    """One dict per session, from `session_features`, fetched while the subject's view exists."""
    with subject_relation(con, subject) as relation:
        found = session_features(
            con, relation, params or EngineParams(), features or timing.FEATURES, threshold_s
        )
        return [dict(zip(found.columns, row, strict=True)) for row in found.fetchall()]


def same(actual, expected):
    if expected is None or actual is None:
        return actual is expected
    return actual == pytest.approx(expected, rel=1e-9, abs=1e-9)


def assert_same(actual: dict, expected: dict):
    wrong = {k: (actual[k], v) for k, v in expected.items() if not same(actual[k], v)}
    assert not wrong, f"(actual, expected) differ for {wrong}"


@pytest.fixture
def golden(con, store):
    beats = [
        heartbeat(time=NINE + at, entity=f"/f{n}.py")
        for n, at in enumerate(at for offsets in OFFSETS for at in offsets)
    ]
    store(beats)
    return evaluate(con)


def test_there_is_one_row_per_session_in_time_order(golden):
    assert [row["session"] for row in golden] == [0, 1, 2, 3]


@pytest.mark.parametrize("session", range(4))
def test_each_session_has_the_numbers_worked_out_by_hand(golden, session):
    assert_same(golden[session], GOLDEN[session])


def test_every_timing_feature_has_a_golden():
    assert [f.name for f in timing.FEATURES] == list(GOLDEN[0])
    assert all(list(row) == list(GOLDEN[0]) for row in GOLDEN)


def test_the_columns_are_the_features_in_order_with_their_types(con, store):
    store([heartbeat(time=NINE)])
    with subject_relation(con, "me") as relation:
        found = session_features(con, relation, EngineParams(), timing.FEATURES)
        assert found.columns == ["session", *(f.name for f in timing.FEATURES)]
        assert [str(t) for t in found.types] == ["BIGINT", *(f.dtype for f in timing.FEATURES)]


def test_a_timeout_in_the_params_is_ignored_so_a_feature_means_one_thing(con, store, golden):
    assert evaluate(con, params=EngineParams(timeout_s=5.0)) == golden


def test_a_lower_threshold_splits_the_sessions_and_the_features_follow(con, store, golden):
    # At 100 s the gaps 120, 140 and 700 of session 0 split it: 0-40 (gaps 10, 10, 20), then 160,
    # 300 and 1000 alone. The 4 heartbeats at 0, 10, 20 and 40 have wall 40 and credit 40.
    rows = evaluate(con, threshold_s=100.0)
    assert [r["heartbeats"] for r in rows[:4]] == [4, 1, 1, 1]
    assert_same(rows[0], {"wall_s": 40.0, "credited_s_hackatime": 40.0, "gap_p50_s": 10.0})


def test_the_scope_narrows_before_sessions_and_gaps_are_measured(con, store):
    # `coding_only` drops the browsing heartbeat at 100, so 0 and 200 are consecutive: one gap of
    # 200 (Hackatime credits 120) and not two of 100.
    store(
        [
            heartbeat(time=NINE, entity="/a.py"),
            heartbeat(time=NINE + 100, entity="/b.py", category="browsing"),
            heartbeat(time=NINE + 200, entity="/c.py"),
        ]
    )
    (row,) = evaluate(con, params=EngineParams(scope="coding_only"))
    assert_same(row, {"heartbeats": 2, "wall_s": 200.0, "credited_s_hackatime": 120.0})
    assert row["gap_p50_s"] == 200.0


def test_the_credit_inside_a_session_is_what_the_session_report_says(con, store, golden):
    report = build_session_report(con, "me", None, EngineParams())
    for row, session in zip(golden, report.sessions, strict=True):
        for name in ENGINES:
            assert row[f"credited_s_{name}"] == session.credited_s[name]


def test_another_subjects_heartbeats_are_left_out(con, store):
    store([heartbeat(time=NINE, entity="/a.py"), heartbeat(time=NINE + 30, entity="/b.py")])
    other = create_import(con, "you", "hackatime-export")
    insert_batch(con, other, "you", [heartbeat(time=NINE + 10, entity="/z.py")])
    assert [r["heartbeats"] for r in evaluate(con)] == [2]
    assert [r["heartbeats"] for r in evaluate(con, subject="you")] == [1]


def test_every_registered_feature_has_a_one_sentence_definition():
    features = all_features()
    assert features
    for feature in features:
        assert ". " not in feature.definition, feature.name
        assert feature.definition[0].isupper(), feature.name


# --- a plain-loop spec on generated heartbeats ------------------------------------------------


def percentile(gaps: list[float], fraction: float) -> float:
    ordered = sorted(gaps)
    position = (len(ordered) - 1) * fraction
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def spec(times: list[float], threshold_s: float) -> list[dict]:
    """The Hackatime-credit and gap features of each session, by a loop over the sorted times."""
    ordered = sorted(times)
    runs = [[ordered[0]]]
    for before, after in pairwise(ordered):
        if after - before > threshold_s:
            runs.append([])
        runs[-1].append(after)
    return [_spec_session(run) for run in runs]


def _spec_session(run: list[float]) -> dict:
    gaps = [after - before for before, after in pairwise(run)]
    wall = run[-1] - run[0]
    mean = sum(gaps) / len(gaps) if gaps else None
    deviation = (
        math.sqrt(sum((g - mean) ** 2 for g in gaps) / (len(gaps) - 1)) if len(gaps) > 1 else None
    )
    credited = sum(min(g, 120.0) for g in gaps)
    return {
        "heartbeats": len(run),
        "wall_s": wall,
        "credited_s_hackatime": credited,
        "credit_ratio_hackatime": credited / wall if wall else None,
        "gap_p50_s": percentile(gaps, 0.5) if gaps else None,
        "gap_p90_s": percentile(gaps, 0.9) if gaps else None,
        "gap_p99_s": percentile(gaps, 0.99) if gaps else None,
        "gap_cv": deviation / mean if deviation is not None and mean else None,
        "capped_gap_fraction": sum(g >= 120.0 for g in gaps) / len(gaps) if gaps else None,
        "rate_per_min": len(gaps) * 60.0 / wall if wall else None,
    }


@settings(deadline=None)
@given(rows=heartbeat_lists(), threshold_s=st.sampled_from([60.0, 120.0, 900.0, 5000.0]))
def test_the_features_equal_a_plain_loop_over_the_sorted_times(shared, load, rows, threshold_s):
    if not rows:
        return
    load(rows)
    expected = spec([row.time for row in rows], threshold_s)
    found = evaluate(shared, params=EngineParams(), threshold_s=threshold_s)
    assert len(found) == len(expected)
    for actual, wanted in zip(found, expected, strict=True):
        assert_same(actual, wanted)
