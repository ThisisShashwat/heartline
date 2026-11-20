"""The file names of a folder of reports (backlog T081).

A subject's name is data, and a file name made of it can hold a path separator, a dot dot, a
Windows device name or nothing at all. So a name is turned into letters and digits joined by
hyphens, behind a fixed `report-`, which also keeps every stem clear of `index`. Two names that
come to the same stem (`a b` and `a-b`) are told apart by a short hash of the whole name.
"""

import hashlib
import re
from collections.abc import Iterable

PREFIX = "report-"
LONGEST = 48  # characters of the name that a stem keeps
NOT_ALLOWED = re.compile(r"[^a-z0-9]+")
HASH_LENGTH = 8


def file_stems(names: Iterable[str]) -> dict[str, str]:
    """A stem for every name, such as `report-alice-smith`: only `a-z`, `0-9` and `-` after the
    prefix, and no two names with one stem. A name is given its plain stem unless an earlier one
    in name order has it, so the same set of names always gets the same stems."""
    stems: dict[str, str] = {}
    taken: set[str] = set()
    for name in sorted(set(names)):
        stem = PREFIX + (_letters(name) or "subject")
        if stem in taken:
            stem += "-" + hashlib.sha256(name.encode()).hexdigest()[:HASH_LENGTH]
        stems[name] = stem
        taken.add(stem)
    return stems


def _letters(name: str) -> str:
    return NOT_ALLOWED.sub("-", name.lower()).strip("-")[:LONGEST].strip("-")
