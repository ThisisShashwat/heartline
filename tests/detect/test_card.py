"""docs/model-card.md says what the code does (T089).

Its evaluation block is regenerated from the cohort fixture and compared as text, so a change that
moves a number fails here with the block the card should hold. The features it says a model leaves
out are the keys of `EXCLUDED`, the first paragraph says the baseline is a placeholder trained on
invented data, and the changelog and architecture.md say the same.
"""

import re
from pathlib import Path

import pytest

from card import render, shift_seconds
from heartline.detect.dataset import from_database
from heartline.detect.models import EXCLUDED, feature_names
from heartline.durations.base import EngineParams
from heartline.scoring.model import STATUS
from heartline.store.connect import connect

DOCS = Path(__file__).parents[2] / "docs"
CARD = (DOCS / "model-card.md").read_text(encoding="utf-8").replace("\r\n", "\n")
START, END = "<!-- evaluation:start -->", "<!-- evaluation:end -->"


@pytest.fixture(scope="module")
def tables(cohort):
    with connect(cohort.path, read_only=True) as con:
        data = from_database(con, EngineParams())
        later = from_database(con, EngineParams(), shift_s=shift_seconds())
    return data, later


def test_the_evaluation_block_is_the_evaluation_of_the_cohort(tables):
    assert CARD.count(START) == 1
    assert CARD.count(END) == 1
    held = CARD.split(START)[1].split(END)[0].strip()
    made = render(*tables)
    assert held == made, f"docs/model-card.md is out of date; its block should be:\n\n{made}\n"


def test_the_card_says_how_many_checks_ran_and_that_each_passed():
    block = CARD.split(START)[1].split(END)[0]
    results = re.findall(r"^\| [a-z ]+ \| (pass|fail|skipped) \|", block, re.MULTILINE)
    assert len(results) == 7
    assert set(results) == {"pass"}
    assert "All seven checks pass" in CARD


def test_the_card_gives_the_scores_on_real_data_and_says_what_they_are_not():
    section = CARD.split("## What a score on real data means")[1].split("\n## ")[0]
    for claim in (
        "not a false positive rate",
        "unlabelled",
        "one account and one agent fleet",
        "is invented",
        "identify the tool",
        "not calibrated",
    ):
        assert claim in section


def test_the_card_names_the_table_it_evaluated(tables):
    data, _ = tables
    sessions = f"{data.sessions} sessions"
    assert sessions in CARD
    assert f"none of the {len(feature_names(data.names))} features" in CARD


def test_the_first_paragraph_says_placeholder_and_invented_data():
    first = CARD.split("\n\n")[1]
    assert "trained on invented data" in first
    assert "placeholder" in first
    assert STATUS in first


def test_the_features_it_says_it_leaves_out_are_the_excluded_ones():
    section = CARD.split("## The features it reads and leaves out")[1].split("## Evaluation")[0]
    named = set(re.findall(r"`(\w+)`", section)) & (set(EXCLUDED) | {"prompt_count"})
    assert named == set(EXCLUDED)


def test_the_uses_it_must_not_have_are_listed():
    section = CARD.split("## Uses it must not have")[1].split("##")[0]
    for use in ("pay", "Ranking", "decision about a person"):
        assert use in section


def test_the_changelog_and_architecture_say_the_model_is_a_placeholder():
    changelog = (DOCS.parent / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "placeholder" in changelog
    architecture = (DOCS / "architecture.md").read_text(encoding="utf-8")
    assert "any real detection ability" in architecture.lower()


def test_the_runbook_and_the_card_point_at_each_other():
    runbook = (DOCS / "detector-runbook.md").read_text(encoding="utf-8")
    assert "model-card.md" in runbook
    assert "detector-runbook.md" in CARD
