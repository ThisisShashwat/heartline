"""The file names of a folder of reports (T081): safe whatever the subject is called."""

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from budget import examples
from heartline.report.slugs import HASH_LENGTH, LONGEST, PREFIX, file_stems
from report.hostile import HOSTILE

SAFE = re.compile(r"report-[a-z0-9]+(-[a-z0-9]+)*")
LONGEST_STEM = len(PREFIX) + LONGEST + 1 + HASH_LENGTH
NAMES = st.lists(st.one_of(st.sampled_from(HOSTILE), st.text(max_size=80)), max_size=8, unique=True)


def test_a_plain_name_is_its_own_stem_in_lower_case():
    assert file_stems(["alice", "Bob Smith"]) == {
        "alice": "report-alice",
        "Bob Smith": "report-bob-smith",
    }


@pytest.mark.parametrize(
    "name",
    [
        "../../etc/passwd",
        "..",
        ".",
        "a/b",
        "a\\b",
        "C:\\Windows\\win.ini",
        "con",
        "NUL",
        "",
        "   ",
        "日本語",
        "<script>alert(1)</script>",
        "line\nbreak",
        "x" * 500,
    ],
)
def test_a_name_that_is_a_path_a_device_a_blank_or_not_ascii_is_still_a_plain_file_name(name):
    (stem,) = file_stems([name]).values()
    assert SAFE.fullmatch(stem), stem
    assert len(stem) <= LONGEST_STEM


def test_a_name_with_no_letter_in_it_is_called_subject():
    assert file_stems(["!!!"]) == {"!!!": "report-subject"}


def test_two_names_that_come_to_one_stem_are_told_apart_by_a_hash_of_the_whole_name():
    stems = file_stems(["a b", "a-b", "A B"])
    assert stems["A B"] == "report-a-b"  # name order: 'A B' sorts before 'a b' and 'a-b'
    assert stems["a b"].startswith("report-a-b-")
    assert stems["a-b"].startswith("report-a-b-")
    assert len(set(stems.values())) == 3


def test_a_name_that_is_a_stem_with_a_hash_does_not_take_one_that_is_given():
    first = file_stems(["a b", "a-b"])
    clash = first["a-b"].removeprefix(PREFIX)  # what the second one was called
    stems = file_stems(["a b", "a-b", clash])
    assert len(set(stems.values())) == 3


def test_a_long_name_is_cut_and_never_ends_on_a_hyphen():
    (stem,) = file_stems(["a" * 47 + "!" + "b" * 50]).values()
    assert stem == PREFIX + "a" * 47


@given(NAMES)
@examples(100)
def test_whatever_the_names_are_every_stem_is_safe_and_no_two_are_alike(names):
    stems = file_stems(names)
    assert set(stems) == set(names)
    assert all(SAFE.fullmatch(stem) and len(stem) <= LONGEST_STEM for stem in stems.values())
    assert len(set(stems.values())) == len(names)
    assert not {s.lower() for s in stems.values()} & {"index"}


@given(NAMES, st.randoms())
@examples(50)
def test_the_stems_do_not_depend_on_the_order_the_names_came_in(names, random):
    shuffled = list(names)
    random.shuffle(shuffled)
    assert file_stems(shuffled) == file_stems(names)
