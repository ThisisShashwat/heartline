"""Each engine's credit table, built once for a caller that reads it more than once (T076a).

`report.build_report` used to evaluate every engine's window query nine times for its hours: once
for each total and twice for each of the three comparisons. `credit_tables` builds the three into
temporary tables, and the totals and comparisons read those. What they give must be what the
engines and `compare` give alone, and nothing may be left behind.

The synthetic day is `test_compare.py`'s: Hackatime credits 750 s, WakaTime 1,650 s.
"""

from itertools import combinations

import pytest
from hypothesis import given

from durations.spec import BARE
from factories import EPOCH, TIMEOUTS, heartbeat, heartbeat_lists
from heartline.durations.base import EngineParams
from heartline.durations.compare import compare, compare_credits
from heartline.durations.registry import ENGINES, get_engine
from heartline.durations.report import (
    CREDITS_PREFIX,
    KEPT_CREDIT_COLUMNS,
    build_report,
    credit_tables,
    ungrouped_report,
)

OFFSETS = [0, 30, 60, 90, 390, 420, 1620, 2220, 2820, 13_620, 13_650]
NAMES = list(ENGINES)
PAIRS = list(combinations(NAMES, 2))
PARAMS = {
    "default": EngineParams(),
    "one timeout": EngineParams(timeout_s=300),
    "coding only": EngineParams(scope="coding_only"),
    "a window": EngineParams(window=(EPOCH + 60, EPOCH + 2000)),
}


@pytest.fixture
def day(load, shared):
    load([heartbeat(time=EPOCH + offset, entity=f"/f{n}.py") for n, offset in enumerate(OFFSETS)])
    return shared


def temp_tables(con):
    return con.execute("SELECT table_name FROM duckdb_tables() WHERE temporary").fetchall()


def kept(relation):
    return sorted(relation.project(", ".join(KEPT_CREDIT_COLUMNS)).fetchall())


@pytest.mark.parametrize("name", PARAMS)
def test_a_table_holds_the_engines_credits_in_four_columns(day, name):
    params = PARAMS[name]
    with credit_tables(day, "heartbeats", NAMES, params) as tables:
        assert list(tables) == NAMES
        for engine in NAMES:
            held = tables[engine]
            assert held.columns == list(KEPT_CREDIT_COLUMNS)
            assert sorted(held.fetchall()) == kept(
                get_engine(engine).credits(day, "heartbeats", params)
            )


def test_the_tables_are_named_for_their_engines_and_dropped_when_the_block_ends(day):
    with credit_tables(day, "heartbeats", NAMES, EngineParams()):
        assert sorted(temp_tables(day)) == sorted((f"{CREDITS_PREFIX}{n}",) for n in NAMES)
    assert temp_tables(day) == []


def test_the_tables_are_dropped_when_the_block_fails(day):
    with pytest.raises(ZeroDivisionError), credit_tables(day, "heartbeats", NAMES, EngineParams()):
        1 / 0  # noqa: B018
    assert temp_tables(day) == []


def test_a_scope_that_does_not_exist_leaves_no_table(day):
    # The first engine's table is made before the second one fails, so the first must go too.
    with (
        pytest.raises(ValueError, match="unknown scope"),
        credit_tables(day, "heartbeats", NAMES, EngineParams(scope="nope")),
    ):
        pytest.fail("the block must not run")
    assert temp_tables(day) == []


def test_an_engine_that_does_not_exist_leaves_no_table(day):
    with (
        pytest.raises(ValueError, match="unknown engine"),
        credit_tables(day, "heartbeats", ["hackatime", "nope"], EngineParams()),
    ):
        pytest.fail("the block must not run")
    assert temp_tables(day) == []


@pytest.mark.parametrize(("a", "b"), PAIRS)
@pytest.mark.parametrize("name", PARAMS)
def test_a_comparison_of_two_tables_is_compare(day, a, b, name):
    params = PARAMS[name]
    with credit_tables(day, "heartbeats", [a, b], params) as tables:
        built = compare_credits((get_engine(a), get_engine(b)), [tables[a], tables[b]], params)
    assert built == compare(day, "heartbeats", a, b, params)


def test_the_comparison_of_the_synthetic_day_is_still_the_worked_one(day):
    # Hackatime 750 s against WakaTime 1,650 s, as in test_compare.py's first two tests.
    params = EngineParams()
    with credit_tables(day, "heartbeats", ["hackatime", "wakatime"], params) as tables:
        built = compare_credits(
            (get_engine("hackatime"), get_engine("wakatime")),
            [tables["hackatime"], tables["wakatime"]],
            params,
        )
    assert (built.a.credited_s, built.b.credited_s) == (750.0, 1650.0)
    assert [(p.outcome_a, p.outcome_b, p.heartbeats) for p in built.pairs] == [
        ("capped", "joined", 3),
        ("capped", "dropped", 2),
        ("joined", "joined", 5),
        ("first", "first", 1),
    ]


@pytest.mark.parametrize("engine", NAMES)
@pytest.mark.parametrize("name", PARAMS)
def test_an_ungrouped_report_from_a_table_is_build_report(day, engine, name):
    params = PARAMS[name]
    with credit_tables(day, "heartbeats", [engine], params) as tables:
        built = ungrouped_report("me", get_engine(engine), params, tables[engine])
    assert built == build_report(day, "me", engine, params)


@given(rows=heartbeat_lists(), timeout=TIMEOUTS)
def test_tables_and_lazy_credits_agree_on_any_heartbeats(shared, load_bare, rows, timeout):
    load_bare(rows)
    params = EngineParams(timeout_s=timeout)
    names = ["hackatime", "wakatime"]
    with credit_tables(shared, BARE, names, params) as tables:
        for name in names:
            assert sorted(tables[name].fetchall()) == kept(
                get_engine(name).credits(shared, BARE, params)
            )
        built = compare_credits(
            (get_engine("hackatime"), get_engine("wakatime")),
            [tables["hackatime"], tables["wakatime"]],
            params,
        )
    assert built == compare(shared, BARE, "hackatime", "wakatime", params)
