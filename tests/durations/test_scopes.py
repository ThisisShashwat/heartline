"""The scopes that mirror Hackatime's: the browser list is upstream's and each keeps its rows."""

import re

from durations.reference import HEARTBEATABLE
from factories import EPOCH, heartbeat
from heartline.durations.base import EngineParams
from heartline.durations.hackatime import Hackatime
from heartline.durations.scopes import BROWSER_EDITORS

ENGINE = Hackatime()


def test_the_browser_list_is_the_one_in_heartbeatable_rb():
    found = re.search(r"BROWSER_EDITORS = %w\[(.*?)\]", HEARTBEATABLE.read_text("utf-8"))
    assert found, "heartbeatable.rb no longer defines BROWSER_EDITORS like this"
    assert tuple(found[1].split()) == BROWSER_EDITORS


def rows(*specs):
    """Heartbeats one second apart from (category, editor, project) specs, entity per row."""
    return [
        heartbeat(
            time=EPOCH + n, entity=f"/f{n}.py", category=category, editor=editor, project=project
        )
        for n, (category, editor, project) in enumerate(specs)
    ]


def kept(load, shared, scope, specs):
    """The list positions (from 0) of the heartbeats `scope` keeps."""
    seqs = load(rows(*specs))
    credits = ENGINE.credits(shared, "heartbeats", EngineParams(scope=scope))
    return sorted(seqs.index(seq) for (seq,) in credits.project("owner_seq").fetchall())


# One row per case. 0 and 1 are plain coding and AI coding, 2 is Chrome (the match is on the
# lowercased name), 3 is another category, 4 is the `<<LAST_PROJECT>>` placeholder, 5 has no
# project, 6 is Zen, 7 is `chromeos`, which is not on the list (a whole-name match, not a prefix).
SPECS = [
    ("coding", "vscode", "a"),
    ("ai coding", None, "a"),
    ("coding", "Chrome", "a"),
    ("debugging", "vscode", "a"),
    ("coding", "vscode", "<<LAST_PROJECT>>"),
    ("coding", "vscode", None),
    ("coding", "Zen", "a"),
    ("coding", "chromeos", "a"),
]


def test_excluding_browser_time_drops_only_browsers(load, shared):
    assert kept(load, shared, "excluding_browser_time", SPECS) == [0, 1, 3, 4, 5, 7]


def test_leaderboard_eligible_is_coding_without_browsers_or_the_placeholder(load, shared):
    assert kept(load, shared, "leaderboard_eligible", SPECS) == [0, 1, 5, 7]
