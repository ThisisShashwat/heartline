"""The Wakapi engine: goldens traced by hand against the Go loop, then the literal port of it.

Every golden has its trace in a comment, written before the expected value and in the terms of the
Go loop: `dur` is the gap from the end of the duration being extended, which is where the previous
heartbeat was.
"""

import re
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import accumulate, zip_longest
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

import heartline.durations.wakapi as wakapi_module
from durations.wakapi_port import get_live
from factories import (
    EPOCH,
    KOLKATA,
    KOLKATA_MIDNIGHT,
    TICK,
    TIMEOUTS,
    ZONES,
    dyadic_gaps,
    dyadic_times,
    heartbeat,
    literal,
)
from heartline.durations.base import CREDIT_COLUMNS, EngineParams
from heartline.durations.render import render
from heartline.durations.scoped import quote_identifier
from heartline.durations.wakapi import Wakapi

ENGINE = Wakapi()
# Each example builds a table, runs the engine up to three times and runs the port, so a slow
# moment on a busy machine must not fail one that is correct.
NO_DEADLINE = settings(deadline=None)
WIDE = "wide_heartbeats"
COLUMNS = (
    "seq, time, type, entity, project, language, editor, operating_system, machine, category, "
    "ai_model, branch"
)


@pytest.fixture(scope="module")
def load_wide(shared):
    """`load_wide(heartbeats)` stores the columns the Wakapi engine reads and returns their `seq`s.

    Faster than `load` (no dedupe, no 28-column key), and stored in reverse of `seq` so an engine
    that forgets the tie-break puts equal times in storage order and fails.
    """
    shared.execute(
        f"CREATE TABLE {WIDE} (seq BIGINT, time DOUBLE, type VARCHAR, entity VARCHAR, "
        "project VARCHAR, language VARCHAR, editor VARCHAR, operating_system VARCHAR, "
        "machine VARCHAR, category VARCHAR, ai_model VARCHAR, branch VARCHAR)"
    )
    names = COLUMNS.split(", ")[2:]  # after seq and time, which are numbers

    def load_rows(rows):
        shared.execute(f"DELETE FROM {WIDE}")
        if rows:
            values = ", ".join(
                f"({seq}, {row.time!r}, {', '.join(literal(getattr(row, name)) for name in names)})"
                for seq, row in reversed(list(enumerate(rows, 1)))
            )
            shared.execute(f"INSERT INTO {WIDE} VALUES {values}")
        return list(range(1, len(rows) + 1))

    return load_rows


def beats(*specs, **common):
    """Heartbeats from offsets from EPOCH, or (offset, overrides) pairs. Each has its own entity."""
    out = []
    for n, spec in enumerate(specs):
        offset, own = spec if isinstance(spec, tuple) else (spec, {})
        fields = {"entity": f"/f{n}.py", **common, **own}
        out.append(heartbeat(time=EPOCH + offset, **fields))
    return out


def table(load_wide, shared, rows, **params):
    """The seqs and the credit table of `rows` under the engine."""
    seqs = load_wide(rows)
    return seqs, ENGINE.credits(shared, WIDE, EngineParams(**params))


def rows_of(credits):
    """(seq, owner_seq, prev_seq, gap_s, credit_s, outcome) in the order the engine walks."""
    ordered = credits.order("time, seq")
    return ordered.project("seq, owner_seq, prev_seq, gap_s, credit_s, outcome").fetchall()


def total(credits):
    return credits.aggregate("coalesce(sum(credit_s), 0)").fetchall()[0][0]


def test_the_columns_are_the_contract(load_wide, shared):
    _, credits = table(load_wide, shared, beats(0, 10))
    assert tuple(credits.columns) == CREDIT_COLUMNS


def test_the_default_timeout_is_ten_minutes_and_the_label_says_where_it_comes_from():
    assert ENGINE.default_timeout_s == 600.0
    assert ENGINE.fidelity == "reference-code"
    assert "literal port" in ENGINE.description


def test_a_gap_equal_to_the_timeout_is_not_credited(load_wide, shared):
    # Heartbeats at 0, 30, 90, 690 and 700, timeout 600. Trace of the loop:
    #   30:  dur 30 < 600, D1.duration = 30, same hash, joins.
    #   90:  dur = 90 - (0 + 30) = 60, D1.duration = 90.
    #   690: dur = 690 - (0 + 90) = 600. `600 < 600` is false, so the padding of 0 is added and
    #        `dur >= timeout` starts D2 at 690.
    #   700: dur = 10, D2.duration = 10.
    # Credits 0, 30, 60, 0, 10 = 100, which is the two durations 90 and 10.
    s, credits = table(load_wide, shared, beats(0, 30, 90, 690, 700))
    assert rows_of(credits) == [
        (s[0], s[0], None, None, 0.0, "first"),
        (s[1], s[0], s[0], 30.0, 30.0, "joined"),
        (s[2], s[1], s[1], 60.0, 60.0, "joined"),
        (s[3], s[2], s[2], 600.0, 0.0, "dropped"),
        (s[4], s[3], s[3], 10.0, 10.0, "joined"),
    ]
    assert total(credits) == 100.0


@pytest.mark.parametrize(
    ("timeout", "credited"), [(599.0, 0.0), (600.0, 0.0), (601.0, 600.0)], ids=lambda n: f"{n:g}"
)
def test_the_boundary_is_strict_at_any_timeout(load_wide, shared, timeout, credited):
    # One gap of 600 s: it credits itself only when the timeout is above it.
    _, credits = table(load_wide, shared, beats(0, 600), timeout_s=timeout)
    assert total(credits) == credited


def test_a_change_of_project_cuts_the_duration_but_the_gap_is_still_credited(load_wide, shared):
    # a at 0 and 100, b at 200 and 250. Trace:
    #   100: dur 100, D1.duration = 100.
    #   200: dur = 200 - (0 + 100) = 100 < 600, so D1.duration = 200 first; the hash differs, so D2
    #        (project b) starts at 200.
    #   250: dur = 50, D2.duration = 50.
    # The 100 s gap to b is credited to D1, which is project a: a has 200 and b has 50.
    rows = beats((0, {"project": "a"}), (100, {"project": "a"}), 200, 250)
    rows[2] = rows[2].model_copy(update={"project": "b"})
    rows[3] = rows[3].model_copy(update={"project": "b"})
    s, credits = table(load_wide, shared, rows, group_by=("project",))
    assert credits.order("time, seq").project(
        "seq, owner_seq, project, credit_s, outcome"
    ).fetchall() == [
        (s[0], s[0], "a", 0.0, "first"),
        (s[1], s[0], "a", 100.0, "joined"),
        (s[2], s[1], "a", 100.0, "split"),
        (s[3], s[2], "b", 50.0, "joined"),
    ]


def test_local_midnight_cuts_the_duration_and_the_gap_across_it_is_lost(load_wide, shared):
    # Kolkata midnight is 1,699,986,600. Heartbeats 60 and 30 s before it and 30 and 90 s after.
    #   -30: same Kolkata day, dur 30.
    #   +30: another local day, so dur = 0 whatever the gap, D1 gets 0 and D2 starts.
    #   +90: dur = 60.
    # In Kolkata 30 + 0 + 60 = 90. In UTC all four are the 14th (18:30 UTC), so 30 + 60 + 60 = 150.
    rows = [
        heartbeat(time=KOLKATA_MIDNIGHT + at, entity=f"/f{n}.py")
        for n, at in enumerate((-60, -30, 30, 90))
    ]
    _, kolkata = table(load_wide, shared, rows, tz=KOLKATA)
    assert [row[3:] for row in rows_of(kolkata)] == [
        (None, 0.0, "first"),
        (30.0, 30.0, "joined"),
        (60.0, 0.0, "split"),
        (60.0, 60.0, "joined"),
    ]
    assert total(kolkata) == 90.0
    _, utc = table(load_wide, shared, rows, tz="UTC")
    assert total(utc) == 150.0


def test_an_unknown_zone_is_refused_as_it_is_for_a_day_group(load_wide, shared):
    load_wide(beats(0, 10))
    with pytest.raises(ValueError, match="unknown time zone 'Mars/Olympus'"):
        ENGINE.credits(shared, WIDE, EngineParams(tz="Mars/Olympus"))


@pytest.mark.parametrize(
    ("own", "kept"),
    [
        ({"type": "app", "category": "ai coding"}, False),
        ({"type": "app", "category": "coding"}, True),
        ({"type": "file", "category": "ai coding"}, True),
        ({"type": "app", "category": None}, True),
        ({"type": None, "category": "ai coding"}, True),
        ({"type": "App", "category": "ai coding"}, True),
    ],
    ids=["app+ai coding", "app+coding", "file+ai coding", "app, no category", "no type", "App"],
)
def test_only_app_with_ai_coding_is_dropped_before_the_loop(load_wide, shared, own, kept):
    # The middle heartbeat is dropped only for (app, ai coding), an exact match, and the others
    # keep their row. Dropped, the loop sees 0 and 200 and there is one gap of 200.
    s, credits = table(load_wide, shared, beats(0, (100, own), 200))
    assert credits.count("seq").fetchall() == [(3 if kept else 2,)]
    assert (s[1] in [row[0] for row in rows_of(credits)]) is kept


def test_a_dropped_heartbeat_does_not_split_the_gap_around_it(load_wide, shared):
    # Without the (app, ai coding) heartbeat at 100 the loop reads 0 and 200: dur 200 < 600, so
    # D1.duration = 200 and the second row is `joined`, the gap measured across the dropped one.
    s, credits = table(
        load_wide, shared, beats(0, (100, {"type": "app", "category": "ai coding"}), 200)
    )
    assert rows_of(credits) == [
        (s[0], s[0], None, None, 0.0, "first"),
        (s[2], s[0], s[0], 200.0, 200.0, "joined"),
    ]


# `NewDurationFromHeartbeat` keeps the last one or two dot-separated parts of the file name, the
# name being what follows the last / or \. Ten seconds apart and nothing else different, two
# heartbeats are in one duration exactly when their extensions are equal.
EXTENSIONS = [
    ("/a.py", "/b.py", "joined"),
    ("/a.py", "/b.js", "split"),
    ("/a.PY", "/b.py", "split"),  # case counts
    ("/a.tar.gz", "/b.tar.gz", "joined"),
    ("/a.tar.gz", "/c.gz", "split"),  # tar.gz against gz
    ("/a.b.c.d", "/x.c.d", "joined"),  # the last two parts
    ("C:\\src\\a.py", "/src/b.py", "joined"),  # a backslash separates too
    ("/v1.2/readme", "/v3.4/notes", "joined"),  # a dot in a directory is not an extension
    ("/.bashrc", "/x.bashrc", "joined"),  # a name that is all extension
    ("/a.", "/b", "joined"),  # a trailing dot is an empty extension
    ("/dir/", "/b", "joined"),  # no file name
]


@pytest.mark.parametrize(
    ("first", "second", "outcome"), EXTENSIONS, ids=lambda text: str(text)[:14]
)
def test_the_extension_decides_whether_a_duration_continues(
    load_wide, shared, first, second, outcome
):
    rows = [
        heartbeat(time=EPOCH + 10 * n, entity=entity) for n, entity in enumerate((first, second))
    ]
    _, credits = table(load_wide, shared, rows)
    assert rows_of(credits)[1][5] == outcome


# The fields `HashInclude` lets through, each with two values (the extension is above).
HASHED = {
    "project": ("a", "b"),
    "language": ("Python", "Go"),
    "editor": ("vscode", "nvim"),
    "operating_system": ("linux", "windows"),
    "machine": ("m1", "m2"),
    "category": ("coding", "debugging"),
    "ai_model": (None, "opus"),
    "branch": ("main", "dev"),
}


def pair_outcome(load_wide, shared, **own):
    """The second row of two heartbeats 10 s apart, `own` mapping a field to its two values."""
    rows = [
        heartbeat(
            time=EPOCH + 10 * n,
            **{"entity": f"/f{n}.py", **{field: values[n] for field, values in own.items()}},
        )
        for n in (0, 1)
    ]
    _, credits = table(load_wide, shared, rows)
    return rows_of(credits)[1][3:]


@pytest.mark.parametrize("field", HASHED)
def test_each_field_of_the_group_hash_cuts_a_duration_on_its_own(load_wide, shared, field):
    # The two heartbeats differ in this field only. dur = 10 < 600 is added to the first duration
    # and then the hash differs, so a second starts: the row is `split` and still earns 10.
    outcome = pair_outcome(load_wide, shared, **{field: HASHED[field]})
    assert outcome == (10.0, 10.0, "split")


def test_the_type_and_the_directory_are_not_in_the_group_hash(load_wide, shared):
    # `type` is not a hashed field and the entity is ignored but for its extension, so a file and an
    # event in different directories with the same extension stay in one duration.
    outcome = pair_outcome(load_wide, shared, type=("file", "event"), entity=("/a/x.py", "/b/y.py"))
    assert outcome == (10.0, 10.0, "joined")


# --- The literal port of the loop ----------------------------------------------------------------

# What each field can change to, and what it starts as. `file` is the file name of the entity, and
# `kind` is the type and the category together, because Wakapi drops one pair of them: (app, ai
# coding). Of the two only the category is in the group hash.
START = {
    "kind": ("file", "coding"),
    "project": "a",
    "language": "Python",
    "editor": "vscode",
    "operating_system": "linux",
    "machine": "m1",
    "ai_model": None,
    "branch": "main",
    "file": "a.py",
}
CHANGES = {
    "kind": (("file", "coding"), ("app", "ai coding"), ("app", "coding"), ("file", "ai coding")),
    "project": ("a", "b", None),
    "language": ("Python", None),
    "editor": ("vscode", "nvim"),
    "operating_system": ("linux", "windows"),
    "machine": ("m1", "m2"),
    "ai_model": (None, "opus"),
    "branch": ("main", "dev"),
    "file": ("a.py", "b.py", "c.js", "d.tar.gz", "e.gz", "f", "g.", "h.min.js"),
}


@st.composite
def wakapi_heartbeats(draw, max_size=40):
    """Heartbeats in shuffled order, each like the one before it but for at most one field.

    A walk and not independent draws, so that neighbours often differ in exactly one field of the
    group hash and a duration is cut for that reason alone. The kinds include the pair Wakapi
    drops, and the gaps include the edges around every timeout the tests use.
    """
    gaps = draw(st.lists(dyadic_gaps(), max_size=max_size))
    times = list(accumulate(gaps, initial=draw(dyadic_times())))[1:]
    state, rows = dict(START), []
    for n, time in enumerate(times):
        if draw(st.integers(0, 2)) == 0:
            # The file name changes most often: its extension rule has the most cases.
            field = draw(st.sampled_from([*sorted(CHANGES), *["file"] * 8]))
            state[field] = draw(st.sampled_from(CHANGES[field]))
        fields = {name: value for name, value in state.items() if name not in ("kind", "file")}
        type_, category = state["kind"]
        rows.append(
            heartbeat(
                time=time,
                entity=f"/d{n}/{state['file']}",
                type=type_,
                category=category,
                **fields,
            )
        )
    return draw(st.permutations(rows))


def ported_durations(rows, timeout, zone):
    """What the literal port of `getLive` builds from `rows`, stored as `load_wide` numbers them."""
    zone_info = ZoneInfo(zone)
    ordered = sorted(
        (SimpleNamespace(**row.model_dump(), seq=seq) for seq, row in enumerate(rows, 1)),
        key=lambda h: (h.time, h.seq),
    )
    return get_live(ordered, timeout, lambda time: datetime.fromtimestamp(time, zone_info).date())


def credited_by(credits, column):
    """Seconds credited per value of a group column, leaving out the groups that got none."""
    keys = quote_identifier(column)
    rows = credits.aggregate(f"{keys}, coalesce(sum(credit_s), 0)", keys).fetchall()
    return {key: seconds for key, seconds in rows if seconds}


def ported_by(durations, key):
    """The same from the port's durations, grouped by `key(duration)`."""
    seconds: dict = {}
    for duration in durations:
        seconds[key(duration)] = seconds.get(key(duration), 0.0) + duration.duration
    return {group: value for group, value in seconds.items() if value}


def local_midnight(zone, days_from_epoch):
    """The instant a local day starts, a whole number of seconds, for a day near `EPOCH`."""
    start = datetime.fromtimestamp(EPOCH, ZoneInfo(zone)).date() + timedelta(days=days_from_epoch)
    return datetime(start.year, start.month, start.day, tzinfo=ZoneInfo(zone)).timestamp()


@NO_DEADLINE
@given(
    rows=wakapi_heartbeats(),
    timeout=TIMEOUTS,
    zone=st.sampled_from(ZONES),
    day=st.integers(-250, 100),
    lead=st.integers(0, 900 * TICK),
)
def test_the_query_credits_what_the_ported_loop_builds(
    load_wide, shared, rows, timeout, zone, day, lead
):
    # The first heartbeat is moved to `lead` ticks before a local midnight, which may fall on a
    # daylight saving change, so the first gaps usually cross it. At random a gap seldom does.
    earliest = min((row.time for row in rows), default=0.0)
    shift = local_midnight(zone, day) - lead / TICK - earliest
    rows = [row.model_copy(update={"time": row.time + shift}) for row in rows]
    load_wide(rows)
    params = EngineParams(timeout_s=timeout, tz=zone)
    durations = ported_durations(rows, timeout, zone)
    day_of = lambda duration: datetime.fromtimestamp(duration.time, ZoneInfo(zone)).date()  # noqa: E731

    credits = ENGINE.credits(shared, WIDE, params)
    assert total(credits) == sum(d.duration for d in durations)
    # A new duration starts exactly at each row that did not join the one before it.
    assert credits.filter("outcome <> 'joined'").count("seq").fetchall() == [(len(durations),)]

    by_project = ENGINE.credits(shared, WIDE, replace(params, group_by=("project",)))
    expected = ported_by(durations, lambda d: d.group_hash[0] or None)
    assert credited_by(by_project, "project") == expected

    by_day = ENGINE.credits(shared, WIDE, replace(params, group_by=("day",)))
    assert credited_by(by_day, "day") == ported_by(durations, day_of)


@NO_DEADLINE
@given(rows=wakapi_heartbeats(), timeout=TIMEOUTS)
def test_groups_add_up_to_the_total_because_a_gap_is_credited_once(
    load_wide, shared, rows, timeout
):
    load_wide(rows)
    plain = ENGINE.credits(shared, WIDE, EngineParams(timeout_s=timeout))
    grouped = ENGINE.credits(shared, WIDE, EngineParams(timeout_s=timeout, group_by=("project",)))
    assert sum(credited_by(grouped, "project").values()) == total(plain)


@NO_DEADLINE
@given(rows=wakapi_heartbeats(), marks=st.lists(st.booleans(), max_size=40), timeout=TIMEOUTS)
def test_a_dropped_heartbeat_is_the_same_as_one_that_was_never_there(
    load_wide, shared, rows, marks, timeout
):
    # Turn the marked heartbeats into (app, ai coding), which `ExcludeFromDurations` drops, and the
    # engine must give what it gives for the rest alone.
    marked = [
        row.model_copy(update={"type": "app", "category": "ai coding"}) if mark else row
        for row, mark in zip_longest(rows, marks[: len(rows)], fillvalue=False)
    ]
    rest = [row for row, mark in zip_longest(rows, marks[: len(rows)], fillvalue=False) if not mark]
    params = EngineParams(timeout_s=timeout, group_by=("project",))
    load_wide(marked)
    with_marks = ENGINE.credits(shared, WIDE, params)
    seconds, count = credited_by(with_marks, "project"), with_marks.count("seq").fetchall()
    load_wide(rest)
    without = ENGINE.credits(shared, WIDE, params)
    assert (seconds, count) == (credited_by(without, "project"), without.count("seq").fetchall())


def strict_wakatime_total(shared, relation, timeout):
    """The WakaTime query with its boundary assumption changed to Wakapi's strict `<`."""
    sql = render("wakatime_credits.sql", relation, EngineParams(), timeout, within="<")
    return shared.sql(sql).aggregate("coalesce(sum(credit_s), 0)").fetchall()[0][0]


@NO_DEADLINE
@given(
    gaps=st.lists(dyadic_gaps(), max_size=40),
    start=st.integers(0, 3600 * TICK),
    timeout=TIMEOUTS,
)
def test_inside_one_day_and_one_group_wakapi_is_wakatime_with_a_strict_boundary(
    load_wide, shared, gaps, start, timeout
):
    midnight = EPOCH + 6400  # 00:00:00 UTC on 15 November 2023
    times = list(accumulate(gaps, initial=midnight + start / TICK))
    assume(times[-1] < midnight + 86_400)
    load_wide([heartbeat(time=time, entity=f"/f{n}.py") for n, time in enumerate(times)])
    wakapi = total(ENGINE.credits(shared, WIDE, EngineParams(timeout_s=timeout)))
    assert wakapi == strict_wakatime_total(shared, WIDE, timeout)


# --- Where it comes from -------------------------------------------------------------------------

ROOT = Path(__file__).parents[2]
UPSTREAM = ROOT / "vendor-src" / "wakapi"
SQL_FILE = ROOT / "src" / "heartline" / "durations" / "sql" / "wakapi_credits.sql"
# The Go struct fields of the hash that the query reads from columns, and the column of each.
HASHED_COLUMNS = {
    "Project": "project",
    "Language": "language",
    "Editor": "editor",
    "OperatingSystem": "operating_system",
    "Machine": "machine",
    "Category": "category",
    "AIModel": "ai_model",
    "Branch": "branch",
}


def compact(text):
    """The text with all whitespace removed, so a wrapped Go line still matches its source."""
    return "".join(text.split())


def go(path):
    return compact((UPSTREAM / path).read_text("utf-8"))


def quoted_excerpts():
    """The indented Go blocks of the module docstring of wakapi.py, in order."""
    blocks = wakapi_module.__doc__.split("\n\n")
    return [
        block for block in blocks if all(line.startswith("    ") for line in block.splitlines())
    ]


def hashed_fields():
    """The fields of Wakapi's `Duration` that get into its group hash, read from the Go source.

    A field is out when its tag says `hash:"ignore"` or `HashInclude` lists it, and `Entity` is in
    unless `excludeEntity` is set, which `getLive` does unless a project-details filter is given.
    """
    source = (UPSTREAM / "models/duration.go").read_text("utf-8")
    body = re.search(r"type Duration struct \{(.*?)\n\}", source, re.S)[1]
    tags = dict(re.findall(r"^\s+(\w+)\s+\S+\s*(?:`(.*)`)?", body, re.M))
    method = re.search(r"HashInclude\(.*?\{(.*?)\n\}", source, re.S)[1]
    listed = set(re.findall(r'field == "(\w+)"', method)) - {"Entity"}
    ignored = {name for name, tag in tags.items() if 'hash:"ignore"' in tag}
    return {name for name in tags if name[0].isupper()} - ignored - listed


def test_the_go_quoted_in_the_module_is_the_vendored_source():
    loop, exclusion = quoted_excerpts()
    # The loop's statements are not next to each other upstream (comments sit between them), but
    # they are in this order. A statement starts at 4 spaces, its wrapped lines are indented more.
    source, found_at = go("services/duration.go"), 0
    for statement in re.split(r"\n(?=    \S)", loop):
        found_at = source.find(compact(statement), found_at)
        assert found_at >= 0, statement
    assert compact(exclusion) in go("models/heartbeat.go")


def test_the_group_hash_is_the_one_the_go_struct_defines():
    assert hashed_fields() == {"UserID", "Entity", "Extension", *HASHED_COLUMNS}


def test_the_query_hashes_exactly_those_fields_but_the_user_and_the_entity():
    key = re.search(r"\[([^\[\]]*)\] AS duration_key", SQL_FILE.read_text("utf-8"))[1]
    assert re.findall(r"coalesce\((\w+), ''\)", key) == [*HASHED_COLUMNS.values()]
    assert "parts" in key  # the extension, which is derived from the entity


def test_the_pinned_commit_and_the_licence_are_what_the_files_say():
    readme = (ROOT / "vendor-src" / "README.md").read_text("utf-8")
    pin = re.search(r"\| `wakapi/` \|.*?commit `([0-9a-f]{40})`", readme)[1]
    licence = (UPSTREAM / "LICENSE").read_text("utf-8")
    assert "Copyright (c) 2016" in licence
    for text in (SQL_FILE.read_text("utf-8"), wakapi_module.__doc__):
        assert pin in text
        assert "Copyright (c) 2016" in text


def test_the_default_timeout_is_the_one_the_duration_model_stores():
    # `Timeout time.Duration` defaults to 600000000000 ns in models/duration.go: ten minutes.
    assert "default:600000000000" in (UPSTREAM / "models/duration.go").read_text("utf-8")
    assert ENGINE.default_timeout_s == 600_000_000_000 / 1e9
