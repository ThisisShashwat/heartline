"""The activity flags: for each, a case that fires and the near misses beside it (backlog T043).

A session here is a run of heartbeats 30 s apart unless said otherwise, and sessions start
100,000 s apart, far beyond the 900 s that ends one. `beats` makes the run and `put` stores several.
`heartbeat()` has `is_write=False` and the category `coding` unless a case says otherwise.
"""

import pytest

from factories import heartbeat
from flags.evaluation import T, run
from heartline.durations.base import EngineParams
from heartline.durations.report import build_report


def beats(count, start=0, gap=30, each=None, **fields):
    """`count` heartbeats from offset `start`, `gap` apart, each with `fields` and, for the one at
    index n, `each(n)` as well."""
    return [(start + n * gap, {**fields, **(each(n) if each else {})}) for n in range(count)]


def put(store, *sessions):
    """Store every heartbeat of every session, session `s` starting at `100,000 * s`. A heartbeat
    that names no entity gets one of its own."""
    store(
        [
            heartbeat(time=T + 100_000 * s + at, **{"entity": f"/s{s}/f{n}", **fields})
            for s, session in enumerate(sessions)
            for n, (at, fields) in enumerate(session)
        ]
    )


def found(result):
    """`(session number, value)` of each evidence row, the session read from its start time."""
    return [(round((row.start_time - T) / 100_000), row.value) for row in result.evidence]


# --- prompts_without_edits: >= 5 prompts (ai_prompt_length > 0) and no line change in a session ---


def test_prompts_with_no_edit_fire_and_a_single_edit_or_a_missing_prompt_does_not(con, store):
    put(
        store,
        beats(5, ai_prompt_length=10),  # 5 prompts, no line changes                          YES
        beats(4, ai_prompt_length=10),  # 4 prompts, one short                                no
        beats(5, ai_prompt_length=10) + beats(1, 200, ai_line_changes=3),  # one edit          no
        # a line change of 0 is not an edit: 5 prompts and two heartbeats that changed nothing YES
        beats(5, ai_prompt_length=10) + beats(1, 200, ai_line_changes=0, human_line_changes=0),
        beats(5, ai_prompt_length=0),  # a prompt of length 0 is not a prompt                  no
        beats(5, ai_prompt_length=10) + beats(1, 200, human_line_changes=1),  # a human edit    no
    )
    result = run(con, "prompts_without_edits")
    assert result.count == 2
    assert found(result) == [(0, 5.0), (3, 5.0)]
    assert result.evidence[0].detail == "5 prompts and no heartbeat with a line change"


def test_the_prompt_count_is_a_setting(con, store):
    put(store, beats(4, ai_prompt_length=10))
    assert run(con, "prompts_without_edits").count == 0
    assert found(run(con, "prompts_without_edits", {"min_prompts": 4})) == [(0, 4.0)]


# --- write_ratio_extreme: >= 30 heartbeats that say, and writes / saying <= 0.02 or >= 0.98 ---


def writes(count, of, start_at=0):
    """`of` heartbeats of which `count` are writes."""
    return beats(of, start_at, each=lambda n: {"is_write": n < count})


def test_almost_all_or_almost_no_writes_fire_and_the_next_step_in_does_not(con, store):
    put(
        store,
        writes(49, 50),  # 49 / 50 = 0.98, which is enough                                      YES
        writes(48, 50),  # 0.96                                                                  no
        writes(1, 50),  # 1 / 50 = 0.02, which is enough                                        YES
        writes(2, 50),  # 0.04                                                                  no
        writes(29, 29),  # 29 heartbeats say: one short of 30                                   no
        writes(30, 30),  # 30 / 30 = 1                                                         YES
        beats(50, is_write=None),  # none says anything                                         no
    )
    result = run(con, "write_ratio_extreme")
    assert result.count == 3
    assert found(result) == [(0, 0.98), (2, 0.02), (5, 1.0)]
    assert result.evidence[0].detail == "49 of 50 heartbeats that say are writes (98.0 percent)"
    assert result.evidence[2].detail == "30 of 30 heartbeats that say are writes (100.0 percent)"


def test_a_heartbeat_with_no_is_write_is_not_counted_in_either_side(con, store):
    # 40 that say (39 writes, ratio 0.975: not enough) and 100 that say nothing, which must not
    # pull the ratio down to 39 / 140 or up
    put(store, writes(39, 40) + beats(100, 2000, is_write=None))
    assert run(con, "write_ratio_extreme").count == 0
    assert found(run(con, "write_ratio_extreme", {"high_share": 0.975})) == [(0, 0.975)]


def test_the_share_boundaries_are_settings(con, store):
    put(store, writes(3, 50))  # 0.06
    assert run(con, "write_ratio_extreme").count == 0
    assert found(run(con, "write_ratio_extreme", {"low_share": 0.06})) == [(0, 0.06)]


# --- single_entity_loop: >= 50 heartbeats with an entity and all of them on one ---


def test_one_entity_fires_and_one_stray_or_one_short_does_not(con, store):
    put(
        store,
        beats(50, entity="/loop.py"),  # 50 of 50                                               YES
        beats(49, entity="/loop.py"),  # 49: one short of 50                                    no
        # 49 on /a.py and one on /b.py: 0.98, not all                                           no
        beats(49, entity="/a.py") + beats(1, 2000, entity="/b.py"),
        # 50 on /x.py and 5 with no entity, which are not counted: 50 of 50                    YES
        beats(50, entity="/x.py") + beats(5, 2000, entity=None),
    )
    result = run(con, "single_entity_loop")
    assert result.count == 2
    assert found(result) == [(0, 1.0), (3, 1.0)]
    assert result.evidence[0].detail == "50 of 50 heartbeats with an entity are on /loop.py"
    assert result.evidence[1].detail == "50 of 50 heartbeats with an entity are on /x.py"


def test_the_share_is_a_setting_and_names_the_most_common_entity(con, store):
    put(store, beats(49, entity="/a.py") + beats(1, 2000, entity="/b.py"))
    assert run(con, "single_entity_loop").count == 0
    result = run(con, "single_entity_loop", {"min_share": 0.98})
    assert found(result) == [(0, 0.98)]
    assert result.evidence[0].detail == "49 of 50 heartbeats with an entity are on /a.py"


def test_a_tie_names_the_entity_that_sorts_last_and_the_same_one_every_time(con, store):
    put(store, beats(25, entity="/a.py") + beats(25, 1000, entity="/b.py"))
    result = run(con, "single_entity_loop", {"min_share": 0.5})
    assert result.evidence[0].detail == "25 of 50 heartbeats with an entity are on /b.py"


# --- ai_coding_only_time: >= 600 credited s (cap 120 s) and all of it from `ai coding` ---


def human_at_ten(n):
    """The tenth heartbeat of a run is `coding` and the rest are `ai coding`."""
    return {"category": "coding" if n == 10 else "ai coding"}


def test_credit_from_ai_coding_alone_fires_and_a_human_second_or_ten_s_short_does_not(con, store):
    put(
        store,
        beats(21, category="ai coding"),  # 20 gaps of 30 s: 600 of 600 credited s            YES
        beats(20, category="ai coding"),  # 19 gaps: 570 credited, under 600                    no
        # one heartbeat is `coding`: the gap into it is its own, so 570 of 600 = 0.95           no
        beats(21, each=human_at_ten),
        # 20 gaps of 600 s, each credited at the 120 s cap: 2,400 of 2,400                    YES
        beats(21, gap=600, category="ai coding"),
    )
    result = run(con, "ai_coding_only_time")
    assert result.count == 2
    assert found(result) == [(0, 1.0), (3, 1.0)]
    assert [row.detail for row in result.evidence] == [
        "600 of 600 credited seconds (100.0 percent) are from ai coding heartbeats",
        "2400 of 2400 credited seconds (100.0 percent) are from ai coding heartbeats",
    ]


def test_the_share_and_the_cap_are_settings(con, store):
    put(store, beats(21, each=human_at_ten), beats(21, gap=600, category="ai coding"))
    assert found(run(con, "ai_coding_only_time", {"min_share": 0.95})) == [(0, 0.95), (1, 1.0)]
    capped = run(con, "ai_coding_only_time", {"cap_s": 60.0, "min_credited_s": 1200.0})
    assert [row.detail for row in capped.evidence] == [
        "1200 of 1200 credited seconds (100.0 percent) are from ai coding heartbeats"
    ]


def test_a_heartbeat_with_no_category_is_not_ai_coding(con, store):
    put(store, beats(21, category=None))
    assert run(con, "ai_coding_only_time").count == 0


def test_the_credited_seconds_are_what_the_hackatime_engine_credits(con, store):
    # one session of 20 gaps of 600 s, so no gap lies between sessions and the engine's total is
    # the session's own credit: 20 * 120 s
    put(store, beats(21, gap=600, category="ai coding"))
    credited = build_report(con, "me", "hackatime", EngineParams()).total.credited_s
    assert credited == 2400.0
    result = run(con, "ai_coding_only_time")
    assert result.evidence[0].detail.startswith(f"{credited:.0f} of {credited:.0f} credited")


@pytest.mark.parametrize("flag_id", ["prompts_without_edits", "write_ratio_extreme"])
def test_a_session_with_one_heartbeat_has_no_evidence(con, store, flag_id):
    put(store, beats(1, ai_prompt_length=10, is_write=True))
    assert run(con, flag_id).count == 0
