"""The rewrite step: app heartbeats become file heartbeats, and neighbours fold together.

Goldens are hand-built lists, worked out by hand from rules section 11 and the Go. The last tests
run the whole synthetic tree, where the batching changes the answer.
"""

from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.transcripts.predict import APP, FILE, Predicted
from heartline.transcripts.relabel import (
    add_optional,
    batches_by_sync,
    first_product,
    merge_counts,
    relabel_in_batches,
    replace_app_heartbeats,
    same_heartbeat,
)
from heartline.transcripts.tree import predict_tree

ROOT = Path(__file__).parents[1] / "fixtures" / "claude-transcripts" / "projects"
START = 1_699_952_400


def beat(
    time,
    entity="/a.py",
    kind=FILE,
    session="s",
    model="sonnet/4-5",
    prompt=0,
    tokens=(0, 0, 0),
    lines=None,
    unsaved=False,
    folder="",
):
    return Predicted(
        time=float(time),
        entity=entity,
        entity_type=kind,
        is_write=False,
        ai_line_changes=lines,
        ai_prompt_length=prompt,
        ai_input_tokens=tokens[0],
        ai_cached_input_tokens=tokens[1],
        ai_output_tokens=tokens[2],
        ai_session=session,
        is_unsaved_entity=unsaved,
        project_path=folder,
        claude_version="2.0.1",
        model="",
        effort="",
        ide_session=False,
        user_agent=f"{model} claude-code/2.0.1 claude-code-wakatime/4.1.0",
    )


def app(time, **kwargs):
    return beat(time, entity="Claude s", kind=APP, **kwargs)


def shape(beats):
    """(time, type, entity, line changes, prompt, tokens) of each heartbeat."""
    return [
        (
            b.time,
            b.entity_type,
            b.entity,
            b.ai_line_changes,
            b.ai_prompt_length,
            (b.ai_input_tokens, b.ai_cached_input_tokens, b.ai_output_tokens),
        )
        for b in beats
    ]


def test_an_app_heartbeat_after_a_file_one_is_folded_into_it():
    # The app heartbeat at 10 s becomes the file `/a.py` and is less than 60 s from the file
    # heartbeat before it, so it is added to that one and disappears: line changes 4 + nothing,
    # prompt 0 + 5, tokens (1, 2, 3) + (10, 20, 30).
    out = replace_app_heartbeats(
        [beat(0, lines=4, tokens=(1, 2, 3)), app(10, prompt=5, tokens=(10, 20, 30))]
    )
    assert shape(out) == [(0.0, FILE, "/a.py", 4, 5, (11, 22, 33))]


def test_one_heartbeat_the_two_are_far_apart_stays_as_a_file_heartbeat_of_its_own():
    out = replace_app_heartbeats([beat(0), app(100, prompt=5)])
    assert shape(out) == [
        (0.0, FILE, "/a.py", None, 0, (0, 0, 0)),
        (100.0, FILE, "/a.py", None, 5, (0, 0, 0)),
    ]


def test_sixty_seconds_is_not_close_enough_and_just_under_is():
    far = replace_app_heartbeats([beat(0), app(60, prompt=5)])
    near = replace_app_heartbeats([beat(0), app(59.5, prompt=5)])
    assert [b.time for b in far] == [0.0, 60.0]
    assert shape(near) == [(0.0, FILE, "/a.py", None, 5, (0, 0, 0))]


def test_an_app_heartbeat_between_two_file_heartbeats_is_folded_into_the_next_one_first():
    # Both neighbours are the same file and close. The next is tried first, so the first file
    # heartbeat is left alone and the later one, which keeps its own time, takes the counts.
    out = replace_app_heartbeats([beat(0), app(5, prompt=7), beat(8, lines=3)])
    assert shape(out) == [
        (0.0, FILE, "/a.py", None, 0, (0, 0, 0)),
        (8.0, FILE, "/a.py", 3, 7, (0, 0, 0)),
    ]


def test_the_first_heartbeat_of_the_list_is_never_folded_away():
    # It takes the entity of the session's first file heartbeat, which is later in the list.
    out = replace_app_heartbeats([app(0, prompt=9), beat(10, entity="/b.py")])
    assert shape(out) == [
        (0.0, FILE, "/b.py", None, 9, (0, 0, 0)),
        (10.0, FILE, "/b.py", None, 0, (0, 0, 0)),
    ]


def test_before_any_file_has_been_seen_the_seed_is_the_sessions_first_file_not_its_last():
    out = replace_app_heartbeats([app(0, prompt=9), beat(500), beat(900, entity="/b.py")])
    assert [(b.time, b.entity) for b in out] == [(0.0, "/a.py"), (500.0, "/a.py"), (900.0, "/b.py")]


def test_an_app_heartbeat_takes_the_last_file_entity_of_its_session():
    # `/a.py` then `/b.py` then an app heartbeat long after: it becomes `/b.py`, the last one.
    out = replace_app_heartbeats([beat(0), beat(10, entity="/b.py"), app(500, prompt=2)])
    assert [(b.time, b.entity) for b in out] == [(0.0, "/a.py"), (10.0, "/b.py"), (500.0, "/b.py")]


def test_sessions_do_not_share_an_entity():
    # Session 2's app heartbeat takes session 2's first file, `/b.py`, and not session 1's
    # `/a.py` that comes right before it. It is the same as the next heartbeat and folds into it.
    out = replace_app_heartbeats(
        [
            beat(0, session="s1"),
            app(5, session="s2", prompt=4),
            beat(7, entity="/b.py", session="s2"),
        ]
    )
    assert [(b.time, b.ai_session, b.entity, b.ai_prompt_length) for b in out] == [
        (0.0, "s1", "/a.py", 0),
        (7.0, "s2", "/b.py", 4),
    ]


def test_a_session_with_no_file_heartbeat_keeps_its_app_heartbeats():
    out = replace_app_heartbeats([beat(0, session="s1"), app(5, session="s3", prompt=4)])
    assert [(b.entity_type, b.ai_session) for b in out] == [(FILE, "s1"), (APP, "s3")]


def test_with_no_file_heartbeat_at_all_nothing_changes():
    items = [app(0, prompt=1), app(10, prompt=2)]
    assert replace_app_heartbeats(items) == items


def test_an_empty_list_is_empty():
    assert replace_app_heartbeats([]) == []


def test_a_model_switch_keeps_the_counts_apart():
    # The leading product of the user agent is the model: `opus/4-5` against `sonnet/4-5`.
    out = replace_app_heartbeats([beat(0), app(10, model="opus/4-5", prompt=3)])
    assert [(b.time, b.entity_type, b.ai_prompt_length) for b in out] == [
        (0.0, FILE, 0),
        (10.0, FILE, 3),
    ]


def test_the_unsaved_flag_comes_from_the_file_entity():
    out = replace_app_heartbeats([beat(0, unsaved=True), app(100)])
    assert [b.is_unsaved_entity for b in out] == [True, True]
    assert replace_app_heartbeats([beat(0), app(100)])[1].is_unsaved_entity is False


def test_heartbeats_that_differ_in_unsaved_flag_are_not_the_same():
    # The app heartbeat takes the flag of the last file seen (False) and the next one has True.
    out = replace_app_heartbeats([beat(0), app(5, prompt=1), beat(8, unsaved=True)])
    assert [(b.time, b.is_unsaved_entity, b.ai_prompt_length) for b in out] == [
        (0.0, False, 1),
        (8.0, True, 0),
    ]


def test_a_run_of_app_heartbeats_folds_into_the_first_file_heartbeat_while_close_to_it():
    # Both fold into the file heartbeat at 0: 10 and 20 s are under 60 s from its time.
    out = replace_app_heartbeats([beat(0), app(10, prompt=1), app(20, prompt=2)])
    assert shape(out) == [(0.0, FILE, "/a.py", None, 3, (0, 0, 0))]
    # The file heartbeat keeps its own time, so the second app heartbeat, 100 s on, does not.
    out = replace_app_heartbeats([beat(0), app(50, prompt=1), app(100, prompt=2)])
    assert [(b.time, b.ai_prompt_length) for b in out] == [(0.0, 1), (100.0, 2)]


def test_other_projects_folders_and_a_file_s_own_are_kept_when_folding():
    out = replace_app_heartbeats([beat(0, folder=""), app(10, folder="/proj")])
    assert [b.project_path for b in out] == ["/proj"]
    out = replace_app_heartbeats([beat(0, folder="/mine"), app(10, folder="/proj")])
    assert [b.project_path for b in out] == ["/mine"]


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [(None, None, None), (None, 3, 3), (3, None, 3), (2, 3, 5), (4, -1, 3), (0, 0, 0)],
)
def test_line_changes_add_up_and_a_missing_one_is_nothing(first, second, expected):
    assert add_optional(first, second) == expected


def test_merging_adds_the_counts_and_keeps_everything_else():
    into = beat(8, lines=3, prompt=1, tokens=(1, 2, 3), folder="")
    other = app(5, prompt=6, tokens=(10, 20, 30), folder="/proj")
    merged = merge_counts(into, other)
    assert (merged.time, merged.entity, merged.entity_type) == (8.0, "/a.py", FILE)
    assert (merged.ai_line_changes, merged.ai_prompt_length) == (3, 7)
    assert (merged.ai_input_tokens, merged.ai_cached_input_tokens, merged.ai_output_tokens) == (
        11,
        22,
        33,
    )
    assert merged.project_path == "/proj"


@pytest.mark.parametrize(
    ("agent", "token"),
    [
        ("sonnet/4-5 claude-code/2.0.1", "sonnet/4-5"),
        ("SONNET/4-5 x", "sonnet/4-5"),
        ("  claude-code/2.0.1   x ", "claude-code/2.0.1"),
        ("", ""),
    ],
)
def test_the_leading_product_of_a_user_agent(agent, token):
    assert first_product(agent) == token


def test_the_same_heartbeat_needs_every_one_of_its_conditions():
    base = beat(0)
    assert same_heartbeat(base, beat(59.9))
    for other in (
        beat(60),
        beat(0, session="t"),
        beat(0, model="opus/4-5"),
        beat(0, entity="/b.py"),
        beat(0, kind=APP),
        beat(0, unsaved=True),
    ):
        assert not same_heartbeat(base, other)


# --- batching ---------------------------------------------------------------------------------


def test_a_heartbeat_belongs_to_the_first_sync_at_or_after_its_time():
    beats = [beat(t) for t in (5, 10, 10.5, 20, 20.5)]
    batches = batches_by_sync(beats, [20, 10])  # unsorted on purpose
    assert [[b.time for b in batch] for batch in batches] == [[5.0, 10.0], [10.5, 20.0]]
    # 20.5 is after the last sync and is in none.


def test_no_sync_at_all_sends_nothing():
    assert relabel_in_batches([beat(1)], []) == []


def test_the_relabel_depends_on_where_the_syncs_fall():
    # An app heartbeat at 0 and a file heartbeat at 100. In one batch the app heartbeat takes the
    # file's entity from the seed. With syncs at 50 and 150 it is alone in its batch, which has no
    # file heartbeat for the session, and stays an app heartbeat.
    beats = [app(0, prompt=3), beat(100)]
    assert [b.entity_type for b in relabel_in_batches(beats)] == [FILE, FILE]
    assert [b.entity_type for b in relabel_in_batches(beats, [50, 150])] == [APP, FILE]
    assert [b.entity_type for b in relabel_in_batches(beats, [150])] == [FILE, FILE]


# --- the synthetic tree ---------------------------------------------------------------------


def test_the_synthetic_tree_in_one_batch():
    # Walk order: the subagent file (no heartbeats), the main session, the odd file. In the main
    # session the prompt at 0 s becomes a file heartbeat on `app.py`, the first file of its
    # session (never folded, as the first of the list). The Bash result at 35 s, the string at 40
    # s and the array at 45 s take the entity of the Write at 21 s, `test_health.py`, and fold
    # into it: it keeps its time and line changes (3) and gains (300, 520, 45). The odd file's
    # prompt stays an app heartbeat, since its session has no file.
    found = predict_tree(ROOT)
    assert [
        (b.time - START, b.entity_type, Path(b.entity).name, b.ai_line_changes, b.ai_prompt_length)
        for b in found
    ] == [
        (0.0, FILE, "app.py", None, 32),
        (5.25, FILE, "app.py", 0, 0),
        (12.0, FILE, "app.py", 5, 0),
        (21.0, FILE, "test_health.py", 3, 0),
        (3600.0, APP, "Claude 00000000-0000-4000-8000-0000000000aa", None, 18),
    ]
    write = found[3]
    # (270, 500, 70) from the Write and (300, 520, 45) from the Bash result.
    assert (write.ai_input_tokens, write.ai_cached_input_tokens, write.ai_output_tokens) == (
        570,
        1020,
        115,
    )
    assert write.is_write is True


def test_the_synthetic_tree_with_syncs_in_the_middle_of_the_session():
    # Syncs at 30 s, 120 s and an hour later. The first batch holds the prompt, the Read, the Edit
    # and the Write. The second holds only the Bash, string and array results, which have no
    # file heartbeat in their batch, so they stay app heartbeats (and Wakapi would drop them).
    syncs = [START + 30, START + 120, START + 3700]
    found = predict_tree(ROOT, sync_times=syncs)
    assert [(b.time - START, b.entity_type) for b in found] == [
        (0.0, FILE),
        (5.25, FILE),
        (12.0, FILE),
        (21.0, FILE),
        (35.0, APP),
        (40.0, APP),
        (45.0, APP),
        (3600.0, APP),
    ]
    assert [b.ai_input_tokens for b in found] == [0, 150, 200, 270, 300, 0, 0, 0]


def test_the_plugin_string_is_the_one_the_user_agents_are_built_on():
    found = predict_tree(ROOT, plugin="claude-code/9.9.9 claude-code-wakatime/4.1.0")
    assert found[3].user_agent == "sonnet/4-5 claude-code/9.9.9 claude-code-wakatime/4.1.0"
    # The default is the transcript's first version, 2.0.1, with the plugin's 4.1.0.
    assert (
        predict_tree(ROOT)[3].user_agent
        == "sonnet/4-5 claude-code/2.0.1 claude-code-wakatime/4.1.0"
    )


# --- properties -----------------------------------------------------------------------------


@st.composite
def predicted_lists(draw):
    size = draw(st.integers(0, 12))
    beats = []
    for _ in range(size):
        kind = draw(st.sampled_from([FILE, APP]))
        beats.append(
            beat(
                draw(st.integers(0, 300)),
                entity=draw(st.sampled_from(["/a.py", "/b.py"])) if kind == FILE else "Claude s",
                kind=kind,
                session=draw(st.sampled_from(["s1", "s2", "s3"])),
                model=draw(st.sampled_from(["m1/1", "m2/1"])),
                prompt=draw(st.integers(0, 5)),
                tokens=(draw(st.integers(0, 9)), draw(st.integers(0, 9)), draw(st.integers(0, 9))),
                lines=draw(st.none() | st.integers(-3, 9)),
                unsaved=draw(st.booleans()),
            )
        )
    return beats


def totals(beats):
    return (
        sum(b.ai_prompt_length for b in beats),
        sum(b.ai_input_tokens for b in beats),
        sum(b.ai_cached_input_tokens for b in beats),
        sum(b.ai_output_tokens for b in beats),
        sum(b.ai_line_changes or 0 for b in beats),
    )


@given(predicted_lists())
def test_folding_never_loses_a_count_and_never_adds_a_heartbeat(beats):
    out = replace_app_heartbeats(beats)
    assert totals(out) == totals(beats)
    assert len(out) <= len(beats)
    if beats:
        assert out[0].time == beats[0].time


@given(predicted_lists())
def test_a_session_with_a_file_heartbeat_ends_with_no_app_heartbeat(beats):
    with_files = {b.ai_session for b in beats if b.entity_type == FILE}
    out = replace_app_heartbeats(beats)
    assert not [b for b in out if b.entity_type == APP and b.ai_session in with_files]


@given(predicted_lists())
def test_a_session_with_no_file_heartbeat_is_left_as_it_was(beats):
    with_files = {b.ai_session for b in beats if b.entity_type == FILE}
    before = [b for b in beats if b.ai_session not in with_files]
    after = [b for b in replace_app_heartbeats(beats) if b.ai_session not in with_files]
    assert after == before


@given(predicted_lists())
def test_rewriting_twice_is_rewriting_once(beats):
    once = replace_app_heartbeats(beats)
    assert replace_app_heartbeats(once) == once


@given(predicted_lists(), st.lists(st.integers(0, 300), max_size=4))
def test_batches_keep_every_heartbeat_up_to_the_last_sync_and_drop_the_rest(beats, syncs):
    batches = batches_by_sync(beats, syncs)
    assert len(batches) == len(syncs)
    kept = [b for batch in batches for b in batch]
    expected = [b for b in beats if syncs and b.time <= max(syncs)]
    assert sorted(kept, key=id) == sorted(expected, key=id)
    for index, batch in enumerate(batches):
        ordered = sorted(syncs)
        assert all(b.time <= ordered[index] for b in batch)
        assert all(index == 0 or b.time > ordered[index - 1] for b in batch)


def test_replace_keeps_dataclass_equality_for_untouched_heartbeats():
    item = beat(1)
    assert replace(item) == item
