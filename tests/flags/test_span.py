"""Narrowing the evidence to a span of time (found in T051): what is reported, not what is judged.

`future_time` over four heartbeats 10 s apart, every one with a `created_at` 1,000 s before its
time (so every one is 1,000 s ahead and is evidence): at T, T+10, T+20 and T+30. A tick is 1/1024 s.

`whole_second_times` over one source of 20 heartbeats, 18 with a fraction and the 2 at T+1000 and
T+1001 whole, so 18/20 = 0.9 have a fraction (the default share) and the 2 whole ones are evidence.
The flag needs 20 rows (`min_rows`) to judge a source, which is why a span has to leave the
judging alone: the one whole heartbeat inside a span is a 1-row source if only that is looked at.
"""

from factories import heartbeat
from flags.evaluation import TICK, T, run, seen
from heartline.durations.base import EngineParams
from heartline.flags.evaluate import build_flag_report
from heartline.flags.report import as_dict, render_markdown


def put_ahead(store):
    store(
        [
            heartbeat(time=T + 10 * n, entity=f"/f{n}", created_at=T + 10 * n - 1000)
            for n in range(4)
        ]
    )


def test_a_span_counts_and_shows_only_the_evidence_that_starts_inside_it(con, store):
    put_ahead(store)
    assert seen(run(con, "future_time")) == [(0, 1000.0), (10, 1000.0), (20, 1000.0), (30, 1000.0)]
    result = run(con, "future_time", span=(T + 10, T + 20))
    assert result.count == 2
    assert seen(result) == [(10, 1000.0), (20, 1000.0)]


def test_both_ends_of_a_span_are_included_and_a_tick_outside_is_not(con, store):
    put_ahead(store)
    assert run(con, "future_time", span=(T + 10, T + 10)).count == 1
    assert run(con, "future_time", span=(T + 10 + TICK, T + 20)).count == 1  # T+10 is out
    assert run(con, "future_time", span=(T + 10, T + 20 - TICK)).count == 1  # T+20 is out


def test_a_span_with_nothing_in_it_has_no_evidence(con, store):
    put_ahead(store)
    result = run(con, "future_time", span=(T + 11, T + 19))
    assert (result.count, result.evidence) == (0, [])


def test_the_limit_is_applied_after_the_span(con, store):
    put_ahead(store)
    result = run(con, "future_time", limit=1, span=(T + 10, T + 30))
    assert result.count == 3  # all of it inside the span
    assert seen(result) == [(10, 1000.0)]  # the first of it, not the first of the subject


def put_source(store):
    fractions = [(10 * n + 0.25, {}) for n in range(18)]
    wholes = [(1000 + n, {}) for n in range(2)]
    store(
        [
            heartbeat(time=T + at, entity=f"/f{n}", source_format="hackatime-api")
            for n, (at, _) in enumerate(fractions + wholes)
        ]
    )


def test_a_span_leaves_what_is_judged_alone_and_a_window_does_not(con, store):
    put_source(store)
    assert run(con, "whole_second_times").count == 2
    # Only the heartbeat at T+1000 is inside the span, and it is still evidence: the source was
    # judged on all 20 of its rows.
    spanned = run(con, "whole_second_times", span=(T + 1000, T + 1000.5))
    assert (spanned.count, seen(spanned)) == (1, [(1000, 0.9)])
    # The window drops the other 19 rows, the source is then 1 row short of 20, and nothing fires.
    windowed = run(con, "whole_second_times", params=EngineParams(window=(T + 1000, T + 1000.5)))
    assert windowed.count == 0


def test_the_report_says_what_its_evidence_is_evidence_of(con, store):
    put_ahead(store)
    both = build_flag_report(con, "me", ["future_time"], EngineParams(), span=(T + 10, T + 20))
    assert as_dict(both)["evidence_span"] == [T + 10, T + 20]
    assert "- evidence: only what starts from " in render_markdown(both)
    none = build_flag_report(con, "me", ["future_time"], EngineParams())
    assert as_dict(none)["evidence_span"] is None
    assert "- evidence:" not in render_markdown(none)
