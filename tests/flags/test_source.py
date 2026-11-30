"""`agent_tool_only`, a context flag: for each case that fires, the near misses beside it (backlog
T108).

A session here is 30 heartbeats 30 s apart (one session at 900 s), each stored `lag` seconds after
its own time, and sessions start 100,000 s apart. The defaults are a shortest lag of 60 s and 30
heartbeats at least, and no heartbeat with a `lineno`, a `cursorpos` or a `human_line_changes`.

    every lag 60 s                                       fires: exactly on the line
    every lag 61 s                                       fires
    every lag a tick under 60 s                          misses
    one lag of 59 s among the lags of 90 s               misses: the shortest decides
    29 heartbeats                                        misses: one short of 30
    no created_at                                        misses: nothing says when it arrived
    `lineno` on every heartbeat                          misses
    a human line count of 0 on every heartbeat           misses: an editor said it
    one `cursorpos` among 30                             misses
"""

from factories import heartbeat
from flags.evaluation import TICK, T, run
from heartline.flags.rules import all_flags, get_flag

SESSION = 100_000


def group(number, count, lag, each=None, **fields):
    """`count` heartbeats of session `number`, 30 s apart, each stored `lag` s after its time (no
    `created_at` when `lag` is None, `lag(n)` for the n-th when it is a function); `fields` for all
    of them and `each(n)` for the n-th."""
    beats = []
    for n in range(count):
        at = T + number * SESSION + n * 30
        seconds = lag(n) if callable(lag) else lag
        beats.append(
            heartbeat(
                time=at,
                created_at=None if seconds is None else at + seconds,
                entity=f"/s{number}/f{n}",
                **{**fields, **(each(n) if each else {})},
            )
        )
    return beats


def sessions():
    return [
        *group(0, 30, 60),  # on the line                                         YES
        *group(1, 30, 61),  # YES
        *group(2, 30, 60 - TICK),  # a tick under                                   no
        *group(3, 30, None),  # no created_at                                      no
        *group(4, 30, lambda n: 59 if n == 17 else 90),  # the shortest lag is 59   no
        *group(5, 29, 90),  # 29 heartbeats                                         no
        *group(6, 30, 90, lineno=4),  # an editor spoke                             no
        *group(7, 30, 90, human_line_changes=0),  # the editor said 0               no
        *group(8, 30, 90, each=lambda n: {"cursorpos": 2} if n == 29 else {}),  # one editor   no
    ]


def test_a_session_that_waited_a_minute_and_had_no_editor_fires_and_the_near_misses_do_not(
    con, store
):
    store(sessions())
    result = run(con, "agent_tool_only")
    assert [(round((row.start_time - T) / SESSION), row.value) for row in result.evidence] == [
        (0, 60.0),
        (1, 61.0),
    ]
    assert result.evidence[0].detail == (
        "the shortest lag of the 30 heartbeats with a created_at is 60 s and none of the 30 "
        "carries an editor field"
    )


def test_the_parameters_are_settings(con, store):
    store(sessions())
    assert run(con, "agent_tool_only", {"min_lag_s": 61.0}).count == 1
    # with 59 as the line the sessions at 59.999 s and with a shortest lag of 59 s are in too
    assert run(con, "agent_tool_only", {"min_lag_s": 59.0}).count == 4
    assert run(con, "agent_tool_only", {"min_heartbeats": 29.0}).count == 3


def test_it_is_a_context_flag_and_so_is_ai_coding_only_time():
    assert get_flag("agent_tool_only").role == "context"
    assert get_flag("ai_coding_only_time").role == "context"
    context = {flag.id for flag in all_flags() if flag.role == "context"}
    assert context == {"agent_tool_only", "ai_coding_only_time"}


def test_the_caveat_leads_with_the_person_who_prompts_by_hand():
    assert get_flag("agent_tool_only").caveat.startswith("Every session of a person who prompts")
