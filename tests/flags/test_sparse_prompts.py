"""`sparse_prompts`: a Claude session (the rows that share an `ai_session`) with credited work and
few prompts, for each case that fires and the near misses beside it (backlog T105).

A Claude session here is a run of heartbeats `gap` seconds apart. The credit is Hackatime's, inside
the session's own rows: each gap, cut at the 120 s cap, goes to the heartbeat that ends it (the
first row has no gap and no credit). The defaults are 1800 credited seconds at least and at most 2
prompts for each credited hour.

    n rows `gap` apart, credit (n - 1) * gap (gap under the cap)
    31 rows, 60 s: 1800 s, one prompt: 1 / 0.5 h = 2.0 an hour     fires: both lines met exactly
    30 rows, 60 s: 1740 s                                          misses: 60 s short of the credit
    31 rows, 60 s, two prompts: 4.0 an hour                        misses
    91 rows, 100 s, 5 prompts: 9000 s = 2.5 h, 2.0 an hour         fires
    90 rows, 100 s, 5 prompts: 8900 s, 2.022 an hour               misses: just over the rate
    32 rows, 60 s: 1860 s, one prompt: 1.935 an hour               fires
"""

import pytest

from factories import heartbeat
from flags.evaluation import T, run
from heartline.flags.rules import get_flag

BEAT = 100_000  # Claude sessions start this far apart in the cases that store several


def claude(name, count, gap=60, prompts=1, start=0):
    """`count` heartbeats of the Claude session `name`, `gap` apart from offset `start`, the first
    `prompts` of them prompts (a prompt length of 40)."""
    return [
        heartbeat(
            time=T + start + n * gap,
            entity=f"/{name}/f{n}",
            ai_session=name,
            ai_prompt_length=40 if n < prompts else None,
            category="ai coding",
        )
        for n in range(count)
    ]


def put(store, *sessions):
    store([beat for session in sessions for beat in session])


def values(result):
    return [round(row.value, 3) for row in result.evidence]


def test_the_credit_and_the_rate_fire_exactly_on_their_lines_and_miss_beside_them(con, store):
    put(
        store,
        claude("on-the-line", 31, 60, 1),  # 1800 s, 2.0 an hour                       YES
        claude("short", 30, 60, 1, start=BEAT),  # 1740 s: 60 s short of the credit    no
        claude("busy", 31, 60, 2, start=2 * BEAT),  # 4.0 an hour                      no
        claude("rate-edge", 91, 100, 5, start=3 * BEAT),  # 9000 s, 2.0 an hour        YES
        claude("rate-over", 90, 100, 5, start=4 * BEAT),  # 8900 s, 2.022 an hour      no
        claude("longer", 32, 60, 1, start=5 * BEAT),  # 1860 s, 1.935 an hour          YES
    )
    result = run(con, "sparse_prompts")
    assert result.count == 3
    assert values(result) == [2.0, 2.0, 1.935]
    first = con.execute(
        "SELECT seq FROM heartbeats WHERE ai_session = 'on-the-line' ORDER BY time LIMIT 1"
    ).fetchall()
    assert [result.evidence[0].seq] == [row[0] for row in first]  # the session's first row
    assert result.evidence[0].detail == (
        "1 prompt heartbeat in 30.0 credited minutes (2.00 an hour) in one Claude session"
    )
    assert result.evidence[1].detail == (
        "5 prompt heartbeats in 150.0 credited minutes (2.00 an hour) in one Claude session"
    )


def test_a_session_with_no_prompt_is_not_evidence(con, store):
    # A source that reports no prompt at all looks the same: nothing says it had none.
    put(store, claude("none", 40, 60, 0))
    assert run(con, "sparse_prompts").count == 0


def test_rows_with_no_ai_session_are_never_evidence(con, store):
    store(
        [
            heartbeat(
                time=T + n * 60,
                entity=f"/f{n}",
                category="ai coding",
                ai_prompt_length=40 if n == 0 else None,
            )
            for n in range(40)
        ]
    )
    assert run(con, "sparse_prompts").count == 0


def test_two_claude_sessions_in_the_same_hours_are_judged_apart(con, store):
    # One 900 s session would join them; the unit is the Claude session.
    sparse = claude("sparse", 60, 60, 1)  # 59 gaps of 60 s: 3540 s, 1.02 an hour
    busy = claude("busy", 60, 60, 30, start=30)  # 30 prompts in the same minutes: 30.5 an hour
    put(store, sparse, busy)
    result = run(con, "sparse_prompts")
    assert result.count == 1
    assert result.evidence[0].start_time == T
    assert values(result) == [round(1 / (3540 / 3600), 3)]


def test_a_gap_over_the_cap_is_credited_the_cap_only(con, store):
    # 15 rows 60 s apart, one gap of 1000 s, 15 more: 14 + 14 gaps of 60 s (1680 s) and the long
    # one cut to the cap, 120 s: 1800 s, and with a cap of 60 s only 1740 s.
    store(claude("gappy", 15, 60, 1) + claude("gappy", 15, 60, 0, start=14 * 60 + 1000))
    result = run(con, "sparse_prompts")
    assert result.count == 1
    assert values(result) == [2.0]
    assert run(con, "sparse_prompts", {"cap_s": 60.0}).count == 0


def test_the_parameters_are_settings(con, store):
    put(store, claude("a", 31, 60, 2))  # 4.0 an hour over 1800 s
    assert run(con, "sparse_prompts").count == 0
    assert run(con, "sparse_prompts", {"max_per_hour": 4.0}).count == 1
    assert run(con, "sparse_prompts", {"max_per_hour": 4.0, "min_credited_s": 1801.0}).count == 0


def test_the_flag_has_the_three_parameters_with_their_defaults():
    settings = get_flag("sparse_prompts").settings()
    assert settings == {"cap_s": 120.0, "min_credited_s": 1800.0, "max_per_hour": 2.0}


@pytest.mark.parametrize("word", ["prompt", "credited"])
def test_the_detail_gives_the_figures_in_words_a_reviewer_reads(con, store, word):
    put(store, claude("a", 31, 60, 1))
    assert word in run(con, "sparse_prompts").evidence[0].detail
