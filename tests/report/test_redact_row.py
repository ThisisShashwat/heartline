"""The table row of a redacted subject (T081, `redacted_report(..., with_row=True)`).

`alice-smith` of named.py, exported with a salt and read back. The row is the subject's table of
one subject, built from that read-back data like the report is, so it carries the pseudonym and
the credits the report has, and nothing of the stored names, the labels or the unshifted times.
"""

from contextlib import closing

import pytest

from heartline.cohort.columns import credited_name
from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.privacy.export import WEEK_S, Redaction
from heartline.report.redact import redacted_report
from report.named import BASE, REAL_NAMES, SALT, stored


@pytest.fixture(scope="module")
def con():
    with closing(stored()) as connection:
        yield connection


def made(con, redaction=None, params=None, **options):
    return redacted_report(
        con, None, redaction or Redaction(SALT), params or EngineParams(), **options
    )


def test_the_row_is_not_made_unless_it_is_asked_for(con):
    assert made(con).row is None
    assert made(con, with_row=False).row is None


def test_the_row_is_one_subject_the_pseudonym_the_report_has_and_no_label(con):
    done = made(con, with_row=True)
    assert done.row.values("subject") == [done.report.subject]
    assert done.report.subject.startswith("subject-")
    assert done.row.values("label") == [None]
    assert len(done.row.rows) == 1


def test_the_row_has_the_credits_and_the_heartbeats_and_sessions_the_report_has(con):
    done = made(con, with_row=True)
    engines = {e.engine: e.total for e in done.report.hours.engines}
    for engine in ENGINES:
        assert done.row.values(credited_name(engine)) == [pytest.approx(engines[engine].credited_s)]
    assert done.row.values("heartbeats") == [engines["hackatime"].heartbeats]
    assert done.row.values("sessions") == [done.report.sessions.count]


def test_no_stored_name_is_in_the_row(con):
    done = made(con, with_row=True)
    flat = " ".join(str(value) for value in done.row.rows[0]).lower()
    assert [name for name in REAL_NAMES if name in flat] == []


def test_a_shift_moves_the_times_in_the_row_and_the_report_alike_and_not_the_credit(con):
    plain = made(con, with_row=True)
    shifted = made(con, Redaction(SALT, shift_weeks=52), with_row=True)
    first_plain, first_shifted = (made.row.values("first_time")[0] for made in (plain, shifted))
    assert first_shifted - first_plain == 52 * WEEK_S
    assert first_plain == BASE + 9 * 3600
    assert shifted.row.values("credited_s_hackatime") == plain.row.values("credited_s_hackatime")
    assert shifted.row.values("sessions") == plain.row.values("sessions")


def test_a_window_is_given_in_the_stored_times_and_reaches_the_row_in_the_exports(con):
    stored_window = (BASE + 4 * 86_400, BASE + 6 * 86_400)  # only the three heartbeats of tiny-one
    done = made(
        con,
        Redaction(SALT, shift_weeks=1),
        EngineParams(window=stored_window),
        with_row=True,
    )
    assert done.row.values("heartbeats") == [3]
    assert done.row.values("first_time") == [BASE + 4 * 86_400 + 9 * 3600 + WEEK_S]
