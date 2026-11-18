"""Credited time split by a column, grouped (R2) and by owner (`attributed_durations_by`).

Goldens are worked out by hand at the default Hackatime timeout of 120 s. The Hypothesis tests hold
the `owner` attribution under Hackatime to the query copied from Hackatime's source
(durations/reference/hackatime_attributed.sql), which is what makes the claim "this is what
`attributed_durations_by` computes" a tested one.
"""

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from durations.reference import reference_rows
from factories import EPOCH, TIMEOUTS, heartbeat, heartbeat_lists
from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.sessions.breakdown import BREAKDOWN_COLUMNS, Row, build_breakdown

ATTRIBUTED = "hackatime_attributed.sql"
WITH_ID = "reference_heartbeats"
PARAMS = EngineParams()


@pytest.fixture(scope="module")
def with_id(shared):
    """`heartbeats` with `seq` as `id`, the column the upstream query orders by."""
    shared.execute(
        f"CREATE VIEW {WITH_ID} AS SELECT seq AS id, 1 AS user_id, time, project, category "
        f"FROM heartbeats"
    )


def put(load, offsets_and_projects, **fields):
    """Heartbeats at EPOCH + offset in the given order, one entity each, with a project each."""
    load(
        [
            heartbeat(time=EPOCH + at, entity=f"/f{n}.py", project=project, **fields)
            for n, (at, project) in enumerate(offsets_and_projects)
        ]
    )


def result(shared, by="project", attribution="group", engine="hackatime", params=PARAMS):
    return build_breakdown(shared, "me", engine, by, attribution, params)


def values(breakdown):
    """value -> (heartbeats, credited seconds)."""
    return {row.value: (row.heartbeats, row.credited_s) for row in breakdown.rows}


def test_a_gap_across_groups_is_lost_when_grouped_and_counted_when_owned(shared, load):
    # a at 0, b at 100, a at 200. Ungrouped the gaps are 100 and 100, total 200.
    # Grouped: a's own gap 0 to 200 is 200, capped at 120, and b has one heartbeat, so 120 + 0.
    # Owned: the gap into b (100) is b's, the gap into the last a (100) is a's, and the first
    # heartbeat earns nothing: a 100 and b 100.
    put(load, [(0, "a"), (100, "b"), (200, "a")])
    grouped = result(shared, attribution="group")
    assert values(grouped) == {"a": (2, 120.0), "b": (1, 0.0)}
    assert (grouped.total_s, grouped.grouped_s, grouped.lost_s) == (200.0, 120.0, 80.0)
    owned = result(shared, attribution="owner")
    assert values(owned) == {"a": (2, 100.0), "b": (1, 100.0)}
    assert (owned.total_s, owned.grouped_s, owned.lost_s) == (200.0, 200.0, 0.0)


def test_a_group_can_span_another_groups_heartbeats_and_the_rows_add_up_to_more(shared, load):
    # a at 0, 20, 40 and b at 10, 30. The chain's gaps are all 10, total 40.
    # Grouped: a has gaps 20 and 20, b has 20: 60, which is 20 more than the total.
    # Owned: the gaps into b (at 10 and 30) are 10 + 10 and into a (at 20 and 40) 10 + 10.
    put(load, [(0, "a"), (10, "b"), (20, "a"), (30, "b"), (40, "a")])
    grouped = result(shared, attribution="group")
    assert values(grouped) == {"a": (3, 40.0), "b": (2, 20.0)}
    assert grouped.lost_s == -20.0
    owned = result(shared, attribution="owner")
    assert values(owned) == {"a": (3, 20.0), "b": (2, 20.0)}
    assert owned.lost_s == 0.0


def test_heartbeats_with_no_value_are_a_row_of_their_own(shared, load):
    # No project at 0 and 10, project a at 5. Chain gaps 5 and 5, total 10.
    # Grouped: the no-project group has its own gap 0 to 10 and earns 10, a has one heartbeat.
    # Owned: the gap into a (5) is a's, the gap into the last no-project heartbeat (5) is theirs.
    put(load, [(0, None), (5, "a"), (10, None)])
    assert values(result(shared, attribution="group")) == {None: (2, 10.0), "a": (1, 0.0)}
    assert values(result(shared, attribution="owner")) == {"a": (1, 5.0), None: (2, 5.0)}


def test_the_server_leaves_the_no_value_bucket_out_and_heartline_shows_it(shared, load, with_id):
    put(load, [(0, None), (5, "a"), (10, None)])
    upstream = dict(reference_rows(shared, ATTRIBUTED, WITH_ID, 120.0, field_expr='"project"'))
    assert upstream == {"a": 5.0}


def test_rows_come_most_credited_first_and_a_tie_in_value_order_with_none_last(shared, load):
    # Gaps into b, c, d and None are each 10 and into a 30: a 30, then b, c, d at 10, then None.
    put(load, [(0, "x"), (30, "a"), (40, "d"), (50, "b"), (60, "c"), (70, None)])
    rows = result(shared, attribution="owner").rows
    assert [(row.value, row.credited_s) for row in rows] == [
        ("a", 30.0),
        ("b", 10.0),
        ("c", 10.0),
        ("d", 10.0),
        (None, 10.0),
        ("x", 0.0),
    ]


def test_the_share_is_of_the_ungrouped_total(shared, load):
    put(load, [(0, "a"), (100, "b"), (200, "a")])
    shares = {row.value: row.share for row in result(shared, attribution="group").rows}
    assert shares == {"a": 120.0 / 200.0, "b": 0.0}


def test_no_credit_at_all_gives_no_share(shared, load):
    put(load, [(0, "a")])
    assert [row.share for row in result(shared).rows] == [None]


def test_who_is_given_the_credit_depends_on_the_engine(shared, load):
    # a at 0 and b at 100: Hackatime gives the 100 s to the later heartbeat, b. Wakapi extends the
    # duration that is running, a's, so a gets it. Heartbeats are counted under their own value
    # (one each) whoever is given the credit.
    put(load, [(0, "a"), (100, "b")])
    assert values(result(shared, attribution="owner", engine="hackatime")) == {
        "b": (1, 100.0),
        "a": (1, 0.0),
    }
    assert values(result(shared, attribution="owner", engine="wakapi")) == {
        "a": (1, 100.0),
        "b": (1, 0.0),
    }


def test_wakapis_own_grouping_labels_each_gap_with_its_owner_and_adds_up(shared, load):
    # Its `group_by` is the owner's value too, so the groups add up to the total. A group is the
    # credit rows labelled with the value, so a owns the first row (0 s) and the gap into b (100 s)
    # and b owns no row: heartbeats here are rows, which is the engine's own account.
    put(load, [(0, "a"), (100, "b")])
    grouped = result(shared, attribution="group", engine="wakapi")
    assert values(grouped) == {"a": (2, 100.0)}
    assert (grouped.total_s, grouped.lost_s) == (100.0, 0.0)


def test_the_scope_and_the_timeout_reach_the_split(shared, load):
    # a at 0, 300 and 400 (a browsing heartbeat at 400), all in project a. Under `coding_only` the
    # chain is 0 and 300: the gap 300 is capped at 120. With a timeout of 400 it is whole.
    load(
        [
            heartbeat(time=EPOCH, entity="/a.py"),
            heartbeat(time=EPOCH + 300, entity="/b.py"),
            heartbeat(time=EPOCH + 400, entity="/c.py", category="browsing"),
        ]
    )
    coding = EngineParams(scope="coding_only")
    assert values(result(shared, attribution="owner", params=coding)) == {"demo": (2, 120.0)}
    both = EngineParams(scope="coding_only", timeout_s=400.0)
    assert values(result(shared, attribution="owner", params=both)) == {"demo": (2, 300.0)}


def test_the_labels_the_command_prints_come_with_the_result(shared, load):
    put(load, [(0, "a"), (100, "b")])
    grouped, owned = result(shared, attribution="group"), result(shared, attribution="owner")
    assert grouped.rule == [ENGINES["hackatime"].grouping]
    assert owned.rule[0].startswith("Each gap goes to the heartbeat the engine gives it to")
    assert (grouped.engine, grouped.fidelity, grouped.timeout_s) == (
        "hackatime",
        "reference-sql",
        120.0,
    )


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"by": "entity"}, "cannot break down by 'entity'"),
        ({"attribution": "nope"}, "unknown attribution 'nope'"),
        ({"engine": "nope"}, "unknown engine 'nope'"),
    ],
)
def test_a_wrong_choice_is_a_value_error(shared, load, kwargs, message):
    put(load, [(0, "a")])
    with pytest.raises(ValueError, match=message):
        result(shared, **kwargs)


@pytest.mark.parametrize("by", BREAKDOWN_COLUMNS)
def test_every_column_on_offer_can_be_split_both_ways(shared, load, by):
    load([heartbeat(time=EPOCH, entity="/a.py"), heartbeat(time=EPOCH + 10, entity="/b.py")])
    for attribution in ("group", "owner"):
        assert result(shared, by=by, attribution=attribution).total_s == 10.0


def test_a_row_knows_its_server_integer():
    assert Row("a", 1, 2.5, None).server_s == 2  # half to even, as the server's cast
    assert Row("a", 1, 3.5, None).server_s == 4


# --- properties -----------------------------------------------------------------------------

PROJECTS = ("a", "b", "c", None)


def with_category_from_project(rows):
    return [row.model_copy(update={"category": row.project}) for row in rows]


@settings(max_examples=30, deadline=None)
@given(
    rows=heartbeat_lists(projects=PROJECTS),
    timeout=TIMEOUTS,
    by=st.sampled_from(["project", "category"]),
)
def test_owner_under_hackatime_is_the_vendored_attributed_durations_by(
    shared, load, with_id, rows, timeout, by
):
    assume(rows)
    load(with_category_from_project(rows))
    mine = result(shared, by=by, attribution="owner", params=EngineParams(timeout_s=timeout))
    upstream = dict(reference_rows(shared, ATTRIBUTED, WITH_ID, timeout, field_expr=f'"{by}"'))
    assert {row.value: row.credited_s for row in mine.rows if row.value is not None} == upstream


@settings(max_examples=25, deadline=None)
@given(
    rows=heartbeat_lists(projects=PROJECTS),
    timeout=st.one_of(st.none(), TIMEOUTS),
    engine=st.sampled_from(sorted(ENGINES)),
)
def test_the_owner_rows_add_up_to_the_engines_total(shared, load, rows, timeout, engine):
    assume(rows)
    load(rows)
    params = EngineParams(timeout_s=timeout)
    owned = result(shared, attribution="owner", engine=engine, params=params)
    credits = ENGINES[engine].credits(shared, "heartbeats", params)
    ((total,),) = credits.aggregate("coalesce(sum(credit_s), 0.0)").fetchall()
    assert owned.total_s == total
    assert owned.grouped_s == total
    assert owned.lost_s == 0.0
    assert sum(row.heartbeats for row in owned.rows) == len(rows)
