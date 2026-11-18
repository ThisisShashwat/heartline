"""The rewrite step: app heartbeats become file heartbeats on the session's file (backlog T031).

A port of `replaceAppHeartbeats`, `sameHeartbeat` and `mergeHeartbeatCounts` in wakatime-cli's
pkg/ai/ai.go (v2.28.4, vendor-src/), by rules section 11 of docs/claude-parser-rules.md.

It runs once per sync, on the heartbeats that sync parsed, so what it does depends on where a sync
begins and ends. `relabel_in_batches` takes the times syncs ran and splits the heartbeats the way
the checkpoints would; with none given the whole input is one batch, which is what a first sync of
finished transcripts does and relabels the most. A live session is synced about once a minute (the
plugin's gate), so a batch seldom holds a file heartbeat for each prompt in it.
"""

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import replace

from heartline.transcripts.counting import go_fields
from heartline.transcripts.predict import APP, FILE, Predicted

WINDOW_S = 60.0  # `sameHeartbeat`: neighbours closer than this, strictly, are one heartbeat


def replace_app_heartbeats(heartbeats: Sequence[Predicted]) -> list[Predicted]:
    """One sync's heartbeats with the app ones rewritten, per `ai_session`.

    Each session's first file heartbeat in the batch seeds its entity. Walking the list in order, an
    app heartbeat takes the entity of the last file heartbeat of its session seen so far (the seed
    if there is none yet) and becomes a file heartbeat. A rewritten heartbeat that is the same as
    the next one in the list, or as the last one kept, is folded into that neighbour: its counts are
    added, and it disappears. The first heartbeat of the list is never folded away. A session with
    no file heartbeat in the batch keeps its app heartbeats.
    """
    items = list(heartbeats)
    entity_of: dict[str, tuple[str, bool]] = {}
    for beat in items:
        if beat.entity_type == FILE and beat.entity:
            entity_of.setdefault(beat.ai_session, (beat.entity, beat.is_unsaved_entity))
    if not entity_of:
        return items
    kept: list[Predicted] = []
    for i, beat in enumerate(items):
        if beat.entity_type == FILE and beat.entity:
            entity_of[beat.ai_session] = (beat.entity, beat.is_unsaved_entity)
        found = entity_of.get(beat.ai_session)
        if beat.entity_type == APP and found is not None:
            beat = replace(beat, entity_type=FILE, entity=found[0], is_unsaved_entity=found[1])
            if 0 < i < len(items) - 1 and same_heartbeat(beat, items[i + 1]):
                items[i + 1] = merge_counts(items[i + 1], beat)
                continue
            if i > 0 and kept and same_heartbeat(beat, kept[-1]):
                kept[-1] = merge_counts(kept[-1], beat)
                continue
        kept.append(beat)
    return kept


def same_heartbeat(a: Predicted, b: Predicted) -> bool:
    """`sameHeartbeat`: the same session, the same leading product of the user agent (the model,
    when there is one, so a model switch keeps its tokens apart), the same entity, type and unsaved
    flag, and less than 60 s apart. The category is `ai coding` for all of them."""
    return (
        a.ai_session == b.ai_session
        and first_product(a.user_agent) == first_product(b.user_agent)
        and a.entity == b.entity
        and a.entity_type == b.entity_type
        and a.is_unsaved_entity == b.is_unsaved_entity
        and abs(a.time - b.time) < WINDOW_S
    )


def first_product(user_agent: str) -> str:
    """`firstUserAgentToken` for a user agent with no `wakatime/` header, lower case."""
    fields = go_fields(user_agent)
    return fields[0].lower() if fields else ""


def merge_counts(into: Predicted, other: Predicted) -> Predicted:
    """`mergeHeartbeatCounts`: line changes (a missing one counts as nothing), the prompt length and
    the three token counts are added, and the project folder is `other`'s when `into` has none."""
    return replace(
        into,
        ai_line_changes=add_optional(into.ai_line_changes, other.ai_line_changes),
        ai_prompt_length=into.ai_prompt_length + other.ai_prompt_length,
        ai_input_tokens=into.ai_input_tokens + other.ai_input_tokens,
        ai_cached_input_tokens=into.ai_cached_input_tokens + other.ai_cached_input_tokens,
        ai_output_tokens=into.ai_output_tokens + other.ai_output_tokens,
        project_path=into.project_path or other.project_path,
    )


def add_optional(first: int | None, second: int | None) -> int | None:
    """`addIntPointers`: None when both are missing, the other when one is, else the sum."""
    if first is None:
        return second
    return first if second is None else first + second


def batches_by_sync(
    heartbeats: Sequence[Predicted], sync_times: Sequence[float]
) -> list[list[Predicted]]:
    """The heartbeats each sync parses: those no later than its time and later than the sync
    before. Order within a batch is the input's. A heartbeat after the last sync is in none, since
    it has not been sent."""
    times = sorted(sync_times)
    batches: list[list[Predicted]] = [[] for _ in times]
    for beat in heartbeats:
        index = bisect_left(times, beat.time)
        if index < len(times):
            batches[index].append(beat)
    return batches


def relabel_in_batches(
    heartbeats: Sequence[Predicted], sync_times: Sequence[float] | None = None
) -> list[Predicted]:
    """`replace_app_heartbeats` on the whole input as one batch, or on each sync's batch in turn."""
    if sync_times is None:
        return replace_app_heartbeats(heartbeats)
    return [
        beat
        for batch in batches_by_sync(heartbeats, sync_times)
        for beat in replace_app_heartbeats(batch)
    ]
