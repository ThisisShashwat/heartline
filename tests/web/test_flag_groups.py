"""The dashboard's two groups of flags say what the report says (T118).

`web/src/flagGroups.ts` keeps its own copy of the titles and sentences of `report.prose.GROUPS`,
since the page is built without Python. This test reads the copy back and compares.
"""

import re
from pathlib import Path

from heartline.report.prose import GROUPS

SOURCE = Path(__file__).parents[2] / "web" / "src" / "flagGroups.ts"
STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')
GROUP = re.compile(r'role: "(\w+)",\s*title: "([^"]*)",\s*what:\s*((?:"[^"]*"\s*\+?\s*)+),')


def typescript_groups() -> list[tuple[str, str, str]]:
    found = []
    for role, title, what in GROUP.findall(SOURCE.read_text(encoding="utf-8")):
        found.append((role, title, "".join(STRING.findall(what))))
    return found


def test_the_dashboard_has_the_reports_groups_in_the_reports_order():
    assert typescript_groups() == list(GROUPS)
