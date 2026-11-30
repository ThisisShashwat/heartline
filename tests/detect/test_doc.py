"""docs/features.md shows the features the detector's default set leaves out and why (T085)."""

import re
from pathlib import Path

from heartline.detect.models import EXCLUDED

PAGE = (Path(__file__).parents[2] / "docs" / "features.md").read_text(encoding="utf-8")


def documented() -> dict[str, str]:
    table = PAGE.split("<!-- excluded:start -->", 1)[1].split("<!-- excluded:end -->", 1)[0]
    return dict(re.findall(r"^\| `(\w+)` \| (.+) \|$", table, re.MULTILINE))


def test_the_table_is_the_constant():
    assert documented() == EXCLUDED


def test_the_order_is_the_constants():
    assert list(documented()) == list(EXCLUDED)
