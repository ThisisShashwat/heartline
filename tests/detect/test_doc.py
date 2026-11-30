"""docs/features.md shows the features the detector's default set leaves out and why (T085)."""

import re
from pathlib import Path

from heartline.detect.models import EXCLUDED, PHASE3, READ

PAGE = (Path(__file__).parents[2] / "docs" / "features.md").read_text(encoding="utf-8")


def documented(name: str = "excluded") -> dict[str, str]:
    table = PAGE.split(f"<!-- {name}:start -->", 1)[1].split(f"<!-- {name}:end -->", 1)[0]
    return dict(re.findall(r"^\| `(\w+)` \| (.+) \|$", table, re.MULTILINE))


def test_the_table_is_the_constant():
    assert documented() == EXCLUDED


def test_the_order_is_the_constants():
    assert list(documented()) == list(EXCLUDED)


def test_the_table_of_what_is_read_is_the_constant_in_its_order():
    assert documented("read") == READ
    assert list(documented("read")) == list(READ)


def test_every_feature_of_phase_3_is_in_one_table_of_the_page_and_never_both():
    left, read = set(documented()), set(documented("read"))
    assert not left & read
    assert set(PHASE3) <= left | read
