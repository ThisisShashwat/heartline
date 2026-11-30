"""The source features on five sessions worked out by hand.

Heartbeats start at 09:00:00 UTC on 14 November 2023 and the session threshold is 900 s. Each line
is offset, lag (`created_at - time`, "-" is no `created_at`), prompt length, `lineno`, `cursorpos`
and `human_line_changes` ("-" is NULL):

    session 0: the lag at each side of the 60 s line
      0   59  10  -  -  -
      10  60  -   -  -  -
      20  61  5   -  -  -
      30  -   -   -  -  -       no created_at: it counts nowhere in a lag, and counts as a heartbeat
    session 1: an editor
      5000  2  -  10  -  -
      5010  4  -  -   3  -
      5020  3  -  -   -  0       a human line count of 0 is still a field the editor filled in
      5030  5  -  -   -  -
    session 2: a source with no created_at (10000, 10010), nothing else
    session 3: 20000, stored 5 s before its time, a prompt of 3
    session 4: 30000, a prompt stored exactly 60 s after its time

Session 0: lags 59, 60, 61 (three have one): minimum 59, median 60. Under 60 s: only 59, so 1 of 3
  heartbeats with a `created_at`. Prompts with one: offsets 0 (59 s) and 20 (61 s): 1 of 2 is live.
  No editor field on any of the four.
Session 1: lags 2, 4, 3, 5: minimum 2, median 3.5, all four live (1.0), no prompt (NULL). Editor
  fields on 3 of 4 (lineno, cursorpos, a human count of 0).
Session 2: no lag at all, so every lag feature is NULL; no editor field (0.0).
Session 3: lag -5: a heartbeat stored before its time did not wait, so it is live (1.0, and its
  prompt too).
Session 4: lag 60 exactly is not under 60: not live (0.0, and the prompt too).
"""

import pytest

from factories import heartbeat
from features.evaluation import NINE, assert_same, evaluate
from heartline.features.groups import source

NONE = None
BEATS = [
    # offset, lag, prompt, lineno, cursorpos, human line changes
    (0, 59, 10, NONE, NONE, NONE),
    (10, 60, NONE, NONE, NONE, NONE),
    (20, 61, 5, NONE, NONE, NONE),
    (30, NONE, NONE, NONE, NONE, NONE),
    (5000, 2, NONE, 10, NONE, NONE),
    (5010, 4, NONE, NONE, 3, NONE),
    (5020, 3, NONE, NONE, NONE, 0),
    (5030, 5, NONE, NONE, NONE, NONE),
    (10_000, NONE, NONE, NONE, NONE, NONE),
    (10_010, NONE, NONE, NONE, NONE, NONE),
    (20_000, -5, 3, NONE, NONE, NONE),
    (30_000, 60, 7, NONE, NONE, NONE),
]

GOLDEN = [
    {
        "lag_min_s": 59.0,
        "lag_median_s": 60.0,
        "live_heartbeat_share": 1 / 3,
        "live_prompt_share": 0.5,
        "editor_field_share": 0.0,
    },
    {
        "lag_min_s": 2.0,
        "lag_median_s": 3.5,
        "live_heartbeat_share": 1.0,
        "live_prompt_share": None,
        "editor_field_share": 0.75,
    },
    {
        "lag_min_s": None,
        "lag_median_s": None,
        "live_heartbeat_share": None,
        "live_prompt_share": None,
        "editor_field_share": 0.0,
    },
    {
        "lag_min_s": -5.0,
        "lag_median_s": -5.0,
        "live_heartbeat_share": 1.0,
        "live_prompt_share": 1.0,
        "editor_field_share": 0.0,
    },
    {
        "lag_min_s": 60.0,
        "lag_median_s": 60.0,
        "live_heartbeat_share": 0.0,
        "live_prompt_share": 0.0,
        "editor_field_share": 0.0,
    },
]


@pytest.fixture
def golden(con, store):
    store(
        [
            heartbeat(
                time=NINE + at,
                created_at=None if lag is None else NINE + at + lag,
                entity=f"/f{n}.py",
                ai_prompt_length=prompt,
                lineno=lineno,
                cursorpos=cursorpos,
                human_line_changes=human,
            )
            for n, (at, lag, prompt, lineno, cursorpos, human) in enumerate(BEATS)
        ]
    )
    return evaluate(con, source.FEATURES)


def test_there_is_one_row_per_session_in_time_order(golden):
    assert len(golden) == 5


@pytest.mark.parametrize("session", range(5))
def test_each_session_has_the_numbers_worked_out_by_hand(golden, session):
    assert_same(golden[session], GOLDEN[session])


def test_every_source_feature_has_a_golden():
    assert [f.name for f in source.FEATURES] == list(GOLDEN[0])
    assert all(list(row) == list(GOLDEN[0]) for row in GOLDEN)


def test_the_live_line_is_the_plugins_sync_gate():
    # docs/claude-parser-rules.md section 2: at most one sync a minute per session.
    assert source.LIVE_S == 60.0
    live = next(f for f in source.FEATURES if f.name == "live_heartbeat_share")
    assert "less than 60 seconds" in live.definition
