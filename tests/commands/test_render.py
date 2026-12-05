"""The table every command prints is drawn the same on every platform.

Rich's default box has a heavy header (`┏━┓`, `┃`) and Rich swaps it for a square one on a legacy
Windows console, so the docs, which were captured on Windows, differed from what Linux and macOS
printed, and the tests' `table_rows` helpers, which look for `│`, found no header row there.

A table never cuts a cell either: where Rich would, each row is a block of its own. At 80 columns
`sessions` printed `2024…` for a time and `(0.8…` for a ratio, and `compare` cut the numbers of its
columns, which a reader cannot tell from the whole value.
"""

import io

import pytest
from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from heartline.commands.render import console, plain, table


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


BOX_CHARS = "┌┐└┘├┤┬┴┼│─"
START = "2024-01-12 15:56:16"
RATIO = "3019.000 (0.80)"
TOOLS = "synthetic-tools 70% +1"
LONG_WORD = "/home/synthetic/synthetic-web/src/billing/a_file_name_longer_than_the_window.py"
WORDS = "hackatime credited the timeout instead of the longer gap, wakatime credited the whole gap"


def draw(result, width):
    out = io.StringIO()
    Console(file=out, width=width, legacy_windows=False, color_system=None).print(result)
    return out.getvalue()


def words(drawn_):
    """What a drawing says: its box taken away, its line breaks and runs of spaces made one."""
    return " ".join(drawn_.translate(str.maketrans(BOX_CHARS, " " * len(BOX_CHARS))).split())


def sessions_table():
    result = table("subject demo", "#", "start (UTC)", "hackatime s (ratio)", "project")
    result.add_row("30", START, RATIO, TOOLS)
    result.add_row("29", "2024-01-12 13:37:43", "5506.000 (0.74)", "synthetic-tools 86% +1")
    return result


def test_a_table_that_fits_is_drawn_as_rich_draws_it():
    ours = sessions_table()
    theirs = Table(title="subject demo", title_justify="left", box=box.SQUARE)
    for column in ours.columns:
        theirs.add_column(column.header)
    for row in zip(*(column.cells for column in ours.columns), strict=True):
        theirs.add_row(*row)
    theirs_trimmed = "".join(line.rstrip() + "\n" for line in draw(theirs, 120).splitlines())
    assert draw(ours, 120) == theirs_trimmed  # but for the spaces Rich pads the title with
    assert draw(ours, 120).count("┌") == 1


def test_a_table_that_only_wraps_at_spaces_stays_a_table():
    result = table(None, "what happened")
    result.add_row(WORDS)
    drawn_ = draw(result, 40)
    assert drawn_.count("┌") == 1
    assert words(drawn_) == f"what happened {WORDS}"


def test_a_table_that_would_cut_a_cell_is_one_block_per_row_with_every_cell_whole():
    drawn_ = draw(sessions_table(), 50)
    assert "…" not in drawn_
    assert not set(BOX_CHARS) & set(drawn_)
    blocks = drawn_.split("\n\n")
    assert blocks[0].splitlines() == [
        "subject demo",
        "#                    30",
        f"start (UTC)          {START}",
        f"hackatime s (ratio)  {RATIO}",
        f"project              {TOOLS}",
    ]
    assert "2024-01-12 13:37:43" in blocks[1]
    assert "5506.000 (0.74)" in blocks[1]


def test_a_block_has_no_space_at_the_end_of_a_line():
    lines = draw(sessions_table(), 50).splitlines()
    assert all(line == line.rstrip() for line in lines)


def test_the_same_table_is_a_table_in_a_window_wide_enough():
    assert draw(sessions_table(), 50).count("┌") == 0
    assert draw(sessions_table(), 120).count("┌") == 1


def test_a_value_longer_than_the_window_is_folded_and_not_cut():
    result = table(None, "entity", "time")
    result.add_row(plain(LONG_WORD), "1")
    drawn_ = draw(result, 40)
    assert "…" not in drawn_
    folded = "".join(line[len("entity  ") :] for line in drawn_.splitlines() if line)
    assert LONG_WORD in folded.replace("time  1", "")


def test_a_cell_that_holds_brackets_is_shown_as_it_is_in_a_block():
    result = table(None, "file", "other column that is wide")
    result.add_row(plain("[x] notes.md"), "a value that is long enough to cut the table")
    drawn_ = draw(result, 30)
    assert "…" not in drawn_
    assert "[x] notes.md" in drawn_


def test_a_value_with_an_ellipsis_of_its_own_is_not_taken_for_a_cut():
    result = table(None, "note", "other")
    result.add_row(plain("a…b"), "x")
    drawn_ = draw(result, 40)
    assert drawn_.count("┌") == 1
    assert "a…b" in drawn_


def range_table(nowrap):
    """The table `import` prints, a row of seven columns."""
    names = ("file", "format", "read", "inserted", "duplicate", "rejected", "time range (UTC)")
    result = table("Imported", *names, nowrap=nowrap)
    result.add_row("demo.json", "synthetic", "1883", "1883", "0", "0", RANGE)
    return result


RANGE = "2024-01-01 08:36:33Z to 2024-01-12 16:58:57Z"


def test_a_column_that_does_not_wrap_is_never_split_at_a_space():
    """Without it the time range of `import` was five lines in a cell at 80 columns."""
    narrow = draw(range_table(()), 80)
    assert RANGE not in narrow
    assert "…" not in narrow  # wrapped, which Rich does at a space, and not cut
    kept = draw(range_table(("time range (UTC)",)), 80)
    assert "┌" not in kept
    assert f"time range (UTC)  {RANGE}" in kept.splitlines()


def test_a_column_that_does_not_wrap_is_a_column_where_the_window_is_wide_enough():
    assert draw(range_table(("time range (UTC)",)), 160) == draw(range_table(()), 160)
    assert draw(range_table(("time range (UTC)",)), 160).count("┌") == 1


def test_a_column_that_does_not_wrap_leaves_the_wrapping_to_the_ones_that_do():
    result = table(None, "time", "detail", nowrap=("time",))
    result.add_row("2024-01-12 15:56:16", "a detail that is a sentence and wraps at its spaces")
    drawn_ = draw(result, 50)
    assert drawn_.count("┌") == 1
    assert "2024-01-12 15:56:16" in drawn_
    assert "…" not in drawn_


def test_the_title_of_a_table_is_not_padded_to_the_width_of_the_table():
    """Rich pads the title to the table's width, a run of spaces after a word."""
    result = table("Imported", "file", "read")
    result.add_row("demo.json", "1883")
    lines = draw(result, 60).splitlines()
    assert lines[0] == "Imported"
    assert all(line == line.rstrip() for line in lines)


HEADING = (
    "hackatime (reference-sql, timeout 120 s) against wakatime (documented, timeout 900 s), "
    "subject demo"
)


def printed(capsys, monkeypatch, columns, value):
    monkeypatch.setenv("COLUMNS", str(columns))
    console().print(value)
    return capsys.readouterr().out.splitlines()


@pytest.mark.parametrize("columns", [30, 40, 80, 129])
def test_a_sentence_is_wrapped_at_the_window_and_leaves_no_space_at_a_line_end(
    capsys, monkeypatch, columns
):
    """Rich wrapped it at a space and kept the space: `... (documented, ⏎900 s)`."""
    lines = printed(capsys, monkeypatch, columns, plain(HEADING))
    assert " ".join(" ".join(lines).split()) == HEADING
    assert all(line == line.rstrip() and len(line) <= columns for line in lines)
    assert (len(lines) == 1) == (len(HEADING) <= columns)


def test_a_sentence_keeps_its_own_line_breaks_and_blank_lines(capsys, monkeypatch):
    assert printed(capsys, monkeypatch, 80, plain("one\n\ntwo")) == ["one", "", "two"]


def test_a_sentence_keeps_a_word_longer_than_the_window_whole(capsys, monkeypatch):
    lines = printed(capsys, monkeypatch, 30, plain(f"opened {LONG_WORD} first"))
    assert LONG_WORD in lines
    assert all(line == line.rstrip() for line in lines)


def test_a_text_with_a_style_of_its_own_is_left_to_rich(capsys, monkeypatch):
    lines = printed(capsys, monkeypatch, 30, Text("a " * 20, style="bold"))
    assert len(lines) > 1  # wrapped by Rich, which still leaves its space


def test_a_table_printed_through_the_console_is_still_a_table(capsys, monkeypatch):
    lines = printed(capsys, monkeypatch, 80, sessions_table())
    assert lines[1].startswith("┌")


def test_a_cut_is_found_when_the_data_has_an_ellipsis_too():
    result = table(None, "note", "entity", "other column that is wide")
    result.add_row(plain("a…b"), plain(LONG_WORD), "a value that is long enough to cut the table")
    drawn_ = draw(result, 50)
    assert not set(BOX_CHARS) & set(drawn_)
    assert "a…b" in drawn_
    assert drawn_.count("…") == 1
    assert LONG_WORD in "".join(drawn_.split())


def test_a_table_without_rows_is_a_table():
    assert draw(table(None, "a", "b"), 3).count("┌") == 1
