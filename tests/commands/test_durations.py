"""`heartline durations` through the CLI, on a small imported file with hand-computed totals."""

import json

import pytest
from typer.testing import CliRunner

from factories import EPOCH, KOLKATA_MIDNIGHT
from heartline.cli import app

runner = CliRunner(env={"COLUMNS": "200"})

# (seconds after EPOCH, project, category). EPOCH is 2023-11-14 22:13:20Z.
ROWS = [
    (0, "a", "coding"),
    (30, "a", "coding"),
    (60, "b", "coding"),
    (90, "a", "coding"),
    (400, "a", "debugging"),
    (410, "b", "coding"),
    (30_000, "a", "coding"),
]
# Gaps in time order: 30, 30, 30, 310, 10, 29,590.


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("durations")
    source = folder / "heartbeats.json"
    source.write_text(
        json.dumps(
            [
                {
                    "time": EPOCH + offset,
                    "entity": f"/f{n}.py",
                    "type": "file",
                    "category": category,
                    "project": project,
                }
                for n, (offset, project, category) in enumerate(ROWS)
            ]
        )
    )
    path = folder / "durations.duckdb"
    result = runner.invoke(app, ["import", str(source), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def durations(db, *args):
    return runner.invoke(app, ["durations", *args, "--db", str(db)])


def as_json(db, *args):
    result = durations(db, *args, "--json")
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def cells(line):
    return [cell.strip() for cell in line.strip("│ ").split("│")]


def table_rows(output):
    return [cells(line) for line in output.splitlines() if line.startswith("│")]


class TestTotals:
    def test_hackatime_by_default(self, db):
        # Credits 30 + 30 + 30 + min(310, 120) + 10 + min(29,590, 120) = 340. The two long gaps
        # lose (310 - 120) + (29,590 - 120) = 29,660.
        result = durations(db)
        assert result.exit_code == 0, result.output
        assert ["7", "340.000", "340", "29660.000"] in table_rows(result.output)

    def test_the_engine_and_how_far_to_trust_it_are_printed(self, db):
        output = " ".join(durations(db).output.split())  # Rich wraps long lines
        assert "hackatime (reference-sql), timeout 120 s, subject me" in output
        assert "match Hackatime's own queries" in output

    def test_the_wakatime_engine(self, db):
        # Gaps within 900 s count whole: 30 + 30 + 30 + 310 + 10 = 410. The 29,590 s gap is dropped.
        result = durations(db, "--engine", "wakatime")
        assert ["7", "410.000", "410", "29590.000"] in table_rows(result.output)
        assert "wakatime (documented), timeout 900 s" in result.output
        assert "Not verified against the server" in result.output

    def test_a_timeout(self, db):
        # Hackatime at 900 s: 30 + 30 + 30 + 310 + 10 + min(29,590, 900) = 1,310.
        result = durations(db, "--timeout", "900")
        assert ["7", "1310.000", "1310", "28690.000"] in table_rows(result.output)
        assert "timeout 900 s" in result.output

    def test_a_scope(self, db):
        # Without the debugging row at 400: gaps 30, 30, 30, 320, 29,590. Credits 90 + 120 + 120 =
        # 330, lost (320 - 120) + (29,590 - 120) = 29,670.
        result = durations(db, "--scope", "coding_only")
        assert ["6", "330.000", "330", "29670.000"] in table_rows(result.output)


class TestWindow:
    def test_since_and_until_with_iso_times(self, db):
        # [22:13:50Z, 22:20:00Z) is offsets 30 to 400, so rows 30, 60 and 90: gaps 30 and 30.
        result = durations(db, "--since", "2023-11-14T22:13:50Z", "--until", "2023-11-14T22:20:00Z")
        assert ["3", "60.000", "60", "0.000"] in table_rows(result.output)

    def test_since_alone_takes_epoch_seconds(self, db):
        # From offset 400 on: rows 400, 410, 30,000. Gaps 10 and 29,590: 10 + 120 = 130.
        result = durations(db, "--since", str(EPOCH + 400))
        assert ["3", "130.000", "130", "29470.000"] in table_rows(result.output)

    def test_until_alone_leaves_out_the_time_itself(self, db):
        # Before offset 90: rows 0, 30, 60. 90 itself is out. Gaps 30 and 30.
        result = durations(db, "--until", str(EPOCH + 90))
        assert ["3", "60.000", "60", "0.000"] in table_rows(result.output)

    def test_a_date_is_midnight_utc(self, db):
        # Only the row at offset 30,000 (2023-11-15 06:33:20Z) is on or after 2023-11-15 00:00Z.
        result = durations(db, "--since", "2023-11-15")
        assert ["1", "0.000", "0", "0.000"] in table_rows(result.output)

    def test_a_window_with_nothing_in_it(self, db):
        result = durations(db, "--since", "2023-11-16")
        assert ["0", "0.000", "0", "0.000"] in table_rows(result.output)

    def test_something_that_is_not_a_time_is_a_usage_error(self, db):
        result = durations(db, "--since", "yesterday")
        assert result.exit_code == 2
        assert "or epoch seconds" in " ".join(result.output.replace("│", " ").split())


class TestGroups:
    def test_per_project_totals_and_the_total_that_ignores_groups(self, db):
        # a at 0, 30, 90, 400, 30,000: gaps 30, 60, 310, 29,600 give 30 + 60 + 120 + 120 = 330.
        # b at 60 and 410: one gap of 350 gives 120. The ungrouped total stays 340.
        result = durations(db, "--group-by", "project")
        rows = table_rows(result.output)
        assert ["7", "340.000", "340", "29660.000"] in rows
        assert ["a", "5", "330.000", "330", "29670.000"] in rows
        assert ["b", "2", "120.000", "120", "230.000"] in rows
        assert rows.index(["a", "5", "330.000", "330", "29670.000"]) < rows.index(
            ["b", "2", "120.000", "120", "230.000"]
        )
        assert "the groups do not add up to the total" in result.output

    def test_two_columns(self, db):
        # (a, coding) at 0, 30, 90, 30,000: gaps 30, 60, 29,910 give 30 + 60 + 120 = 210, lost
        # 29,790. (b, coding) at 60 and 410: 120, lost 230. (a, debugging) is one row: 0.
        rows = table_rows(durations(db, "--group-by", "project", "--group-by", "category").output)
        groups = rows[
            rows.index(["project", "category", "heartbeats", "credited s", "server s", "lost s"]) :
        ]
        assert groups[1:] == [
            ["a", "coding", "4", "210.000", "210", "29790.000"],
            ["b", "coding", "2", "120.000", "120", "230.000"],
            ["a", "debugging", "1", "0.000", "0", "0.000"],
        ]

    def test_limit_says_how_many_groups_are_hidden(self, db):
        result = durations(db, "--group-by", "project", "--limit", "1")
        assert ["b", "2", "120.000", "120", "230.000"] not in table_rows(result.output)
        assert "1 more groups" in result.output

    def test_days_in_utc(self, db):
        # EPOCH is 22:13:20Z on 14 November. The first six rows (offsets 0 to 410) are that day:
        # gaps 30, 30, 30, 310, 10 give 30 + 30 + 30 + 120 + 10 = 220, lost 190. The row at 30,000 s
        # is 06:33:20Z on the 15th, alone, and earns 0.
        result = durations(db, "--group-by", "day")
        rows = table_rows(result.output)
        assert ["2023-11-14", "6", "220.000", "220", "190.000"] in rows
        assert ["2023-11-15", "1", "0.000", "0", "0.000"] in rows
        assert "Days are in UTC" in result.output

    def test_days_in_another_zone(self, db):
        # In Kolkata (UTC+5:30) EPOCH is 03:43:20 on the 15th and +30,000 s is 12:03:20 the same
        # day, so all seven rows are one day and it earns the whole ungrouped total of 340.
        result = durations(db, "--group-by", "day", "--tz", "Asia/Kolkata")
        assert ["2023-11-15", "7", "340.000", "340", "29660.000"] in table_rows(result.output)
        # The note is wrapped to the 80 columns of the runner, anywhere between two words.
        assert "Days are in Asia/Kolkata" in " ".join(result.output.split())

    def test_days_in_json_are_dates(self, db):
        data = as_json(db, "--group-by", "day", "--tz", "Asia/Kolkata")
        assert data["tz"] == "Asia/Kolkata"
        assert [group["group"] for group in data["groups"]] == [{"day": "2023-11-15"}]


class TestJson:
    def test_the_totals_and_the_labels(self, db):
        data = as_json(db)
        assert data["subject"] == "me"
        assert data["engine"] == "hackatime"
        assert data["fidelity"] == "reference-sql"
        assert data["timeout_s"] == 120.0
        assert data["total"] == {
            "heartbeats": 7,
            "credited_s": 340.0,
            "server_s": 340,
            "lost_s": 29660.0,
        }
        assert data["groups"] == []

    def test_groups_are_keyed_by_column(self, db):
        data = as_json(db, "--group-by", "project")
        assert data["group_by"] == ["project"]
        assert [group["group"] for group in data["groups"]] == [{"project": "a"}, {"project": "b"}]
        assert data["groups"][0]["credited_s"] == 330.0

    def test_json_shows_every_group_whatever_the_limit(self, db):
        assert len(as_json(db, "--group-by", "project", "--limit", "1")["groups"]) == 2

    def test_the_server_style_total_rounds_half_to_even(self, tmp_path):
        # Two heartbeats 2.5 s apart: 2.5 s credited, shown as 2.
        source = tmp_path / "half.json"
        source.write_text(json.dumps([{"time": EPOCH}, {"time": EPOCH + 2.5}]))
        path = tmp_path / "half.duckdb"
        assert runner.invoke(app, ["import", str(source), "--db", str(path)]).exit_code == 0
        data = as_json(path)
        assert (data["total"]["credited_s"], data["total"]["server_s"]) == (2.5, 2)


def compared(db, *args):
    return durations(db, "compare", *args)


def compared_json(db, *args):
    result = compared(db, *args, "--json")
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


class TestCompare:
    def test_the_totals_and_the_pairs_of_outcomes(self, db):
        # Gaps 30, 30, 30, 310, 10, 29,590. Hackatime at 120 s: 340. WakaTime at 900 s: 410.
        #   (capped, joined)   the 310 s gap: 120 against 310.
        #   (capped, dropped)  the 29,590 s gap: 120 against 0.
        #   (joined, joined)   30, 30, 30 and 10: 100 from both.
        #   (first, first)     the first heartbeat.
        result = compared(db, "hackatime", "wakatime")
        assert result.exit_code == 0, result.output
        rows = table_rows(result.output)
        assert ["hackatime", "340.000", "340"] in rows
        assert ["wakatime", "410.000", "410"] in rows
        pairs = [row[:6] for row in rows if row[0] in ("capped", "joined", "first")]
        assert pairs == [
            ["capped", "joined", "1", "120.000", "310.000", "+190.000"],
            ["capped", "dropped", "1", "120.000", "0.000", "-120.000"],
            ["joined", "joined", "4", "100.000", "100.000", "+0.000"],
            ["first", "first", "1", "0.000", "0.000", "+0.000"],
        ]
        assert "Difference is wakatime minus hackatime" in result.output

    def test_the_labels_and_timeouts_are_printed(self, db):
        output = " ".join(compared(db, "hackatime", "wakatime").output.split())
        assert (
            "hackatime (reference-sql, timeout 120 s) against "
            "wakatime (documented, timeout 900 s), subject me" in output
        )

    def test_one_timeout_for_both(self, db):
        # At 900 s Hackatime credits 30 + 30 + 30 + 310 + 10 + min(29,590, 900) = 1,310 and
        # WakaTime 410. The gap of 29,590 s is the only pair that differs: 900 against 0.
        data = compared_json(db, "hackatime", "wakatime", "--timeout", "900")
        assert (data["a"]["credited_s"], data["b"]["credited_s"]) == (1310.0, 410.0)
        assert (data["a"]["timeout_s"], data["b"]["timeout_s"]) == (900.0, 900.0)
        differing = [pair for pair in data["pairs"] if pair["difference_s"] != 0]
        assert [(p["outcome_a"], p["outcome_b"], p["difference_s"]) for p in differing] == [
            ("capped", "dropped", -900.0)
        ]

    def test_a_window(self, db):
        # [offset 30, offset 400) holds rows 30, 60 and 90: one first and two gaps of 30 s.
        data = compared_json(
            db,
            "hackatime",
            "wakatime",
            "--since",
            str(EPOCH + 30),
            "--until",
            str(EPOCH + 400),
        )
        assert [(p["outcome_a"], p["heartbeats"], p["credit_a_s"]) for p in data["pairs"]] == [
            ("joined", 2, 60.0),
            ("first", 1, 0.0),
        ]

    def test_a_scope(self, db):
        # Without the debugging row: gaps 30, 30, 30, 320, 29,590. Hackatime 330, WakaTime 410.
        data = compared_json(db, "hackatime", "wakatime", "--scope", "coding_only")
        assert (data["a"]["credited_s"], data["b"]["credited_s"]) == (330.0, 410.0)

    def test_json_carries_the_explanations_and_the_server_style_totals(self, db):
        data = compared_json(db, "hackatime", "wakatime")
        assert data["subject"] == "me"
        assert data["a"] == {
            "engine": "hackatime",
            "fidelity": "reference-sql",
            "timeout_s": 120.0,
            "credited_s": 340.0,
            "server_s": 340,
        }
        assert data["pairs"][0]["explanation"] == (
            "hackatime credited the timeout instead of the longer gap, "
            "wakatime credited the whole gap"
        )

    def test_the_order_of_the_engines_flips_the_sign(self, db):
        data = compared_json(db, "wakatime", "hackatime")
        assert data["pairs"][0]["outcome_a"] == "joined"
        assert data["pairs"][0]["difference_s"] == -190.0

    def test_an_engine_against_itself_agrees_everywhere(self, db):
        data = compared_json(db, "hackatime", "hackatime")
        assert {pair["difference_s"] for pair in data["pairs"]} == {0.0}

    def test_an_unknown_engine(self, db):
        result = compared(db, "hackatime", "nope")
        assert result.exit_code == 1
        assert "unknown engine 'nope', available: hackatime, wakatime, wakapi" in result.output

    def test_both_engines_are_required(self, db):
        assert compared(db, "hackatime").exit_code == 2

    def test_a_timeout_that_is_not_positive(self, db):
        result = compared(db, "hackatime", "wakatime", "--timeout", "-5")
        assert result.exit_code == 1
        assert "error: the timeout must be a positive number of seconds, got -5.0" in result.output

    def test_several_subjects_need_a_choice(self, tmp_path):
        path = tmp_path / "two.duckdb"
        source = tmp_path / "rows.json"
        source.write_text(json.dumps([{"time": EPOCH}, {"time": EPOCH + 10}]))
        for subject in ("one", "two"):
            runner.invoke(app, ["import", str(source), "--subject", subject, "--db", str(path)])
        result = compared(path, "hackatime", "wakatime")
        assert result.exit_code == 1
        assert "pass --subject: found one, two" in result.output


@pytest.fixture(scope="module")
def kolkata_db(tmp_path_factory):
    """Heartbeats 60 and 30 s before and 30 and 90 s after the midnight that starts 15 November
    2023 in Kolkata, which is 18:30:00Z on the 14th."""
    folder = tmp_path_factory.mktemp("kolkata")
    source = folder / "heartbeats.json"
    source.write_text(
        json.dumps(
            [
                {
                    "time": KOLKATA_MIDNIGHT + at,
                    "entity": f"/f{n}.py",
                    "type": "file",
                    "project": "a",
                }
                for n, at in enumerate((-60, -30, 30, 90))
            ]
        )
    )
    path = folder / "kolkata.duckdb"
    result = runner.invoke(app, ["import", str(source), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


class TestBoundsInTheZone:
    # Hackatime at 120 s over the four heartbeats: gaps 30, 60 (across local midnight) and 60.
    def test_a_date_starts_that_day_in_the_zone(self, kolkata_db):
        # From Kolkata midnight on: the rows at +30 and +90 and the gap of 60 between them.
        result = durations(kolkata_db, "--since", "2023-11-15", "--tz", "Asia/Kolkata")
        assert ["2", "60.000", "60", "0.000"] in table_rows(result.output)

    def test_until_a_date_stops_at_that_midnight(self, kolkata_db):
        # Before Kolkata midnight: the rows at -60 and -30 and the gap of 30.
        result = durations(kolkata_db, "--until", "2023-11-15", "--tz", "Asia/Kolkata")
        assert ["2", "30.000", "30", "0.000"] in table_rows(result.output)

    def test_without_a_zone_the_same_date_is_midnight_utc(self, kolkata_db):
        # Midnight UTC on the 15th is 5.5 hours after Kolkata's, so all four rows come first.
        since = durations(kolkata_db, "--since", "2023-11-15")
        assert ["0", "0.000", "0", "0.000"] in table_rows(since.output)
        until = durations(kolkata_db, "--until", "2023-11-15")
        assert ["4", "150.000", "150", "0.000"] in table_rows(until.output)

    def test_a_time_with_no_offset_is_local_to_the_zone_and_since_includes_it(self, kolkata_db):
        # 00:00:30 local is exactly the row at +30, which since includes. A second later it is not.
        at = durations(kolkata_db, "--since", "2023-11-15T00:00:30", "--tz", "Asia/Kolkata")
        assert ["2", "60.000", "60", "0.000"] in table_rows(at.output)
        after = durations(kolkata_db, "--since", "2023-11-15T00:00:31", "--tz", "Asia/Kolkata")
        assert ["1", "0.000", "0", "0.000"] in table_rows(after.output)

    def test_an_offset_or_epoch_seconds_ignore_the_zone(self, kolkata_db):
        # +05:30 is Kolkata's own offset, and 1,699,986,630 is midnight plus 30 s: both keep the
        # rows at +30 and +90.
        with_offset = durations(
            kolkata_db, "--since", "2023-11-15T00:00:00+05:30", "--tz", "America/New_York"
        )
        assert ["2", "60.000", "60", "0.000"] in table_rows(with_offset.output)
        epoch = durations(
            kolkata_db, "--since", str(KOLKATA_MIDNIGHT + 30), "--tz", "America/New_York"
        )
        assert ["2", "60.000", "60", "0.000"] in table_rows(epoch.output)

    def test_compare_reads_the_window_in_the_zone_too(self, kolkata_db):
        data = compared_json(
            kolkata_db, "hackatime", "wakatime", "--until", "2023-11-15", "--tz", "Asia/Kolkata"
        )
        assert sum(pair["heartbeats"] for pair in data["pairs"]) == 2

    def test_a_zone_that_does_not_exist_is_refused_for_a_date(self, kolkata_db):
        result = durations(kolkata_db, "--since", "2023-11-15", "--tz", "Mars/Olympus")
        assert result.exit_code == 1
        assert "unknown time zone 'Mars/Olympus'" in result.output

    def test_a_bound_that_is_not_a_time_names_its_option(self, kolkata_db):
        result = durations(kolkata_db, "--until", "tomorrow", "--tz", "Asia/Kolkata")
        assert result.exit_code == 2
        assert "--until" in result.output
        assert "or epoch seconds" in " ".join(result.output.replace("│", " ").split())


class TestWakapi:
    # Heartbeats at 0 (a), 30 (a), 60 (b), 90 (a), 400 (a, debugging), 410 (b) and 30,000 (a), all
    # `.py` files. Wakapi at 600 s in UTC: gaps 30, 30, 30, 310 and 10 are below it and earn all of
    # it, a change of project or category only cuts the duration, and the 29,590 s gap is on the
    # next UTC day (offset 6,400 is midnight), so it earns 0. Total 30 + 30 + 30 + 310 + 10 = 410.
    def test_the_total_the_label_and_the_trust_it_deserves(self, db):
        result = durations(db, "--engine", "wakapi")
        assert result.exit_code == 0, result.output
        assert ["7", "410.000", "410", "29590.000"] in table_rows(result.output)
        output = " ".join(result.output.split())
        assert "wakapi (reference-code), timeout 600 s, subject me" in output
        assert "not run against Wakapi" in output

    def test_groups_are_owned_by_the_heartbeat_before_the_gap_and_add_up(self, db):
        # Each gap goes to the project of the heartbeat before it. a owns the rows at 0, 30, 60, 400
        # and 410 (gaps 0, 30, 30, 310, 10 = 380) and b the rows at 90 and 30,000 (gaps 30 and the
        # lost 29,590).
        result = durations(db, "--engine", "wakapi", "--group-by", "project")
        rows = table_rows(result.output)
        assert ["a", "5", "380.000", "380", "0.000"] in rows
        assert ["b", "2", "30.000", "30", "29590.000"] in rows
        assert "the groups add up to the total" in " ".join(result.output.split())

    def test_compare_with_hackatime_pairs_each_gap_by_the_heartbeat_it_ends(self, db):
        # Hackatime at 120 s: 340. Wakapi at 600 s: 410.
        #   (capped, split)  the 310 s gap (120 against 310) and the 29,590 s gap (120 against 0).
        #   (joined, split)  the 30 s gaps into 60 and 90 and the 10 s gap: 70 from both.
        #   (first, first), (joined, joined)  the first heartbeat, and the first 30 s gap.
        result = compared(db, "hackatime", "wakapi")
        assert result.exit_code == 0, result.output
        rows = table_rows(result.output)
        assert ["hackatime", "340.000", "340"] in rows
        assert ["wakapi", "410.000", "410"] in rows
        pairs = [row[:6] for row in rows if row[0] in ("capped", "joined", "first")]
        assert pairs == [
            ["capped", "split", "2", "240.000", "310.000", "+70.000"],
            ["joined", "split", "3", "70.000", "70.000", "+0.000"],
            ["first", "first", "1", "0.000", "0.000", "+0.000"],
            ["joined", "joined", "1", "30.000", "30.000", "+0.000"],
        ]

    def test_the_zone_is_checked_where_the_engine_needs_it(self, db):
        for args in (("--engine", "wakapi"), ("--engine", "wakapi", "--group-by", "project")):
            result = durations(db, *args, "--tz", "Mars/Olympus")
            assert result.exit_code == 1
            assert "unknown time zone 'Mars/Olympus'" in result.output

    def test_compare_takes_a_zone_for_wakapi(self, db):
        # In Kolkata all seven rows are on one local day, so the 29,590 s gap is `dropped` by the
        # timeout and not `split` by midnight, and it still earns 0: the same 410 as in UTC.
        data = compared_json(db, "hackatime", "wakapi", "--tz", "Asia/Kolkata")
        assert data["b"]["credited_s"] == 410.0
        assert ("capped", "dropped") in [(p["outcome_a"], p["outcome_b"]) for p in data["pairs"]]


class TestErrors:
    def test_an_unknown_engine_lists_the_known_ones(self, db):
        result = durations(db, "--engine", "nope")
        assert result.exit_code == 1
        assert "unknown engine 'nope', available: hackatime, wakatime, wakapi" in result.output

    def test_an_unknown_scope(self, db):
        result = durations(db, "--scope", "nope")
        assert result.exit_code == 1
        assert "unknown scope 'nope'" in result.output

    def test_a_timeout_that_is_not_positive(self, db):
        result = durations(db, "--timeout", "0")
        assert result.exit_code == 1
        assert "error: the timeout must be a positive number of seconds, got 0.0" in result.output

    def test_a_group_column_that_does_not_exist(self, db):
        result = durations(db, "--group-by", "nope")
        assert result.exit_code == 1
        assert "cannot group by" in result.output

    def test_a_time_zone_that_does_not_exist(self, db):
        result = durations(db, "--group-by", "day", "--tz", "Nowhere/City")
        assert result.exit_code == 1
        assert "unknown time zone 'Nowhere/City'" in result.output

    def test_several_subjects_need_a_choice(self, db, tmp_path):
        path = tmp_path / "two.duckdb"
        source = tmp_path / "rows.json"
        source.write_text(json.dumps([{"time": EPOCH}, {"time": EPOCH + 10}]))
        for subject in ("one", "two"):
            runner.invoke(app, ["import", str(source), "--subject", subject, "--db", str(path)])
        result = durations(path)
        assert result.exit_code == 1
        assert "pass --subject: found one, two" in result.output
        assert ["2", "10.000", "10", "0.000"] in table_rows(
            durations(path, "--subject", "two").output
        )

    def test_a_subject_that_is_not_stored(self, db):
        result = durations(db, "--subject", "nobody")
        assert result.exit_code == 1
        assert "no heartbeats for subject 'nobody' (found: me)" in result.output

    def test_an_empty_database(self, tmp_path):
        path = tmp_path / "empty.duckdb"
        assert runner.invoke(app, ["db", "init", "--db", str(path)]).exit_code == 0
        result = durations(path)
        assert result.exit_code == 1
        assert "no heartbeats are stored" in result.output

    def test_a_missing_database_is_not_created(self, tmp_path):
        path = tmp_path / "missing.duckdb"
        result = durations(path)
        assert result.exit_code == 1
        assert "no database at" in result.output
        assert not path.exists()

    def test_a_subject_name_with_a_quote_is_safe(self, tmp_path):
        path = tmp_path / "quote.duckdb"
        source = tmp_path / "rows.json"
        source.write_text(json.dumps([{"time": EPOCH}, {"time": EPOCH + 10}]))
        subject = "it's; DROP TABLE heartbeats"
        runner.invoke(app, ["import", str(source), "--subject", subject, "--db", str(path)])
        assert as_json(path, "--subject", subject)["total"]["heartbeats"] == 2
