"""Per-session numbers, on a dataset worked out by hand and on generated heartbeats.

The golden dataset starts at 09:00:00 UTC and has seven heartbeats, one entity each, in three
sessions at the default threshold of 900 s:

    offset  project  language  is_write
         0  a        Python    true
        30  a        Python    false
        60  a        Python    true
       400  b        Go        false      gaps 30, 30, 340: session 0, wall 400 s
      1900  a        Python    false      gap 1,500 > 900
      2000  a        Python    false      gap 100: session 1, wall 100 s
     10000  none     none      unknown    gap 8,000 > 900: session 2, one instant
"""

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from factories import TIMEOUTS, heartbeat, heartbeat_lists
from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.sessions.metrics import Share, build_session_report

NINE = 1_699_952_400  # 09:00:00 UTC on 14 November 2023
ROWS = [
    (0, "a", "Python", True),
    (30, "a", "Python", False),
    (60, "a", "Python", True),
    (400, "b", "Go", False),
    (1900, "a", "Python", False),
    (2000, "a", "Python", False),
    (10_000, None, None, None),
]


@pytest.fixture
def report(shared, load):
    load(
        [
            heartbeat(
                time=NINE + at,
                entity=f"/f{n}.py",
                project=project,
                language=language,
                is_write=is_write,
            )
            for n, (at, project, language, is_write) in enumerate(ROWS)
        ]
    )
    return build_session_report(shared, "me", None, EngineParams())


def test_the_spans_and_counts(report):
    assert [
        (s.session, s.start - NINE, s.end - NINE, s.wall_s, s.heartbeats) for s in report.sessions
    ] == [
        (0, 0, 400, 400, 4),
        (1, 1900, 2000, 100, 2),
        (2, 10_000, 10_000, 0, 1),
    ]


def test_the_credit_inside_each_session_under_each_engine(report):
    # Hackatime (cap 120 s): session 0 has gaps 30, 30 and 340, so 30 + 30 + 120 = 180 of 400 s,
    # ratio 0.45. Session 1 has one gap of 100: 100 of 100. Session 2 has no gap.
    # WakaTime (900 s): 30 + 30 + 340 = 400 of 400, and 100 of 100.
    # Wakapi (600 s, a new duration at the change of project, still crediting the gap): 400 and 100.
    credited = {e: [s.credited_s[e] for s in report.sessions] for e in ENGINES}
    assert credited == {
        "hackatime": [180.0, 100.0, 0.0],
        "wakatime": [400.0, 100.0, 0.0],
        "wakapi": [400.0, 100.0, 0.0],
    }
    assert [s.credit_ratio("hackatime") for s in report.sessions] == [0.45, 1.0, None]
    assert [s.credit_ratio("wakatime") for s in report.sessions] == [1.0, 1.0, None]


def test_the_gaps_between_sessions_and_the_totals(report):
    # Between sessions: 1,500 s and 8,000 s. Hackatime credits 120 for each (240), WakaTime and
    # Wakapi credit nothing for a gap past their timeout (900 s and 600 s). Totals: Hackatime
    # 30 + 30 + 120 + 120 + 100 + 120 = 520, and 500 for both of the others.
    by_name = {e.name: e for e in report.engines}
    assert {n: (e.inside_s, e.between_s, e.total_s) for n, e in by_name.items()} == {
        "hackatime": (280.0, 240.0, 520.0),
        "wakatime": (500.0, 0.0, 500.0),
        "wakapi": (500.0, 0.0, 500.0),
    }
    assert by_name["hackatime"].timeout_s == 120.0
    assert by_name["wakatime"].fidelity == "documented"


def test_the_write_ratio_counts_only_heartbeats_that_say(report):
    # Session 0: 2 of 4 write. Session 1: 0 of 2. Session 2: the only heartbeat has no is_write.
    assert [s.write_ratio for s in report.sessions] == [0.5, 0.0, None]
    assert [(s.writes, s.known_writes) for s in report.sessions] == [(2, 4), (0, 2), (0, 0)]


def test_the_project_and_language_mix(report):
    first, second, third = report.sessions
    assert first.projects == [Share("a", 3, 0.75), Share("b", 1, 0.25)]
    assert first.languages == [Share("Python", 3, 0.75), Share("Go", 1, 0.25)]
    assert second.projects == [Share("a", 2, 1.0)]
    assert third.projects == [Share(None, 1, 1.0)]
    assert third.languages == [Share(None, 1, 1.0)]


def test_a_larger_threshold_joins_the_sessions_and_removes_the_between_credit(shared, load):
    # At 2,000 s the gap of 1,500 is inside: sessions 0 and 1 are one of wall 2,000 s. The gap of
    # 8,000 still splits. Hackatime inside: 30 + 30 + 120 + 120 + 100 = 400 of 2,000 s.
    load([heartbeat(time=NINE + at, entity=f"/f{n}.py") for n, (at, *_) in enumerate(ROWS)])
    report = build_session_report(shared, "me", ["hackatime"], EngineParams(), 2000.0)
    assert [(s.start - NINE, s.end - NINE, s.heartbeats) for s in report.sessions] == [
        (0, 2000, 6),
        (10_000, 10_000, 1),
    ]
    assert report.sessions[0].credited_s == {"hackatime": 400.0}
    assert report.sessions[0].credit_ratio("hackatime") == 0.2
    assert (report.engines[0].inside_s, report.engines[0].between_s) == (400.0, 120.0)


def test_the_engines_asked_for_are_the_ones_reported_in_that_order(shared, load):
    load([heartbeat(time=NINE, entity="/a.py")])
    report = build_session_report(shared, "me", ["wakapi", "hackatime", "wakapi"], EngineParams())
    assert [e.name for e in report.engines] == ["wakapi", "hackatime"]
    assert set(report.sessions[0].credited_s) == {"wakapi", "hackatime"}


def test_a_timeout_applies_to_every_engine(shared, load):
    # One gap of 300 s. At a timeout of 200 s Hackatime caps it (200), WakaTime and Wakapi drop it.
    load([heartbeat(time=NINE, entity="/a.py"), heartbeat(time=NINE + 300, entity="/b.py")])
    report = build_session_report(shared, "me", None, EngineParams(timeout_s=200.0))
    assert {e.name: e.inside_s for e in report.engines} == {
        "hackatime": 200.0,
        "wakatime": 0.0,
        "wakapi": 0.0,
    }


def test_an_unknown_engine_is_refused(shared, load):
    load([heartbeat(time=NINE, entity="/a.py")])
    with pytest.raises(ValueError, match="unknown engine 'nope'"):
        build_session_report(shared, "me", ["nope"], EngineParams())


def test_the_scope_reaches_the_sessions_and_the_credit(shared, load):
    # Coding at 0 and 200 s, browsing at 100 s. Under `coding_only` the browsing heartbeat is not
    # there, so the gap is 200 s, it is one session of 200 s at the default threshold and Hackatime
    # credits 120 s of it (the cap), where all three heartbeats credit 100 + 100.
    load(
        [
            heartbeat(time=NINE, entity="/a.py"),
            heartbeat(time=NINE + 100, entity="/b.py", category="browsing"),
            heartbeat(time=NINE + 200, entity="/c.py"),
        ]
    )
    everything = build_session_report(shared, "me", ["hackatime"], EngineParams())
    coding = build_session_report(shared, "me", ["hackatime"], EngineParams(scope="coding_only"))
    assert (everything.sessions[0].heartbeats, everything.sessions[0].credited_s["hackatime"]) == (
        3,
        200.0,
    )
    assert (coding.sessions[0].heartbeats, coding.sessions[0].credited_s["hackatime"]) == (2, 120.0)


@settings(max_examples=25, deadline=None)
@given(
    rows=heartbeat_lists(projects=("a", "b", None)),
    threshold=TIMEOUTS,
    timeout=st.one_of(st.none(), TIMEOUTS),
)
def test_inside_plus_between_is_every_engines_total(shared, load, rows, threshold, timeout):
    assume(rows)  # a subject with no heartbeats is not a subject
    load(rows)
    params = EngineParams(timeout_s=timeout)
    report = build_session_report(shared, "me", None, params, threshold)
    for engine in report.engines:
        credits = ENGINES[engine.name].credits(shared, "heartbeats", params)
        ((total,),) = credits.aggregate("coalesce(sum(credit_s), 0.0)").fetchall()
        assert engine.total_s == total
        assert engine.inside_s == sum(s.credited_s[engine.name] for s in report.sessions)
    for session in report.sessions:
        for engine in report.engines:
            ratio = session.credit_ratio(engine.name)
            assert ratio is None or 0.0 <= ratio <= 1.0
        assert sum(share.heartbeats for share in session.projects) == session.heartbeats
        assert sum(share.heartbeats for share in session.languages) == session.heartbeats
    assert sum(s.heartbeats for s in report.sessions) == len(rows)
