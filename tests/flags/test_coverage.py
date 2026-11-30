"""The coverage flags: for each, a case that fires and the near misses beside it (backlog T106).

`unbroken_agent_session`: a session at the threshold (900 s unless a case says otherwise) of at
least 6 h whose share of heartbeats with a `lineno`, `cursorpos` or `human_line_changes` is at most
0 (the defaults). A chain is a start and then the gaps after it; chains start 1,000,000 s apart,
far beyond the threshold, and every time is a whole second or a tick (1/1024 s).

    36 gaps of 600 s: 21,600 s = 6 h exactly, 37 heartbeats, no editor field        fires
    35 gaps of 600 s and one a tick short: a tick under 6 h                         misses
    6 h with `lineno` on every heartbeat                                            misses
    6 h with `cursorpos` on one heartbeat of 37 (2.7 percent)                       misses by
      default and fires when the share allowed is raised to 3 percent
    40 gaps of 600 s: 6 h 40 min, with an `ai_session`                              fires
    18 gaps of 600 s, one of 1,000 s, 18 of 600 s: 22,600 s = 6.28 h at a threshold of 1,000 s
      (one session), two sessions of 3 h at 900 s
"""

from itertools import accumulate

import pytest

from factories import heartbeat
from flags.evaluation import TICK, T, run

MILLION = 1_000_000


def chain(start, gaps):
    """Offsets from `T` of a heartbeat at `start` and one after each gap."""
    return list(accumulate(gaps, initial=start))


def put(store, *chains):
    """Store the heartbeats of each `(offsets, fields, each)` chain, every one with its own entity;
    `each(n)` adds fields to the heartbeat at index n."""
    store(
        [
            heartbeat(time=T + at, entity=f"/c{c}/f{n}", **{**fields, **each(n)})
            for c, (offsets, fields, each) in enumerate(chains)
            for n, at in enumerate(offsets)
        ]
    )


def plain(offsets, **fields):
    return offsets, fields, lambda n: {}


def spans(result):
    """`(start, end, value)` of each evidence row, the times as offsets from `T`."""
    return [(row.start_time - T, row.end_time - T, row.value) for row in result.evidence]


def unbroken_chains():
    six_hours = [600] * 36
    return (
        plain(chain(0, six_hours)),  # exactly 6 h, no editor field                            YES
        plain(chain(MILLION, [600] * 35 + [600 - TICK])),  # a tick short                      no
        plain(chain(2 * MILLION, six_hours), lineno=3),  # an editor spoke on every heartbeat   no
        (  # one heartbeat in 37 has a cursor position: 2.7 percent                            no
            chain(3 * MILLION, six_hours),
            {},
            lambda n: {"cursorpos": 5} if n == 7 else {},
        ),
        plain(chain(4 * MILLION, [600] * 40), ai_session="s"),  # 6 h 40 min, an agent         YES
    )


def test_six_hours_with_no_pause_or_editor_fire_and_a_tick_short_or_an_editor_do_not(con, store):
    put(store, *unbroken_chains())
    result = run(con, "unbroken_agent_session")
    assert result.count == 2
    assert spans(result) == [(0, 21_600, 6.0), (4 * MILLION, 4 * MILLION + 24_000, 24_000 / 3600)]
    assert result.evidence[0].detail == (
        "one session of 6.0 h with 37 heartbeats, the longest gap inside it 600.0 s, "
        "0.0 percent of them filled in by an editor"
    )


def test_the_share_of_editor_heartbeats_allowed_is_a_setting(con, store):
    put(store, *unbroken_chains())
    # 1 of 37 is 2.7 percent: over 2 and under 3
    assert run(con, "unbroken_agent_session", {"max_editor_share": 0.02}).count == 2
    result = run(con, "unbroken_agent_session", {"max_editor_share": 0.03})
    assert [start for start, _, _ in spans(result)] == [0, 3 * MILLION, 4 * MILLION]
    assert result.evidence[1].detail.endswith("2.7 percent of them filled in by an editor")


def test_the_span_is_a_setting(con, store):
    put(store, *unbroken_chains())
    # 21,600 - 1/1024 s is 5.99999973 h: under 6 h and over 5.9 h
    result = run(con, "unbroken_agent_session", {"min_hours": 5.9})
    assert [start for start, _, _ in spans(result)] == [0, MILLION, 4 * MILLION]


def test_the_session_threshold_decides_what_a_pause_is(con, store):
    put(store, plain(chain(0, [600] * 18 + [1000] + [600] * 18)))
    assert run(con, "unbroken_agent_session").count == 0  # two sessions of 3 h at 900 s
    merged = run(con, "unbroken_agent_session", threshold_s=1000.0)
    assert spans(merged) == [(0, 22_600, pytest.approx(22_600 / 3600))]
    assert merged.evidence[0].detail.startswith("one session of 6.3 h with 38 heartbeats")


def test_a_source_with_no_editor_fields_at_all_is_evidence(con, store):
    # Claude Code never fills in an editor field, which is the case the flag is for.
    put(store, plain(chain(0, [600] * 40), ai_session="s", category="ai coding"))
    assert run(con, "unbroken_agent_session").count == 1


def test_a_session_of_one_heartbeat_has_no_span_and_is_no_evidence(con, store):
    put(store, plain([0.0]))
    assert run(con, "unbroken_agent_session").count == 0
