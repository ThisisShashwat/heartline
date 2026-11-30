"""The three profiles differ in the directions their docstrings and docs/synthetic.md say (T060).

Each profile is imported through the real runner and its sessions' features are computed with the
real feature code. The bounds are wide around what seeds 1, 2 and 3 gave over 14 days when this was
written (run 017, medians over sessions unless said): autonomous sessions had 1 prompt of about
1,700 characters, a gap p99 of 38 s, no gap at the cap, a Hackatime credit ratio of 1.0, 4.4
heartbeats a minute, about a quarter of the heartbeats at night, and no human edit; prompted
sessions had 18 to 24 prompts (7.5 an hour) of about 115 characters, a gap p99 of 375 s, 6 percent
of the gaps at the cap, a credit ratio of 0.69, 1.9 heartbeats a minute, none at night, and a hand
edit in every session; human sessions had no prompt, 64 percent of the gaps at the cap, a credit
ratio of 0.8 and 0.5 heartbeats a minute. The profiles are invented, so these are properties of the
generators and say nothing about people or agents.
"""

import json
import statistics
from datetime import date

import duckdb
import pytest

from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.durations.report import subject_relation
from heartline.features.assemble import feature_table
from heartline.features.groups import all_features
from heartline.ingest.runner import import_file
from heartline.store.migrate import migrate
from heartline.synth.generator import NOTE, PROFILES, write_export

START = date(2024, 1, 1)
# Days to generate: the autonomous profile has 5,000 heartbeats a day, so three days are enough
# for a dozen sessions and keep the features' computation short.
DAYS = {"human": 10, "autonomous": 3, "prompted": 10}


def imported(path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    migrate(con)
    import_file(con, path, "s")
    return con


@pytest.fixture(scope="module")
def sessions(tmp_path_factory):
    """The feature rows (one dict per session) of each profile, seed 1."""
    found = {}
    for profile, days in DAYS.items():
        path = tmp_path_factory.mktemp(profile) / "p.json"
        write_export(path, profile, days, 1, START)
        con = imported(path)
        with subject_relation(con, "s") as relation:
            table = feature_table(con, relation, "s", EngineParams(), all_features(), 900.0)
            found[profile] = [
                dict(zip(table.columns, row, strict=True)) for row in table.fetchall()
            ]
        con.close()
    return found


def known(rows, name):
    """The values of a feature, leaving out the sessions where it is NULL (a session of one
    heartbeat has no gaps, so no gap feature)."""
    return [row[name] for row in rows if row[name] is not None]


def median(rows, name):
    return statistics.median(known(rows, name))


def mean(rows, name):
    return statistics.fmean(known(rows, name))


class TestPrompts:
    def test_an_autonomous_session_has_about_one_prompt_and_a_prompted_one_has_many(self, sessions):
        assert median(sessions["autonomous"], "prompt_count") <= 2
        assert median(sessions["prompted"], "prompt_count") >= 8
        assert {row["prompt_count"] for row in sessions["human"]} == {0}

    def test_per_hour_the_difference_is_larger(self, sessions):
        def per_hour(rows):
            return statistics.median(r["prompt_count"] / (r["wall_s"] / 3600) for r in rows)

        assert per_hour(sessions["autonomous"]) < 1
        assert per_hour(sessions["prompted"]) > 3

    def test_the_autonomous_prompt_is_a_brief_and_the_prompted_one_a_sentence(self, sessions):
        auto = mean(sessions["autonomous"], "prompt_length_mean")
        prompted = mean(sessions["prompted"], "prompt_length_mean")
        assert auto > 600
        assert prompted < 300
        assert auto > 4 * prompted


class TestCadence:
    def test_autonomous_gaps_are_tight_and_prompted_ones_come_in_bursts(self, sessions):
        auto, prompted = sessions["autonomous"], sessions["prompted"]
        assert median(auto, "gap_p99_s") < 60
        assert median(prompted, "gap_p99_s") > 150
        assert median(prompted, "gap_p99_s") > 3 * median(auto, "gap_p99_s")
        assert median(auto, "gap_cv") < 1.0
        assert median(prompted, "gap_cv") > 1.5

    def test_an_autonomous_gap_never_reaches_the_hackatime_cap(self, sessions):
        assert max(known(sessions["autonomous"], "capped_gap_fraction")) < 0.01
        assert median(sessions["prompted"], "capped_gap_fraction") > 0.02
        assert median(sessions["human"], "capped_gap_fraction") > 0.3

    def test_so_hackatime_credits_all_of_an_autonomous_session_and_less_of_the_others(
        self, sessions
    ):
        assert median(sessions["autonomous"], "credit_ratio_hackatime") > 0.95
        assert median(sessions["prompted"], "credit_ratio_hackatime") < 0.85
        assert median(sessions["human"], "credit_ratio_hackatime") < 0.9

    def test_the_agent_is_busier_than_a_person_prompting_and_that_than_a_person_typing(
        self, sessions
    ):
        auto = median(sessions["autonomous"], "rate_per_min")
        prompted = median(sessions["prompted"], "rate_per_min")
        human = median(sessions["human"], "rate_per_min")
        assert auto > 1.5 * prompted
        assert prompted > 2 * human

    def test_an_autonomous_session_is_longer_than_a_human_one(self, sessions):
        assert median(sessions["autonomous"], "wall_s") > 1.5 * median(sessions["human"], "wall_s")


class TestWhoIsThere:
    def test_an_agent_works_through_the_night_and_a_person_does_not(self, sessions):
        # The mean over sessions, with wide bounds: a third of the clock is 22:00 to 06:00 UTC, and
        # over six seeds the autonomous mean was 0.33 to 0.40 while the human and prompted means
        # were 0 to 0.04 (an evening block can run past 22:00, depending on the draws).
        assert mean(sessions["autonomous"], "night_share") > 0.2
        assert mean(sessions["prompted"], "night_share") < 0.1
        assert mean(sessions["human"], "night_share") < 0.1

    def test_nobody_edits_in_an_autonomous_session_and_a_person_does_in_a_prompted_one(
        self, sessions
    ):
        assert {row["human_line_changes_sum"] for row in sessions["autonomous"]} == {0}
        edited = [row["human_line_changes_sum"] > 0 for row in sessions["prompted"]]
        assert sum(edited) / len(edited) > 0.5

    def test_the_agent_changes_lines_in_both_and_a_person_typing_changes_none_through_it(
        self, sessions
    ):
        assert all(row["ai_line_changes_sum"] > 0 for row in sessions["autonomous"])
        assert statistics.median(r["ai_line_changes_sum"] for r in sessions["prompted"]) > 0
        assert {row["ai_line_changes_sum"] for row in sessions["human"]} == {0}


@pytest.mark.parametrize("profile", list(PROFILES))
class TestEveryProfile:
    @pytest.fixture
    def file(self, tmp_path, profile):
        path = tmp_path / "p.json"
        written = write_export(path, profile, 2, 5, START)
        return path, written

    def test_it_says_it_is_synthetic_and_names_its_label(self, file, profile):
        info = json.loads(file[0].read_text(encoding="utf-8"))["export_info"]["synthetic"]
        assert (info["note"], info["profile"], info["label"]) == (
            NOTE,
            profile,
            PROFILES[profile].label,
        )
        assert info["label"] in {"human", "autonomous", "human-prompted"}

    def test_the_same_arguments_give_the_same_bytes(self, file, tmp_path, profile):
        again = tmp_path / "again.json"
        write_export(again, profile, 2, 5, START)
        assert again.read_bytes() == file[0].read_bytes()

    def test_another_seed_gives_another_file(self, file, tmp_path, profile):
        other = tmp_path / "other.json"
        write_export(other, profile, 2, 6, START)
        assert other.read_bytes() != file[0].read_bytes()

    def test_it_imports_cleanly_as_synthetic_and_its_total_is_the_engines(self, file):
        path, written = file
        con = duckdb.connect()
        migrate(con)
        summary = import_file(con, path, "s")
        assert (summary.source_format, summary.inserted, summary.rejected) == (
            "synthetic",
            written.rows,
            0,
        )
        assert summary.warnings == []
        with subject_relation(con, "s") as relation:
            credits = ENGINES["hackatime"].credits(con, relation, EngineParams())
            ((total,),) = credits.aggregate("sum(credit_s)").fetchall()
        con.close()
        assert total == written.total_duration_s

    def test_every_name_in_it_says_synthetic(self, file):
        rows = json.loads(file[0].read_text(encoding="utf-8"))["heartbeats"]
        assert {row["machine"] for row in rows} == {"synthetic-machine"}
        assert all(row["project"].startswith("synthetic-") for row in rows)
        assert all(row["entity"].startswith("/home/synthetic/") for row in rows)
        sessions = {row["ai_session"] for row in rows} - {None}
        assert all(name.startswith("synthetic-session-") for name in sessions)


@pytest.fixture(scope="module")
def rows(tmp_path_factory):
    """The export rows of the two profiles that have an agent in them, two days of seed 1."""
    found = {}
    for profile in ("autonomous", "prompted"):
        path = tmp_path_factory.mktemp(profile) / "p.json"
        write_export(path, profile, 2, 1, START)
        found[profile] = json.loads(path.read_text(encoding="utf-8"))["heartbeats"]
    return found


class TestTheAiProfilesLookLikeAClaudeCodeSession:
    def test_the_heartbeats_are_ai_coding_from_the_agent(self, rows):
        autonomous = rows["autonomous"]
        assert {row["category"] for row in autonomous} == {"ai coding"}
        assert {row["editor"] for row in autonomous} == {"claude-code"}
        assert all("claude-code/" in row["user_agent"] for row in autonomous)
        assert all(row["ai_model"] and row["ai_session"] for row in autonomous)
        assert all(row["human_line_changes"] is None for row in autonomous)

    def test_a_prompt_is_on_one_heartbeat_and_a_run_opens_with_it(self, rows):
        autonomous = rows["autonomous"]
        prompts = [row for row in autonomous if row["ai_prompt_length"]]
        assert len(prompts) == len({row["ai_session"] for row in autonomous})
        first = {}
        for row in autonomous:
            first.setdefault(row["ai_session"], row)
        assert all(row["ai_prompt_length"] for row in first.values())

    def test_a_prompted_session_mixes_the_agent_and_the_person_s_editor(self, rows):
        by_editor = {row["editor"] for row in rows["prompted"]}
        assert by_editor == {"claude-code", "vscode"}
        hand = [row for row in rows["prompted"] if row["editor"] == "vscode"]
        assert all(row["category"] in {"coding", "debugging"} for row in hand)
        assert all(row["human_line_changes"] for row in hand)


class TestWhenTheRowsAreStored:
    """The arrival and editor-field features (T114): they separate the profiles by construction,
    because the profiles were written to differ in exactly these (docs/synthetic.md)."""

    def test_a_person_at_an_editor_is_a_second_late_with_an_editor_field_on_every_row(
        self, sessions
    ):
        human = sessions["human"]
        for name in ("lag_min_s", "lag_median_s", "live_heartbeat_share", "editor_field_share"):
            assert {row[name] for row in human} == {1.0}

    def test_an_agent_left_alone_is_a_minute_or_more_late_and_has_no_editor_field(self, sessions):
        autonomous = sessions["autonomous"]
        assert min(known(autonomous, "lag_min_s")) >= 60
        assert 100 <= median(autonomous, "lag_median_s") <= 140
        assert {row["live_heartbeat_share"] for row in autonomous} == {0.0}
        assert {row["editor_field_share"] for row in autonomous} == {0.0}

    def test_a_prompted_session_is_late_except_for_the_hand_edits_that_are_the_editor_s(
        self, sessions
    ):
        prompted = sessions["prompted"]
        assert {row["lag_min_s"] for row in prompted} == {1.0}  # a hand edit in every session
        assert 100 <= median(prompted, "lag_median_s") <= 140
        shares = known(prompted, "live_heartbeat_share")
        assert 0 < max(shares) <= 0.1
        assert shares == known(prompted, "editor_field_share")  # the same rows: the hand edits
