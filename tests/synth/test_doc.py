"""docs/synthetic.md is held to the profile's constants and to the file the generator writes."""

import json
import random
import re
from pathlib import Path

from heartline.model.time import EPOCH_MAX, EPOCH_MIN
from heartline.synth import human
from heartline.synth.generator import DEFAULT_START, MAX_DAYS, NOTE, write_export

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
