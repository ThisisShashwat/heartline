"""The demo shows the evidence of phase 3 (T119): the flags of the unattended-agent signals fire on
the synthetic autonomous subject, and on neither the human nor the prompted one.

`continuous_coverage` is not among them on purpose: it stays at 24 hours (T106), and the synthetic
autonomous profile has no 24 hour session. The flag that holds the tool constant,
`unbroken_agent_session`, is the one that fires on a long session.
"""

import pytest

from heartline.cohort.evidence import build_evidence_table
from heartline.demo.database import DAYS, build_database
from heartline.durations.base import EngineParams
from heartline.store.connect import connect

NEW_EVIDENCE = ("sparse_prompts", "unbroken_agent_session", "round_the_clock_days")
NEW_CONTEXT = ("agent_tool_only", "ai_coding_only_time")
NEW = NEW_EVIDENCE + NEW_CONTEXT


@pytest.fixture(scope="module")
def sessions_with_evidence(tmp_path_factory):
    """`{subject: {flag: sessions with evidence}}` over the demo's subjects, in UTC: the demo's own
    length of three days, with the first seed only (the shared fixture's day is too short for a
    session of six hours)."""
    folder = tmp_path_factory.mktemp("demo-flags")
    path = folder / "demo.duckdb"
    build_database(path, folder, seeds=(1,), days=DAYS)
    with connect(path, read_only=True) as con:
        table = build_evidence_table(con, EngineParams(tz="UTC"))
    return {
        item.subject: {flag: found.sessions for flag, found in item.counts.items()}
        for item in table.subjects
    }


@pytest.mark.parametrize("flag", NEW)
def test_each_new_flag_fires_on_the_autonomous_subject(sessions_with_evidence, flag):
    assert sessions_with_evidence["autonomous-1"][flag] > 0


@pytest.mark.parametrize("subject", ["human-1", "prompted-1"])
def test_no_new_flag_fires_on_the_human_or_the_prompted_subject(sessions_with_evidence, subject):
    assert {flag: sessions_with_evidence[subject][flag] for flag in NEW} == dict.fromkeys(NEW, 0)


def test_the_predicted_subject_of_the_invented_runs_has_none_either(sessions_with_evidence):
    """It has no `created_at` and no prompt: nothing of what these flags read."""
    assert {flag: sessions_with_evidence["run-predicted"][flag] for flag in NEW} == dict.fromkeys(
        NEW, 0
    )


def test_continuous_coverage_stays_quiet_on_every_demo_subject(sessions_with_evidence):
    found = {s: f["continuous_coverage"] for s, f in sessions_with_evidence.items()}
    assert found == dict.fromkeys(sessions_with_evidence, 0)
