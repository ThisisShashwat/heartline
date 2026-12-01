"""What a flag may be, and what the registry of them guarantees (backlog T041)."""

import pytest

from factories import heartbeat
from flags.evaluation import T, run
from heartline.durations.base import EngineParams
from heartline.flags.evaluate import build_flag_report, flag_rows
from heartline.flags.registry import EVIDENCE_COLUMNS, NOT_A_VERDICT, VERDICT_WORDS, Flag, Param
from heartline.flags.rules import all_flags, get_flag

SQL = "SELECT seq, time AS start_time, time AS end_time, 1.0 AS value, 'x' AS detail FROM {rows}"


def flag(**changes):
    fields = {
        "id": "example",
        "description": "Heartbeats that show something.",
        "caveat": "Something innocent does the same.",
        "params": (),
        "sql": SQL,
    }
    return Flag(**{**fields, **changes})


def test_the_registered_flags_have_unique_ids_and_can_be_fetched():
    ids = [f.id for f in all_flags()]
    assert ids == [
        "future_time",
        "late_arrival",
        "whole_second_times",
        "metronomic_cadence",
        "gaps_just_above_cap",
        "continuous_coverage",
        "prompts_without_edits",
        "write_ratio_extreme",
        "single_entity_loop",
        "ai_coding_only_time",
        "sparse_prompts",
        "unbroken_agent_session",
        "round_the_clock_days",
        "agent_tool_only",
    ]
    assert [get_flag(i).id for i in ids] == ids


def test_an_unknown_flag_names_the_ones_there_are():
    with pytest.raises(ValueError, match=r"unknown flag 'nope', available: future_time, late_"):
        get_flag("nope")


@pytest.mark.parametrize("registered", all_flags(), ids=lambda f: f.id)
def test_every_registered_flag_is_phrased_as_evidence(registered):
    for sentence in (registered.description, registered.caveat):
        assert sentence.endswith(".")
        assert "\n" not in sentence
        assert not [word for word in VERDICT_WORDS if word in sentence.lower()]
    assert len(registered.caveat) > 40  # a caveat says something


@pytest.mark.parametrize("registered", all_flags(), ids=lambda f: f.id)
def test_every_registered_flag_returns_the_evidence_columns_and_nothing_on_a_quiet_subject(
    con, store, registered
):
    store([heartbeat(time=T, entity="/quiet", created_at=T + 1.0)])
    rows = flag_rows(
        "heartbeats", EngineParams(), 900.0, registered.sessions, local_time=registered.local_time
    )
    found = con.sql(registered.query(rows, registered.settings()))
    assert tuple(found.columns) == EVIDENCE_COLUMNS
    assert run(con, registered.id).count == 0


JUDGING = ("fr" + "aud", "Che" + "ating", "FAKE", "proves")  # in pieces: registry.VERDICT_WORDS


def test_a_description_or_a_caveat_that_judges_is_refused():
    for word in JUDGING:
        with pytest.raises(ValueError, match="description judges"):
            flag(description=f"Heartbeats that are {word}.")
        with pytest.raises(ValueError, match="caveat judges"):
            flag(caveat=f"This is {word}.")


def test_a_description_is_one_sentence():
    for bad in ("No full stop", "Two lines.\nOf text."):
        with pytest.raises(ValueError, match="one sentence"):
            flag(description=bad)
        with pytest.raises(ValueError, match="one sentence"):
            flag(caveat=bad)


def test_every_registered_flag_says_its_unit_and_where_to_look_next():
    flags = all_flags()
    assert [f.id for f in flags if not f.look_next] == []
    for f in flags:
        # a heartbeat is the evidence unless the flag is about sessions or days, and a Claude
        # session is the one unit that is neither (the heartbeats that share an `ai_session`)
        if f.local_time:
            assert f.unit == "day", f.id
        elif f.sessions:
            assert f.unit == "session", f.id
        else:
            assert f.unit in {"heartbeat", "Claude session"}, f.id
        # it names a column or a setting in code font, or the view of its unit
        assert "`" in f.look_next or f.unit.lower() in f.look_next.lower(), f.id


def test_only_sparse_prompts_looks_at_a_claude_session():
    assert [f.id for f in all_flags() if f.unit == "Claude session"] == ["sparse_prompts"]


def test_a_look_next_that_judges_or_says_what_to_decide_is_refused():
    for word in JUDGING:
        with pytest.raises(ValueError, match="look_next judges"):
            flag(look_next=f"Look at the session: it is {word}.")
    for decision in ("Pay for it.", "Refuse the hours.", "Reject the session.", "Do not approve."):
        with pytest.raises(ValueError, match="what to decide"):
            flag(look_next=f"Open the session. {decision}")
    for bad in ("No full stop", "Two lines.\nOf text."):
        with pytest.raises(ValueError, match="one sentence"):
            flag(look_next=bad)


def test_a_look_next_may_use_the_words_a_decision_word_is_inside_of():
    flag(look_next="Open the session and look at the display of its payload.")


def test_a_unit_is_one_of_the_four():
    with pytest.raises(ValueError, match="the unit is one of heartbeat, session, Claude session"):
        flag(unit="week")
    for unit in ("heartbeat", "session", "Claude session", "day"):
        assert flag(unit=unit).unit == unit


def test_the_sql_uses_the_rows_and_every_parameter_and_nothing_else():
    limit = Param("limit_s", 1.0, "A number of seconds.")
    with pytest.raises(ValueError, match=r"uses .* but the flag has"):
        flag(params=(limit,))  # the SQL never uses {limit_s}
    with pytest.raises(ValueError, match=r"uses .* but the flag has"):
        flag(sql=SQL + " WHERE time > {limit_s}")  # {limit_s} is not a parameter
    flag(params=(limit,), sql=SQL + " WHERE time > {limit_s}")


def test_a_repeated_parameter_or_a_bad_name_is_refused():
    one = Param("limit_s", 1.0, "A number of seconds.")
    with pytest.raises(ValueError, match="repeated: limit_s"):
        flag(params=(one, one), sql=SQL + " WHERE time > {limit_s}")
    with pytest.raises(ValueError, match="lower case"):
        flag(id="Not-Ok")
    with pytest.raises(ValueError, match="lower case"):
        Param("Bad name", 1.0, "A number.")


def test_a_default_outside_the_range_is_refused():
    with pytest.raises(ValueError, match="outside its range"):
        Param("share", 1.5, "A share.", maximum=1.0)


def test_settings_take_an_override_and_check_it():
    f = get_flag("whole_second_times")
    assert f.settings() == {"fraction_share": 0.9, "min_rows": 20.0}
    assert f.settings({"min_rows": 5}) == {"fraction_share": 0.9, "min_rows": 5.0}
    with pytest.raises(ValueError, match=r"no parameter nope .*available: fraction_share, min_"):
        f.settings({"nope": 1.0})
    with pytest.raises(ValueError, match=r"fraction_share must be from 0 to 1, got 1.5"):
        f.settings({"fraction_share": 1.5})
    with pytest.raises(ValueError, match=r"min_rows must be from 1 to inf, got 0"):
        f.settings({"min_rows": 0})
    with pytest.raises(ValueError, match=r"must be from"):
        f.settings({"min_rows": float("nan")})


def test_the_report_refuses_what_the_user_chose_wrongly(con, store):
    store([heartbeat(time=T)])
    with pytest.raises(ValueError, match="unknown flag 'nope'"):
        build_flag_report(con, "me", ["nope"], EngineParams())
    with pytest.raises(ValueError, match="unknown flag 'nope'"):
        build_flag_report(con, "me", None, EngineParams(), overrides={"nope": {}})
    typo = {"late_arrival": {"min_lag": 1}}
    with pytest.raises(ValueError, match="no parameter min_lag"):
        build_flag_report(con, "me", None, EngineParams(), overrides=typo)
    with pytest.raises(ValueError, match="unknown scope"):
        build_flag_report(con, "me", None, EngineParams(scope="nope"))
    with pytest.raises(ValueError, match="no heartbeats for subject 'you'"):
        build_flag_report(con, "you", None, EngineParams())


def test_the_report_lists_every_flag_in_order_or_the_ones_asked_for_once(con, store):
    store([heartbeat(time=T)])
    every = build_flag_report(con, "me", None, EngineParams())
    assert [r.flag.id for r in every.results] == [f.id for f in all_flags()]
    asked = build_flag_report(con, "me", ["late_arrival", "late_arrival"], EngineParams())
    assert [r.flag.id for r in asked.results] == ["late_arrival"]


def test_the_limit_shortens_the_evidence_and_not_the_count(con, store):
    store([heartbeat(time=T + n, entity=f"/f{n}", created_at=T - 1000) for n in range(7)])
    result = run(con, "future_time", limit=3)
    assert result.count == 7
    assert [row.start_time - T for row in result.evidence] == [0, 1, 2]


def test_the_fixed_sentence():
    assert NOT_A_VERDICT == "Flags are evidence for a human reviewer, not verdicts."
