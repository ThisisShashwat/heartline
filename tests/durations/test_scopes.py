"""The scopes that mirror Hackatime's: the browser list is upstream's and each keeps its rows."""

import re

from durations.reference import HEARTBEATABLE, STATS_CONTROLLER
from factories import EPOCH, heartbeat
from heartline.durations.base import EngineParams
from heartline.durations.hackatime import Hackatime
from heartline.durations.scopes import BROWSER_EDITORS, NO_AI_CODING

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


def test_the_ai_coding_filter_is_the_one_in_the_stats_controller():
    text = STATS_CONTROLLER.read_text("utf-8")
    # The `total_seconds` request: the relation loses `ai coding` rows, then `duration_seconds`.
    assert 'query = query.where.not(category: "ai coding") if no_ai_coding' in text
    assert NO_AI_CODING == "category <> 'ai coding'"


def test_no_ai_coding_drops_ai_coding_and_a_missing_category(load, shared):
    # `where.not(category: "ai coding")` is `category != 'ai coding'`, NULL for a NULL category. So
    # positions 1 (ai coding) and 4 (no category) go, and `AI CODING` in capitals stays: the match
    # is case-sensitive, unlike the `LOWER(category)` of the boundary-aware path.
    specs = [
        ("coding", None, "a"),
        ("ai coding", None, "a"),
        ("debugging", None, "a"),
        ("AI CODING", None, "a"),
        (None, None, "a"),
    ]
    assert kept(load, shared, "no_ai_coding", specs) == [0, 2, 3]


def test_no_ai_coding_acts_before_the_gaps_are_measured(load, shared):
    # Coding at 0, AI coding at 100, coding at 200 (timeout 120). All three: 100 + 100 = 200. With
    # the AI row gone before `LAG` the gap is 200, capped to 120. Dropping it after `LAG` would
    # keep the 100 s gap that ends at 200, which is the third possible answer.
    beats = [
        heartbeat(time=EPOCH + at, entity=f"/f{at}.py", category=category)
        for at, category in ((0, "coding"), (100, "ai coding"), (200, "coding"))
    ]
    load(beats)
    totals = {
        scope: ENGINE.credits(shared, "heartbeats", EngineParams(scope=scope))
        .aggregate("coalesce(sum(credit_s), 0)")
        .fetchall()[0][0]
        for scope in ("all", "no_ai_coding")
    }
    assert totals == {"all": 200.0, "no_ai_coding": 120.0}
