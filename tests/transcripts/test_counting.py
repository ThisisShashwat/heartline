"""Counting as wakatime-cli counts: lines, prompt lengths with their tag blocks, Go's spaces."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.transcripts.counting import (
    GO_SPACE,
    content_value_lines,
    count_string_lines,
    go_fields,
    go_strip,
    prompt_length,
    prompt_text_length,
)


def test_go_spaces_are_not_pythons():
    # Go's `unicode.IsSpace` has 25 members. Python's `str.isspace` also holds U+001C to U+001F.
    assert len(GO_SPACE) == 25
    assert all(char.isspace() for char in GO_SPACE)
    assert go_strip("\x1chello\x1d") == "\x1chello\x1d"
    assert "\x1chello\x1d".strip() == "hello"
    assert go_strip(f"{chr(0xA0)} {chr(0x3000)}\tx\n") == "x"


def test_fields_split_on_go_spaces_and_drop_empty_runs():
    assert go_fields(f" a  b{chr(0x2003)}c\n") == ["a", "b", "c"]
    assert go_fields("") == []
    assert go_fields("\x1ca") == ["\x1ca"]


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        ("", 1),  # an empty string is one line
        ("one", 1),
        ("one\ntwo", 2),
        ("one\ntwo\n", 3),  # a trailing newline counts one more than the lines shown
        ("\n\n", 3),
        ("a\r\nb", 2),  # only \n counts
    ],
)
def test_a_string_is_one_line_plus_its_newlines(text, lines):
    assert count_string_lines(text) == lines


def test_the_lines_of_a_content_value():
    assert content_value_lines(None) == 0
    assert content_value_lines("a\nb") == 2
    assert content_value_lines("") == 1
    # An array counts the strings and the objects with a string `text`; anything else adds nothing.
    items = ["a\nb", {"type": "text", "text": "c\nd\ne"}, {"type": "image"}, {"text": 5}, 7, None]
    assert content_value_lines(items) == 2 + 3
    assert content_value_lines([]) == 0


@pytest.mark.parametrize(
    ("text", "length"),
    [
        ("Add a health endpoint", 21),
        ("  padded  ", 10),  # the text as given, not trimmed
        ("", 0),
        ("   \n\t", 0),
        ("héllo 😀", 7),  # characters, not bytes: 5 letters, a space, one emoji
        ("hi  ", 4),
        (f"{chr(0xA0)}", 0),  # a no-break space is a space to Go
        ("\x1c", 1),  # but a file separator is not
    ],
)
def test_a_prompt_without_tags_counts_every_character_unless_it_is_only_spaces(text, length):
    assert prompt_length(text) == length
    assert prompt_text_length(text) == length


@pytest.mark.parametrize(
    ("text", "length", "why"),
    [
        ("<system-reminder>read this</system-reminder>", 0, "only a tag block"),
        ("<system-reminder>read this</system-reminder>\n\nfix the bug", 11, "the text after it"),
        (
            "  <ide_selection>x</ide_selection> hi ",
            2,
            "the leading spaces and the rest are trimmed",
        ),
        ("<a>1</a><b>2</b> text", 4, "two blocks in a row"),
        ("<a>1</a> <b>2</b>\n  text here  ", 9, "the final trim removes the spaces around it"),
        ("<br/> after", 5, "a self-closing tag"),
        ('<tag attr="x">body</tag> tail', 4, "attributes after the name"),
        # After the first block: `and <b>2</b> inside` = 3 + 1 + 8 + 1 + 6 = 19 characters.
        ("<a>1</a> and <b>2</b> inside", 19, "a block that is not leading stays in the text"),
        ("<a>unclosed", 0, "no closing tag"),
        ("<>", 0, "an empty tag"),
        ("< >x", 0, "a tag that is only space"),
        ("</a> text", 0, "a closing tag with no opener"),
        ("< / >", 0, "a slash and nothing else"),
        ("<", 0, "no `>`"),
        ("<a>1</a>", 0, "nothing left after the block"),
        ("<a>1</a>   ", 0, "only spaces left"),
        ("<a>x</a><b>unclosed", 0, "the second block cannot be taken off"),
        ("<a/ >", 0, "the tag text trims to `a/`, which is self-closing, and nothing is left"),
        ("<b>x</b>y", 1, "no space between the block and the text"),
    ],
)
def test_leading_tag_blocks_are_taken_off_before_counting(text, length, why):
    assert prompt_text_length(text) == length, why


def test_a_tag_name_ends_at_the_first_space_and_a_trailing_slash_is_removed():
    # `<tag/>` is self-closing, and `<tag />` too: the tag text is `tag /`, which ends in a slash.
    assert prompt_text_length("<tag /> kept") == 4
    assert prompt_text_length("<tag/> kept") == 4


@given(st.text(max_size=60))
def test_the_length_of_a_prompt_never_exceeds_the_text_and_is_never_negative(text):
    assert 0 <= prompt_text_length(text) <= len(text)


@given(
    st.text(
        alphabet=st.characters(blacklist_characters="<", blacklist_categories=("Cs",)), max_size=40
    )
)
def test_text_that_does_not_start_with_a_tag_counts_as_prompt_length(text):
    assert prompt_text_length(text) == prompt_length(text)
