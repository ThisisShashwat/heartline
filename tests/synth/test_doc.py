"""docs/synthetic.md is held to the profile's constants and to the file the generator writes."""

import json
import random
import re
from pathlib import Path

from heartline.model.time import EPOCH_MAX, EPOCH_MIN
from heartline.synth import ai, autonomous, human, prompted, source
from heartline.synth.generator import DEFAULT_START, MAX_DAYS, NOTE, PROFILES, write_export

DOC = Path(__file__).parents[2] / "docs" / "synthetic.md"
TEXT = DOC.read_text(encoding="utf-8")


def percent(chance: float) -> str:
    return f"{chance * 100:g} percent"


def test_the_marker_in_the_doc_is_the_one_the_generator_writes(tmp_path):
    shown = re.search(r'"synthetic": (\{.*?\n\})', TEXT, re.DOTALL)
    assert shown
    path = tmp_path / "s.json"
    write_export(path, "human", 14, 0)
    written = json.loads(path.read_text(encoding="utf-8"))["export_info"]["synthetic"]
    assert json.loads(shown[1]) == written
    assert written["note"] == NOTE


def test_the_numbers_the_profile_section_states_are_the_constants():
    stated = [
        f"{human.ACTIVITY_GAP_S:g} s on average",
        "one time in a hundred a break of a few minutes follows",
        f"(the median is {human.BREAK_MEDIAN_S / 60:g} minutes)",
        f"{human.THROTTLE_S} s have passed since the last one",
        f"({percent(human.SWITCH_CHANCE)} of the things they do)",
        f"saves ({percent(human.WRITE_CHANCE)})",
        f'debugging" {percent(human.DEBUGGING_CHANCE)} of the time',
        f"{percent(human.WORKED[0])} from Monday to Thursday",
        f"{percent(human.WORKED[4])} on Friday",
        f"{percent(human.WORKED[5])} on Saturday",
        f"{percent(human.WORKED[6])} on Sunday",
    ]
    assert [text for text in stated if text not in TEXT] == []
    assert human.BREAK_CHANCE == 0.01
    assert human.WORKED[:4] == (human.WORKED[0],) * 4


def test_the_arrival_numbers_the_doc_states_are_the_constants():
    stated = [
        f"is stored {source.EDITOR_LAG_S} s after its time",
        f"stored at least {source.AGENT_LAG_MIN_S} s late",
        f"median of {source.AGENT_LAG_EXTRA_MEDIAN_S:g} s",
        f"a sigma of {source.AGENT_LAG_SPREAD}",
    ]
    assert [text for text in stated if text not in TEXT] == []
    assert source.AGENT_EDITOR == ai.EDITOR


def test_the_projects_and_files_are_the_ones_it_names():
    assert sorted(human.PROJECTS) == ["synthetic-api", "synthetic-tools", "synthetic-web"]
    for name in human.PROJECTS:
        assert f"`{name}`" in TEXT
    projects = human.workspace(random.Random(0))
    assert {len(project.files) for project in projects} == {12}
    assert "twelve files each" in TEXT


def test_the_limits_the_doc_states_are_the_code_s():
    assert f"{MAX_DAYS:,}" in TEXT
    assert f"{EPOCH_MIN:,}" in TEXT
    assert f"{EPOCH_MAX:,}" in TEXT
    assert DEFAULT_START.isoformat() in TEXT
    assert DEFAULT_START.strftime("%A") == "Monday"
    assert "a Monday" in TEXT


def test_the_autonomous_and_prompted_numbers_are_the_constants():
    low, high = autonomous.RUN_HOURS
    shortest, longest = autonomous.PROMPT_LENGTH
    fewest, most = prompted.BURST
    least, largest = prompted.HAND_EDIT_LINES
    stated = [
        f"Runs of {low:g} to {high:g} hours",
        f"a median {autonomous.BETWEEN_RUNS_MEDIAN_S / 60:g} minutes after",
        f"{shortest} to {longest:,} characters",
        f"about every {ai.TOOL_GAP_MEDIAN_S:g} s",
        f"(a median {prompted.COMPOSE_MEDIAN_S:g} s)",
        f"10 characters and a median {prompted.PROMPT_EXTRA_LENGTH:g} more",
        f"{fewest} to {most} tool results",
        f"(a median {prompted.REVIEW_MEDIAN_S:g} s)",
        f"edits a file by hand ({least} to {largest} lines)",
    ]
    assert [text for text in stated if text not in TEXT] == []
    # The chances the prose gives as words.
    assert (ai.EDIT_CHANCE, ai.SWITCH_CHANCE, prompted.HAND_EDIT_CHANCE) == (0.5, 0.3, 0.4)
    for words in ("Half change the file", "three in ten are on another file", "four times in ten"):
        assert words in TEXT


def test_the_profiles_the_doc_names_are_the_registry_s():
    for name, profile in PROFILES.items():
        assert f"`{name}`" in TEXT
        assert profile.label in TEXT
