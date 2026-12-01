"""/api/cohort: the cohort table over a database of four subjects whose figures are worked by hand.

Times are `E` = 1,700,000,000 (22:13:20 UTC on 14 November 2023, 03:43:20 on the 15th in Kolkata)
and Kolkata's midnight `M` = 1,699,986,600, which is 18:30:00 UTC on the 14th.

- `alpha`: E, E+60, E+120. One session at the default 900 s (gaps of 60 join), 3 heartbeats, 1 day.
  Hackatime credits 60 + 60 = 120 s (both gaps are within its 120 s cap).
- `beta`: E, E+1,000. Two sessions at 900 s and one at 1,000 s (a gap of exactly the threshold
  joins). Hackatime credits the gap at its cap, 120 s.
- `delta`: M-30, M+30. One session, 2 heartbeats, 1 day in UTC and 2 days in Kolkata (the second
  is after local midnight). Hackatime credits 60 s.
- `gamma`: one `browsing` heartbeat at E. 1 session, 0 s credited, and nothing at all under the
  `coding_only` scope: a row of zeros, not a missing row.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from closeness import close
from factories import EPOCH, KOLKATA_MIDNIGHT, heartbeat
from heartline.cli import app
from heartline.cohort.columns import cohort_columns
from heartline.cohort.table import build_cohort_table
from heartline.cohort.write import as_dict
from heartline.durations.base import EngineParams
from heartline.features.groups import all_features
from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.rules import all_flags
from heartline.ingest.runner import import_file
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from heartline.web.app import create_app
from heartline.web.models import CohortFlags
from heartline.web.routes import cohort as cohort_routes

SUBJECTS = {
    "alpha": [heartbeat(time=EPOCH + n * 60, entity=f"/a{n}.py") for n in range(3)],
    "beta": [heartbeat(time=EPOCH + n * 1000, entity=f"/b{n}.py") for n in range(2)],
    "delta": [
        heartbeat(time=KOLKATA_MIDNIGHT - 30, entity="/d0.py"),
        heartbeat(time=KOLKATA_MIDNIGHT + 30, entity="/d1.py"),
    ],
    "gamma": [heartbeat(time=EPOCH, entity="/g.py", category="browsing")],
}


def store(path, subjects):
    with connect(path) as con:
        migrate(con)
        for subject, rows in subjects.items():
            insert_batch(con, create_import(con, subject, "hackatime-export"), subject, rows)
    return path


@pytest.fixture(scope="module")
def four(tmp_path_factory):
    return store(tmp_path_factory.mktemp("cohort-api") / "four.duckdb", SUBJECTS)


@pytest.fixture(scope="module")
def served(four):
    with TestClient(create_app(four)) as client:
        yield client


def get(client, path="/api/cohort", **params):
    return client.get(path, params=params)


def by_subject(answer) -> dict[str, dict]:
    return {row["subject"]: row for row in answer["rows"]}


class TestTheTable:
    def test_a_row_for_each_subject_in_name_order(self, served):
        answer = get(served).json()
        assert [row["subject"] for row in answer["rows"]] == ["alpha", "beta", "delta", "gamma"]

    def test_the_figures_worked_by_hand(self, served):
        rows = by_subject(get(served).json())
        facts = ("heartbeats", "active_days", "sessions", "credited_s_hackatime")
        assert {name: [row[f] for f in facts] for name, row in rows.items()} == {
            "alpha": [3, 1, 1, 120.0],
            "beta": [2, 1, 2, 120.0],
            "delta": [2, 1, 1, 60.0],
            "gamma": [1, 1, 1, 0.0],
        }
        assert rows["alpha"]["first_time"] == EPOCH
        assert rows["alpha"]["last_time"] == EPOCH + 120

    def test_the_columns_are_those_of_the_table_without_features(self, served):
        answer = get(served).json()
        names = [c.name for c in cohort_columns([], all_flags())]
        assert [c["name"] for c in answer["columns"]] == names
        assert all(c["definition"].endswith(".") for c in answer["columns"])
        assert not [n for n in names if n.endswith(("_p50", "_p90"))]
        assert all(list(row) == names for row in answer["rows"])

    def test_it_says_what_it_looked_at_and_that_a_flag_is_not_a_verdict(self, served):
        answer = get(served).json()
        assert answer["note"] == NOT_A_VERDICT
        assert (answer["tz"], answer["scope"], answer["window"], answer["sort"]) == (
            "UTC",
            "all",
            None,
            None,
        )
        assert answer["session_threshold_s"] == 900.0

    def test_it_is_the_library_table_with_no_features(self, served, four):
        with connect(four, read_only=True) as con:
            built = build_cohort_table(con, EngineParams(), [])
        wanted = as_dict(built)
        answer = get(served).json()
        assert close(answer["rows"], json.loads(json.dumps(wanted["rows"])))
        assert close(answer["columns"], wanted["columns"])

    def test_a_missing_value_is_null(self, served):
        # No file said what labels a subject.
        assert {row["label"] for row in get(served).json()["rows"]} == {None}


class TestWhatItIsLookedAtWith:
    def test_the_session_threshold_decides_the_sessions(self, served):
        # beta's gap of 1,000 s is a split at 900 s and a join at 1,000 s.
        sessions = {
            threshold: by_subject(get(served, threshold=threshold).json())["beta"]["sessions"]
            for threshold in (900, 1000)
        }
        assert sessions == {900: 2, 1000: 1}
        assert get(served, threshold=1000).json()["session_threshold_s"] == 1000.0

    def test_the_zone_decides_the_active_days(self, served):
        days = {
            tz: by_subject(get(served, tz=tz).json())["delta"]["active_days"]
            for tz in ("UTC", "Asia/Kolkata")
        }
        assert days == {"UTC": 1, "Asia/Kolkata": 2}
        assert get(served, tz="Asia/Kolkata").json()["tz"] == "Asia/Kolkata"

    def test_a_scope_leaves_a_row_of_zeros_and_not_a_missing_row(self, served):
        answer = get(served, scope="coding_only").json()
        gamma = by_subject(answer)["gamma"]
        assert answer["scope"] == "coding_only"
        assert (gamma["heartbeats"], gamma["sessions"], gamma["first_time"]) == (0, 0, None)
        assert len(answer["rows"]) == 4

    def test_the_window_is_start_included_and_end_excluded(self, served):
        # alpha's heartbeats are at E, E+60 and E+120.
        until = get(served, until=EPOCH + 60).json()
        assert until["window"] == [None, EPOCH + 60]
        assert by_subject(until)["alpha"]["heartbeats"] == 1
        since = get(served, since=EPOCH + 60).json()
        assert since["window"] == [EPOCH + 60, None]
        assert by_subject(since)["alpha"]["heartbeats"] == 2


class TestTheOrder:
    def names(self, client, **params):
        return [row["subject"] for row in get(client, **params).json()["rows"]]

    def test_a_column_puts_the_largest_first_and_the_name_settles_ties(self, served):
        assert self.names(served, sort="heartbeats") == ["alpha", "beta", "delta", "gamma"]
        assert self.names(served, sort="sessions") == ["beta", "alpha", "delta", "gamma"]
        assert self.names(served, sort="credited_s_hackatime") == [
            "alpha",
            "beta",
            "delta",
            "gamma",
        ]
        assert get(served, sort="sessions").json()["sort"] == "sessions"

    def test_a_column_where_a_subject_has_no_value_puts_it_last(self, served):
        # From E+90 alpha has only E+120 and beta only E+1,000, while delta (hours before E) and
        # gamma (at E) have nothing, so no first time. Largest first is beta, alpha; the two
        # without a value follow, and a plain name order would have put alpha first.
        order = self.names(served, sort="first_time", since=EPOCH + 90)
        assert order == ["beta", "alpha", "delta", "gamma"]

    def test_a_flag_id_is_a_sort_and_every_tie_falls_back_to_the_name(self, served):
        assert self.names(served, sort="future_time") == ["alpha", "beta", "delta", "gamma"]

    def test_subject_is_the_default_order_and_can_be_asked_for(self, served):
        assert self.names(served, sort="subject") == self.names(served)


class TestWhatIsRefused:
    def test_an_unknown_sort_is_a_400_that_lists_what_can_be_given(self, served):
        response = get(served, sort="nope")
        assert response.status_code == 400
        detail = response.json()["detail"]
        assert detail.startswith("cannot sort by 'nope': give one flag id (")
        assert "credited_s_hackatime" in detail

    def test_a_feature_column_is_not_in_this_table_so_it_is_a_400(self, served):
        feature = f"{all_features()[0].name}_p50"
        assert feature in [c.name for c in cohort_columns(all_features(), all_flags())]
        response = get(served, sort=feature)
        assert response.status_code == 400
        assert f"cannot sort by {feature!r}" in response.json()["detail"]

    def test_an_unknown_zone_or_scope_is_a_400(self, served):
        assert get(served, tz="Nowhere/Land").status_code == 400
        assert get(served, scope="nope").status_code == 400

    @pytest.mark.parametrize(
        "params",
        [{"threshold": 0}, {"threshold": -5}, {"subject": "alpha"}, {"flag": "future_time"}],
    )
    def test_a_value_out_of_range_or_a_parameter_it_does_not_have_is_a_422(self, served, params):
        assert get(served, **params).status_code == 422


def test_a_database_with_no_subject_has_the_columns_and_no_rows(empty_client):
    answer = get(empty_client).json()
    assert answer["rows"] == []
    assert answer["columns"][0]["name"] == "subject"


NINE = {f"s{n}": n for n in range(1, 9)} | {"s9": 100}


@pytest.fixture(scope="module")
def nine(tmp_path_factory):
    """Nine subjects with 1, 2, ... 8 and 100 heartbeats 30 s apart, the cohort of nine worked out
    in tests/cohort/test_outliers.py: for `heartbeats` the median is 5, the 10th and 90th
    percentiles 1.8 and 26.4, the MAD 2, so the robust z of 100 is 95 / (1.4826 * 2) = 32.04 and it
    is the one outlier. Each is one session of one day, so `sessions` and `active_days` have a MAD
    of 0 and no test is made. The credit is (n - 1) * 30 s, which is 0, 30, ... 210 and 2,970:
    median 120, MAD 60 and the same z."""
    rows = {
        name: [heartbeat(time=EPOCH + 30 * i, entity=f"/x{i}.py") for i in range(count)]
        for name, count in NINE.items()
    }
    return store(tmp_path_factory.mktemp("cohort-nine") / "nine.duckdb", rows)


@pytest.fixture(scope="module")
def served_nine(nine):
    with TestClient(create_app(nine)) as client:
        yield client


def spreads(answer) -> dict[str, dict]:
    return {spread["column"]: spread for spread in answer["columns"]}


class TestOutliers:
    path = "/api/cohort/outliers"

    def test_the_subject_with_a_hundred_heartbeats_is_the_one_outlier(self, served_nine):
        answer = get(served_nine, self.path).json()
        spread = spreads(answer)["heartbeats"]
        assert (spread["subjects"], spread["median"], spread["mad"]) == (9, 5.0, 2.0)
        assert (spread["p10"], spread["p90"]) == (pytest.approx(1.8), pytest.approx(26.4))
        assert spread["note"] is None
        [outlier] = spread["outliers"]
        assert (outlier["subject"], outlier["value"]) == ("s9", 100.0)
        assert outlier["z"] == pytest.approx(95 / (1.4826 * 2))

    def test_the_credit_has_the_same_outlier_by_its_own_arithmetic(self, served_nine):
        spread = spreads(get(served_nine, self.path).json())["credited_s_hackatime"]
        assert (spread["median"], spread["mad"]) == (120.0, 60.0)
        [outlier] = spread["outliers"]
        assert (outlier["subject"], outlier["value"]) == ("s9", 2970.0)
        assert outlier["z"] == pytest.approx(2850 / (1.4826 * 60))

    def test_a_column_with_a_mad_of_zero_says_so_and_reports_no_outlier(self, served_nine):
        spread = spreads(get(served_nine, self.path).json())["sessions"]
        assert spread["outliers"] == []
        assert spread["note"] == "the median absolute deviation is 0"

    def test_the_fixed_sentence_the_limit_and_the_minimum_are_in_the_answer(self, served_nine):
        answer = get(served_nine, self.path).json()
        assert answer["note"] == (
            "An outlier is unusual compared with this cohort and says nothing about why."
        )
        assert (answer["limit"], answer["min_subjects"]) == (3.5, 8)

    def test_every_numeric_column_of_the_table_without_features_is_looked_at(self, served_nine):
        asked = [c.name for c in cohort_columns([], all_flags()) if c.numeric]
        assert list(spreads(get(served_nine, self.path).json())) == asked

    def test_columns_can_be_asked_for_in_the_order_given(self, served_nine):
        answer = get(served_nine, self.path, column=["sessions", "heartbeats"]).json()
        assert [spread["column"] for spread in answer["columns"]] == ["sessions", "heartbeats"]

    def test_a_larger_limit_leaves_no_outlier(self, served_nine):
        answer = get(served_nine, self.path, z_limit=33, column="heartbeats").json()
        assert (answer["limit"], answer["columns"][0]["outliers"]) == (33.0, [])
        near = get(served_nine, self.path, z_limit=32, column="heartbeats").json()
        assert [o["subject"] for o in near["columns"][0]["outliers"]] == ["s9"]

    def test_fewer_than_eight_subjects_say_nothing_about_usual(self, served):
        # Four subjects: the spread of each column is there, no outlier is reported.
        answer = get(served, self.path).json()
        assert all(spread["outliers"] == [] for spread in answer["columns"])
        assert spreads(answer)["heartbeats"]["note"] == (
            "4 subjects have a value, and fewer than 8 say nothing about usual"
        )
        assert spreads(answer)["heartbeats"]["median"] == 2.0  # 1, 2, 2 and 3

    def test_the_window_and_the_zone_arrive(self, served):
        answer = get(served, self.path, tz="Asia/Kolkata", column="active_days").json()
        assert answer["columns"][0]["median"] == 1.0  # delta has 2, the other three 1
        answer = get(served, self.path, scope="coding_only", column="heartbeats").json()
        assert answer["columns"][0]["median"] == 2.0  # 3, 2, 2 and gamma's 0

    def test_it_is_what_the_command_prints_as_json(self, served, four):
        asked = ["heartbeats", "sessions"]
        columns = [arg for name in asked for arg in ("--column", name)]
        command = ["cohort", "outliers", "--json", *columns, "--db", str(four)]
        printed = CliRunner().invoke(app, command)
        assert printed.exit_code == 0, printed.output
        assert close(get(served, self.path, column=asked).json(), json.loads(printed.output))


FLAGS_EXAMPLE = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-flags.json"


@pytest.fixture(scope="module")
def flagged(tmp_path_factory):
    """`demo`, the flags example of docs/flags.md (one heartbeat 630 s after its `created_at`, so
    `future_time` finds one piece of evidence in one session), and `aaa`, alpha's three quiet
    heartbeats, which sorts before it by name."""
    path = store(
        tmp_path_factory.mktemp("cohort-flags") / "flags.duckdb", {"aaa": SUBJECTS["alpha"]}
    )
    with connect(path) as con:
        import_file(con, FLAGS_EXAMPLE, "demo")
    return path


@pytest.fixture(scope="module")
def served_flags(flagged):
    with TestClient(create_app(flagged)) as client:
        yield client


class TestFlags:
    path = "/api/cohort/flags"

    def counts(self, answer, flag="future_time"):
        return {s["subject"]: s["flags"][flag] for s in answer["subjects"]}

    def test_a_subject_with_a_heartbeat_630_s_ahead_has_one_piece_of_evidence(self, served_flags):
        found = self.counts(get(served_flags, self.path).json())
        assert found["demo"]["rows"] == 1
        assert found["demo"]["sessions"] == 1
        assert found["aaa"] == {"rows": 0, "sessions": 0, "credited_s": 0.0}

    def test_every_flag_by_default_in_registry_order_with_its_caveat(self, served_flags):
        answer = get(served_flags, self.path).json()
        assert [f["id"] for f in answer["flags"]] == [f.id for f in all_flags()]
        assert all(f["caveat"] and f["description"] for f in answer["flags"])
        assert answer["flags"][0]["settings"] == {"tolerance_s": 300.0}
        assert answer["note"] == NOT_A_VERDICT

    def test_every_flag_says_its_role_unit_and_where_to_look_next(self, served_flags):
        answer = get(served_flags, self.path).json()
        assert [(f["role"], f["unit"], f["look_next"]) for f in answer["flags"]] == [
            (f.role, f.unit, f.look_next) for f in all_flags()
        ]

    def test_an_answer_from_before_the_three_keys_still_validates(self, served_flags):
        """They are optional keys, so `heartline.cohort-flags/1` keeps its major version."""
        answer = get(served_flags, self.path).json()
        for flag in answer["flags"]:
            del flag["role"], flag["unit"], flag["look_next"]
        old = CohortFlags.model_validate(answer)
        assert {(f.role, f.unit, f.look_next) for f in old.flags} == {("evidence", "heartbeat", "")}

    def test_a_subject_has_a_count_for_each_flag_asked_for(self, served_flags):
        answer = get(served_flags, self.path, flag=["late_arrival", "future_time"]).json()
        assert [f["id"] for f in answer["flags"]] == ["late_arrival", "future_time"]
        for subject in answer["subjects"]:
            assert list(subject["flags"]) == ["late_arrival", "future_time"]

    def test_by_name_unless_one_flag_or_column_is_the_sort(self, served_flags):
        def order(**params):
            return [s["subject"] for s in get(served_flags, self.path, **params).json()["subjects"]]

        assert order() == ["aaa", "demo"]
        assert order(sort="future_time") == ["demo", "aaa"]
        assert order(sort="flag_future_time_rows") == ["demo", "aaa"]
        assert get(served_flags, self.path, sort="future_time").json()["sort"] == "future_time"

    def test_no_column_combines_two_flags_and_none_ranks(self, served_flags):
        columns = get(served_flags, self.path).json()["columns"]
        ids = [f.id for f in all_flags()]
        for column in columns:
            named = [i for i in ids if i in column["name"] or i in column["definition"]]
            assert len(named) <= 1, (column["name"], named)
        assert not [c for c in columns if c["name"] in ("rank", "score", "total_flags")]

    def test_it_is_what_the_command_prints_as_json(self, served_flags, flagged):
        command = ["cohort", "flags", "--json", "--flag", "future_time", "--sort", "future_time"]
        printed = CliRunner().invoke(app, [*command, "--db", str(flagged)])
        assert printed.exit_code == 0, printed.output
        served = get(served_flags, self.path, flag="future_time", sort="future_time").json()
        assert close(served, json.loads(printed.output))

    def test_the_window_scope_and_threshold_arrive(self, served_flags):
        # The 630 s heartbeat is at 1699952430: an `until` of that time leaves it out.
        found = self.counts(get(served_flags, self.path, until=1699952430).json())
        assert found["demo"]["rows"] == 0
        found = self.counts(get(served_flags, self.path, since=1699952430).json())
        assert found["demo"]["rows"] == 1

    @pytest.mark.parametrize(
        ("params", "word"),
        [
            ({"flag": "nope"}, "unknown flag 'nope', available: future_time"),
            ({"sort": "nope"}, "cannot sort by 'nope'"),
            ({"sort": "label_x"}, "cannot sort by 'label_x'"),
            ({"tz": "Nowhere/Land"}, "Nowhere/Land"),
        ],
    )
    def test_a_value_the_data_does_not_hold_is_a_400_that_says_which(
        self, served_flags, params, word
    ):
        response = get(served_flags, self.path, **params)
        assert response.status_code == 400
        assert word in response.json()["detail"]

    @pytest.mark.parametrize("params", [{"threshold": 0}, {"subject": "demo"}, {"column": "x"}])
    def test_a_value_out_of_range_or_a_parameter_it_does_not_have_is_a_422(
        self, served_flags, params
    ):
        assert get(served_flags, self.path, **params).status_code == 422


class TestTheTableIsKept:
    """The app builds a table once per window and the page asks for it three times (to show it, to
    sort it, to look for its outliers), at about half a second a subject. Each test has an app of
    its own, so none starts with another's table."""

    @pytest.fixture
    def builds(self, monkeypatch):
        """`build_cohort_table` as the routes call it, recording the parameters of each call."""
        calls = []
        real = cohort_routes.build_cohort_table

        def counted(*args, **kwargs):
            calls.append(args[1])
            return real(*args, **kwargs)

        monkeypatch.setattr(cohort_routes, "build_cohort_table", counted)
        return calls

    @pytest.fixture
    def client(self, four):
        with TestClient(create_app(four)) as client:
            yield client

    def test_sorting_and_looking_for_outliers_use_the_table_already_built(self, client, builds):
        for params in ({}, {"sort": "sessions"}, {"sort": "heartbeats"}):
            assert get(client, **params).status_code == 200
        assert get(client, "/api/cohort/outliers").status_code == 200
        assert get(client, "/api/cohort/outliers", z_limit=2).status_code == 200
        assert len(builds) == 1

    def test_another_window_zone_scope_or_threshold_is_another_table(self, client, builds):
        for params in ({}, {"since": 1}, {"until": 2e9}, {"tz": "Asia/Kolkata"}):
            get(client, **params)
        get(client, scope="coding_only")
        get(client, threshold=60)
        assert len(builds) == 6

    def test_a_bad_scope_keeps_nothing(self, client, builds):
        assert get(client, scope="nope").status_code == 400
        assert get(client, scope="nope").status_code == 400
        assert get(client).status_code == 200
        assert get(client).status_code == 200
        assert len(builds) == 3  # the bad scope twice, the good one once

    def test_each_app_has_its_own_tables(self, four, builds):
        for _ in range(2):
            with TestClient(create_app(four)) as client:
                get(client)
        assert len(builds) == 2

    def test_the_table_kept_is_the_table_a_fresh_one_would_be(self, client, four):
        first, second = get(client).json(), get(client).json()
        assert first == second
        with TestClient(create_app(four)) as fresh:
            assert get(fresh).json() == first


class TestSubjectsAreReadAtOnce:
    """The routes ask for as many workers as the machine has cores, at most four."""

    @pytest.fixture
    def asked(self, monkeypatch):
        """The `workers` each builder was called with, by builder."""
        seen = {"table": [], "evidence": []}
        table, evidence = cohort_routes.build_cohort_table, cohort_routes.build_evidence_table

        def table_spy(*args, **kwargs):
            seen["table"].append(args[6] if len(args) > 6 else kwargs.get("workers"))
            return table(*args, **kwargs)

        def evidence_spy(*args, **kwargs):
            seen["evidence"].append(args[7] if len(args) > 7 else kwargs.get("workers"))
            return evidence(*args, **kwargs)

        monkeypatch.setattr(cohort_routes, "build_cohort_table", table_spy)
        monkeypatch.setattr(cohort_routes, "build_evidence_table", evidence_spy)
        return seen

    @pytest.mark.parametrize(("cores", "workers"), [(1, 1), (2, 2), (4, 4), (64, 4), (None, 1)])
    def test_up_to_four_and_no_more_than_the_machine_has(
        self, four, asked, monkeypatch, cores, workers
    ):
        monkeypatch.setattr("os.cpu_count", lambda: cores)
        with TestClient(create_app(four)) as client:
            assert get(client).status_code == 200
            assert get(client, "/api/cohort/flags").status_code == 200
        assert asked == {"table": [workers], "evidence": [workers]}

    def test_the_answers_are_what_one_worker_gives(self, four, monkeypatch):
        with TestClient(create_app(four)) as client:
            monkeypatch.setattr("os.cpu_count", lambda: 1)
            alone = get(client, "/api/cohort").json(), get(client, "/api/cohort/flags").json()
        with TestClient(create_app(four)) as client:
            monkeypatch.setattr("os.cpu_count", lambda: 4)
            together = get(client, "/api/cohort").json(), get(client, "/api/cohort/flags").json()
        assert close(together, alone)


class TestOutliersRefusals:
    path = "/api/cohort/outliers"

    def test_a_cohort_of_one_is_a_400_that_names_the_subject(self, tmp_path):
        only = store(tmp_path / "one.duckdb", {"solo": SUBJECTS["alpha"]})
        with TestClient(create_app(only)) as client:
            response = get(client, self.path)
        assert response.status_code == 400
        assert (
            "this database has one subject, 'solo', so it has no rest" in response.json()["detail"]
        )

    def test_no_subject_is_a_400(self, empty_client):
        response = get(empty_client, self.path)
        assert response.status_code == 400
        assert "no subject has heartbeats in this database" in response.json()["detail"]

    @pytest.mark.parametrize("column", ["label", "subject", "nope"])
    def test_a_column_that_is_not_numeric_or_not_there_is_a_400(self, served, column):
        response = get(served, self.path, column=column)
        assert response.status_code == 400
        assert f"not numeric columns of the cohort table: {column}" in response.json()["detail"]

    def test_a_feature_column_is_not_in_this_table_so_it_is_a_400(self, served):
        feature = f"{all_features()[0].name}_p50"
        assert get(served, self.path, column=feature).status_code == 400

    @pytest.mark.parametrize("limit", ["0", "-1", "inf", "nan"])
    def test_a_limit_that_is_not_a_positive_number_is_a_400(self, served, limit):
        response = get(served, self.path, z_limit=limit)
        assert response.status_code == 400
        assert "must be a positive number" in response.json()["detail"]

    @pytest.mark.parametrize("params", [{"subject": "alpha"}, {"sort": "heartbeats"}])
    def test_a_parameter_it_does_not_have_is_a_422(self, served, params):
        assert get(served, self.path, **params).status_code == 422

    def test_a_typo_costs_no_table(self, served, monkeypatch):
        """The request is checked before any subject is read (each costs about half a second)."""

        def built(*args, **kwargs):
            raise AssertionError("a table was built")

        monkeypatch.setattr(cohort_routes, "build_cohort_table", built)
        assert get(served, self.path, column="nope").status_code == 400
        assert get(served, self.path, z_limit=0).status_code == 400
        assert get(served, "/api/cohort", sort="nope").status_code == 400
