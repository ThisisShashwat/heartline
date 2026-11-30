"""The Markdown and JSON reports of a flag run (backlog T044).

Four heartbeats of `me` on one entity, 30 s apart from T:

- T:    created_at T - 1000, so 1,000 s ahead of when it was stored          (future_time)
- T+30: `ai coding`, created_at two days later                                (late_arrival)
- T+60: created_at T + 60 - 500, 500 s ahead                                  (future_time)
- T+90: created_at one second later, which is nothing

`single_entity_loop` has its minimum lowered to 3 so that all four on `/loop.py` are evidence and
the report shows a changed threshold. The Markdown is a syrupy golden, read through once by hand.
"""

import json

from factories import heartbeat
from flags.evaluation import T
from heartline.durations.base import EngineParams
from heartline.flags.evaluate import build_flag_report
from heartline.flags.report import as_dict, render_json, render_markdown
from heartline.flags.rules import all_flags

LOWERED = {"single_entity_loop": {"min_heartbeats": 3}}


def put_four(store, entity="/loop.py"):
    store(
        [
            heartbeat(time=T, entity=entity, created_at=T - 1000),
            heartbeat(
                time=T + 30, entity=entity, category="ai coding", created_at=T + 30 + 172_800
            ),
            heartbeat(time=T + 60, entity=entity, created_at=T + 60 - 500),
            heartbeat(time=T + 90, entity=entity, created_at=T + 91),
        ]
    )


def report(con, params=None, limit=1, overrides=LOWERED):
    return build_flag_report(con, "me", None, params or EngineParams(), limit, overrides)


def test_the_markdown_report_matches_its_golden(con, store, snapshot):
    put_four(store)
    assert render_markdown(report(con)) == snapshot


def test_a_window_and_a_zone_are_in_the_report_and_narrow_the_evidence(con, store, snapshot):
    put_four(store)
    window = EngineParams(tz="Asia/Kolkata", window=(T + 45, float("inf")))
    narrowed = report(con, window)
    assert render_markdown(narrowed) == snapshot
    counts = {r.flag.id: r.count for r in narrowed.results}
    assert counts["future_time"] == 1  # T + 60 only, the heartbeat at T is before the window
    assert counts["late_arrival"] == 0  # the ai coding heartbeat is at T + 30


def test_the_markdown_starts_with_the_fixed_sentence_and_lists_every_flag(con, store):
    put_four(store)
    text = render_markdown(report(con))
    assert text.startswith(
        "# Flag report\n\nFlags are evidence for a human reviewer, not verdicts.\n\n"
    )
    assert text.endswith("\n")
    assert text.count("\n## `") == len(all_flags())  # a section for each, evidence or none


def test_a_changed_threshold_is_marked_and_an_unchanged_one_is_not(con, store):
    put_four(store)
    text = render_markdown(report(con))
    assert "- `min_heartbeats` = 3 (changed, the default is 50)" in text
    assert "- `min_share` = 1 (default)" in text
    assert "- `tolerance_s` = 300 (default)" in text


def test_a_pipe_in_a_detail_does_not_break_the_table(con, store):
    put_four(store, entity="/a|b.py")
    rows = [
        line
        for line in render_markdown(report(con)).splitlines()
        if line.startswith("| ") and "/a\\|b.py" in line
    ]
    assert rows == [
        "| 2023-11-14 22:13:20 | 1 | 4 of 4 heartbeats with an entity are on /a\\|b.py |"
    ]


def test_the_same_run_gives_the_same_text(con, store):
    put_four(store)
    assert render_markdown(report(con)) == render_markdown(report(con))
    assert render_json(report(con)) == render_json(report(con))


def test_the_json_report_has_the_context_the_settings_and_the_evidence(con, store):
    put_four(store)
    data = as_dict(report(con, EngineParams(scope="coding_only", window=(T, float("inf")))))
    assert json.loads(json.dumps(data)) == data  # plain data: no infinity, nothing to convert
    assert data["note"] == "Flags are evidence for a human reviewer, not verdicts."
    assert data["subject"] == "me"
    assert data["scope"] == "coding_only"
    assert data["window"] == [T, None]
    assert data["session_threshold_s"] == 900.0
    by_id = {entry["id"]: entry for entry in data["flags"]}
    assert len(by_id) == len(all_flags())
    assert by_id["single_entity_loop"]["settings"] == {"min_heartbeats": 3.0, "min_share": 1.0}
    assert by_id["future_time"]["evidence_count"] == 2  # the ai coding row is out of scope
    assert by_id["future_time"]["settings"] == {"tolerance_s": 300.0}


def test_an_unwindowed_report_has_no_window(con, store):
    put_four(store)
    assert as_dict(report(con))["window"] is None
