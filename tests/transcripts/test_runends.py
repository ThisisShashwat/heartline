"""The end of a run with no end event, taken from its transcript (T095).

The runs are those of tests/fixtures/runs/runs.jsonl on 14 November 2023 (UTC): `001` 09:00 to
10:00, `002` 10:30 to 11:00, `003-crashed` from 12:00 with no end event, `004` 14:00 to 14:10. Only
`003` is incomplete, so it is the only run a transcript can change, and the next run starts at
14:00. A transcript is a file of JSON lines with a `timestamp` each.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.transcripts.runends import SLACK_S, resolve_ends
from heartline.transcripts.runs import NEVER, read_runs, windows

FIXTURE = Path(__file__).parents[1] / "fixtures" / "runs" / "runs.jsonl"
CRASHED = 2


def at(hour, minute=0, second=0.0):
    return datetime(2023, 11, 14, hour, minute, tzinfo=UTC).timestamp() + second


def stamp(moment):
    return datetime.fromtimestamp(moment, UTC).isoformat().replace("+00:00", "Z")


def transcript(root, name, *times, tail=b""):
    """`root/name.jsonl` with a line of unknown type and no time first, then a line per time."""
    lines = [json.dumps({"type": "summary", "summary": "no time here"})]
    lines += [json.dumps({"type": "user", "timestamp": stamp(moment)}) for moment in times]
    (root / f"{name}.jsonl").write_bytes(("\n".join(lines) + "\n").encode() + tail)


@pytest.fixture
def runs():
    return read_runs(FIXTURE).runs


def resolved(runs, root):
    found, resolutions = resolve_ends(runs, root)
    return found[CRASHED], resolutions


def test_the_end_is_the_last_line_of_the_transcript_that_started_with_the_run(runs, tmp_path):
    transcript(tmp_path, "the-session", at(12, 0, 20), at(12, 20), at(12, 41, 7.5))
    run, (resolution,) = resolved(runs, tmp_path)
    assert (run.ended_at, run.session_id, run.end_source) == (
        at(12, 41, 7.5),
        "the-session",
        "transcript",
    )
    assert (run.status, run.open, run.exit_code, run.is_error) == ("incomplete", True, None, None)
    assert resolution.found
    assert resolution.reason == (
        "its end is the last line of the-session.jsonl, 2023-11-14 12:41:07 UTC"
    )


def test_the_other_runs_are_returned_as_they_were_and_in_their_order(runs, tmp_path):
    transcript(tmp_path, "the-session", at(12, 0, 20), at(12, 41))
    found, _ = resolve_ends(runs, tmp_path)
    assert [r.run_id for r in found] == [r.run_id for r in runs]
    assert [r for i, r in enumerate(found) if i != CRASHED] == [
        r for i, r in enumerate(runs) if i != CRASHED
    ]


def test_a_transcript_that_matches_a_run_with_an_end_event_changes_nothing(runs, tmp_path):
    transcript(tmp_path, "first", at(9, 0, 5), at(9, 30))
    found, resolutions = resolve_ends(runs, tmp_path)
    assert found == runs
    assert [r.run.task for r in resolutions] == ["003-crashed"]
    assert not resolutions[0].found


def test_the_window_of_a_resolved_run_ends_after_its_last_line_and_not_at_the_next_start(
    runs, tmp_path
):
    transcript(tmp_path, "the-session", at(12, 0, 20), at(12, 41, 7.5))
    found, _ = resolve_ends(runs, tmp_path)
    _, start, end = windows(found)[CRASHED]
    assert start == at(12)
    assert at(12, 41, 7.5) < end < at(12, 41, 7.5) + 1e-6  # the last line's own heartbeat is inside
    assert windows(runs)[CRASHED][2] == at(14)  # what it owned without the transcript
    assert windows(found)[3][1:] == (at(14), at(14, 10))


@pytest.mark.parametrize(
    ("first", "matches"),
    [
        (0.0, True),  # at the start, the earliest a worker's session can begin
        (SLACK_S, True),  # exactly the slack after it
        (SLACK_S + 0.001, False),
        (-0.001, False),
    ],
)
def test_a_transcript_belongs_to_a_run_when_it_starts_within_the_slack_after_it(
    runs, tmp_path, first, matches
):
    transcript(tmp_path, "s", at(12, 0, first), at(12, 30))
    run, (resolution,) = resolved(runs, tmp_path)
    assert (run.end_source, resolution.found) == (("transcript" if matches else None), matches)


def test_a_transcript_starting_at_the_next_run_is_the_next_runs(runs, tmp_path):
    transcript(tmp_path, "later", at(14), at(14, 5))
    run, (resolution,) = resolved(runs, tmp_path)
    assert not resolution.found
    assert run.ended_at is None


@pytest.mark.parametrize(("first", "belongs_to_crashed"), [(119.999, True), (120.0, False)])
def test_a_transcript_starting_with_the_next_run_when_that_is_inside_the_slack_is_its_own(
    runs, tmp_path, first, belongs_to_crashed
):
    """A second run starts at 12:02:00, two minutes after the crashed one: a transcript whose first
    line is at 12:02:00 is that run's, one a millisecond earlier is the crashed run's."""
    quick = replace(runs[3], run_id="quick", started_at=at(12, 2), task="005-quick")
    transcript(tmp_path, "s", at(12, 0, first), at(12, 2, 0.5) if first == 120.0 else at(12, 1))
    found, resolutions = resolve_ends([runs[CRASHED], quick], tmp_path)
    assert [r.found for r in resolutions] == [belongs_to_crashed]
    assert found[1] == quick
    if not belongs_to_crashed:  # not a candidate at all, so the reason is not "goes on after"
        assert resolutions[0].reason.startswith("no transcript under")


def test_no_transcript_leaves_the_run_with_the_reason(runs, tmp_path):
    transcript(tmp_path, "elsewhere", at(11, 30), at(11, 59))
    run, (resolution,) = resolved(runs, tmp_path)
    assert run == runs[CRASHED]
    assert resolution.reason == f"no transcript under {tmp_path} starts within 300 s of it"


def test_two_transcripts_that_both_fit_are_not_guessed_between(runs, tmp_path):
    transcript(tmp_path, "one", at(12, 0, 10), at(12, 20))
    transcript(tmp_path, "two", at(12, 1), at(12, 50))
    run, (resolution,) = resolved(runs, tmp_path)
    assert run == runs[CRASHED]
    assert resolution.reason == (
        "2 transcripts start within 300 s of it, so none is taken for its own "
        "(one.jsonl, two.jsonl)"
    )


def test_a_transcript_that_goes_on_after_the_next_run_started_is_refused(runs, tmp_path):
    transcript(tmp_path, "long", at(12, 0, 10), at(14))
    run, (resolution,) = resolved(runs, tmp_path)
    assert (run, resolution.found) == (runs[CRASHED], False)
    assert resolution.reason == "its transcript long.jsonl goes on after the next run started"


def test_the_last_run_has_no_next_start_to_bound_its_transcript(runs, tmp_path):
    last = runs[3:]
    open_last = [type(last[0])(**{**last[0].__dict__, "ended_at": None, "end_source": None})]
    transcript(tmp_path, "long", at(14, 0, 10), at(23, 59))
    found, (resolution,) = resolve_ends(open_last, tmp_path)
    assert (found[0].ended_at, resolution.found) == (at(23, 59), True)


def test_a_line_cut_off_by_the_kill_is_skipped(runs, tmp_path):
    cut = b'{"type": "user", "timestamp": "2023-11-14T12:5'
    transcript(tmp_path, "s", at(12, 0, 20), at(12, 30), tail=cut)
    run, _ = resolved(runs, tmp_path)
    assert run.ended_at == at(12, 30)


def test_the_latest_time_wins_even_when_the_lines_are_out_of_order(runs, tmp_path):
    transcript(tmp_path, "s", at(12, 0, 20), at(12, 45), at(12, 30))
    assert resolved(runs, tmp_path)[0].ended_at == at(12, 45)


def test_a_subagent_transcript_is_neither_a_candidate_nor_the_end(runs, tmp_path):
    transcript(tmp_path, "s", at(12, 0, 20), at(12, 30))
    folder = tmp_path / "s" / "subagents"
    folder.mkdir(parents=True)
    transcript(folder, "agent-1", at(12, 0, 30), at(13, 30))
    run, _ = resolved(runs, tmp_path)
    assert (run.ended_at, run.session_id) == (at(12, 30), "s")


def test_a_transcript_with_no_timestamp_or_no_content_is_ignored(runs, tmp_path):
    (tmp_path / "empty.jsonl").write_bytes(b"")
    (tmp_path / "untimed.jsonl").write_text('{"type": "summary"}\nnot json\n', encoding="utf-8")
    run, (resolution,) = resolved(runs, tmp_path)
    assert (run.end_source, resolution.found) == (None, False)


def test_a_file_that_is_not_a_transcript_is_ignored(runs, tmp_path):
    (tmp_path / "notes.txt").write_text(stamp(at(12, 1)), encoding="utf-8")
    assert not resolved(runs, tmp_path)[1][0].found


def test_a_root_that_is_not_there_raises(runs, tmp_path):
    with pytest.raises(FileNotFoundError):
        resolve_ends(runs, tmp_path / "nowhere")


def test_no_runs_need_nothing_from_the_root(tmp_path):
    assert resolve_ends([], tmp_path) == ([], [])


def test_the_default_is_no_end_at_all(runs):
    assert windows(runs)[CRASHED][2] == at(14)
    assert windows(runs[: CRASHED + 1])[CRASHED][2] == NEVER


@given(st.lists(st.binary(max_size=200), max_size=8))
def test_no_transcript_content_makes_it_raise(contents):
    import tempfile

    runs = read_runs(FIXTURE).runs
    with tempfile.TemporaryDirectory() as folder:
        for number, content in enumerate(contents):
            (Path(folder) / f"{number}.jsonl").write_bytes(content)
        found, resolutions = resolve_ends(runs, Path(folder))
    assert len(found) == len(runs)
    assert len(resolutions) == 1
