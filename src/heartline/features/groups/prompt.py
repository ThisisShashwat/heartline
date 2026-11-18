"""Prompt and AI features: what the heartbeats say about prompts, edits, tokens and writing.

A prompt is a heartbeat whose `ai_prompt_length` is above 0. wakatime-cli leaves a zero out of the
payload and Hackatime's schema gives the column no default, so a heartbeat that carries no prompt
has NULL there (vendor-src/hackatime/db/schema.rb). A prompt stays `type = app` only when the sync
that sent it saw no file heartbeat for the session: otherwise the relabel moves it onto the last
file entity and may fold it into a neighbour within 60 s, adding the lengths (claude-parser-rules.md
section 11), so `prompt_count` is a count of heartbeats that carry a prompt and a folded pair
counts once.

A sum of nothing is 0 here: a session whose heartbeats carry no line changes or tokens (any editor
that is not an AI agent) has 0 for them and is not told apart from one that reported 0. The cached
input token count is not summed: Hackatime has no column for it.
"""

from heartline.features.registry import Feature, check_unique

PROMPT = "ai_prompt_length > 0"


def _sum_feature(column: str, what: str) -> Feature:
    return Feature(
        f"{column}_sum",
        1,
        "BIGINT",
        f"The sum of {what} over the session's heartbeats, 0 when none of them reports it.",
        f"coalesce(sum({column}), 0)",
    )


FEATURES = check_unique(
    [
        Feature(
            "prompt_count",
            1,
            "BIGINT",
            "The number of heartbeats in the session that carry a prompt (a prompt length above "
            "0, a prompt folded into a neighbour counting once), where `prompt_count == 1` is "
            "fixed by construction for a agent run launched with one prompt and so separates "
            "such runs from prompted ones without saying anything about behaviour.",
            f"count(*) FILTER (WHERE {PROMPT})",
        ),
        Feature(
            "prompt_length_mean",
            1,
            "DOUBLE",
            "The mean prompt length in characters over the session's prompt heartbeats, NULL "
            "when it has none.",
            f"avg(ai_prompt_length) FILTER (WHERE {PROMPT})",
        ),
        Feature(
            "prompt_length_max",
            1,
            "BIGINT",
            "The longest prompt length in characters among the session's prompt heartbeats, NULL "
            "when it has none.",
            f"max(ai_prompt_length) FILTER (WHERE {PROMPT})",
        ),
        Feature(
            "first_prompt_offset_s",
            1,
            "DOUBLE",
            "The seconds from the session's first heartbeat to its first prompt heartbeat, NULL "
            "when it has none.",
            f"min(time) FILTER (WHERE {PROMPT}) - min(time)",
        ),
        _sum_feature("ai_line_changes", "the lines the AI added or removed"),
        _sum_feature("human_line_changes", "the lines a human added or removed"),
        _sum_feature("ai_input_tokens", "the input tokens"),
        _sum_feature("ai_output_tokens", "the output tokens"),
        Feature(
            "write_ratio",
            1,
            "DOUBLE",
            "The share of the session's heartbeats that are writes among those that say whether "
            "they are one, NULL when none does.",
            "count(*) FILTER (WHERE is_write) / nullif(count(is_write), 0)",
        ),
        Feature(
            "app_heartbeat_ratio",
            1,
            "DOUBLE",
            "The share of the session's heartbeats whose type is app, which in a Claude session "
            "are the prompts and tool results the relabel found no file for.",
            "count(*) FILTER (WHERE type = 'app') / count(*)",
        ),
    ]
)
