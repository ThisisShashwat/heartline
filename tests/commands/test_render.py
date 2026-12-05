"""The table every command prints is drawn the same on every platform.

Rich's default box has a heavy header (`┏━┓`, `┃`) and Rich swaps it for a square one on a legacy
Windows console, so the docs, which were captured on Windows, differed from what Linux and macOS
printed, and the tests' `table_rows` helpers, which look for `│`, found no header row there.
"""

import io

import pytest
from rich.console import Console

from heartline.commands.render import table


def drawn(legacy: bool) -> list[str]:
    result = table("title", "a", "b")
    result.add_row("1", "2")
    out = io.StringIO()
    Console(file=out, width=40, legacy_windows=legacy, color_system=None).print(result)
    return out.getvalue().splitlines()


@pytest.mark.parametrize("legacy", [False, True])
def test_the_table_has_square_corners_and_the_same_bars_in_its_header_as_in_its_rows(legacy):
    lines = drawn(legacy)
    assert [line[0] for line in lines[1:]] == ["┌", "│", "├", "│", "└"]


def test_a_console_that_is_legacy_and_one_that_is_not_draw_the_same_table():
    assert drawn(legacy=False) == drawn(legacy=True)
