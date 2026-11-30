"""The prompt and AI features on five sessions worked out by hand.

Heartbeats start at 09:00:00 UTC on 14 November 2023 and the session threshold is 900 s. Each line
is offset, type, prompt length, AI line changes, human line changes, input and output tokens and
`is_write` ("-" is NULL):

    session 0 (gaps of 10 to 20 s):
      0   file  -   5   -   100  10   true
      10  app   40  -   -   50   20   -
      20  file  -   0   -   -    -    false
      30  file  25  3   -   -    30   true
      40  file  0   -   2   -    -    true     a prompt length of 0 is not a prompt
      60  app   -   -   -   -    -    -
    session 1 (a gap of 4,940 s before it): 5000 and 5030, plain editor heartbeats, no AI fields,
      is_write true and false
    session 2: 10000, one app heartbeat with nothing else
    session 3: 20000, one app heartbeat with a prompt of 1 character
    session 4: 30000 and 30010, 3,000,000,000 input tokens and 2,000,000,000 AI line changes each

Session 0, six heartbeats:
  prompts: the app heartbeat at 10 (40) and the file heartbeat at 30 (25): 2, mean (40 + 25) / 2 =
    32.5, longest 40. The 0 at offset 40 is not a prompt. The first prompt is at 10: 10 - 0 = 10 s.
  AI line changes 5 + 0 + 3 = 8 and human line changes 2. Tokens in 100 + 50 = 150, out 10 + 20 + 30
    = 60. Writes: 4 heartbeats say (0, 20, 30, 40: true, false, true, true) and 3 are writes: 0.75.
  App heartbeats: 2 of 6, one third.
Session 1: no prompt (count 0, mean, longest and offset NULL), sums 0, write ratio 1 of 2, no app.
Session 2: nothing says whether it is a write (NULL), app ratio 1, sums 0.
Session 3: one prompt, so `prompt_count` is 1 with mean 1.0, longest 1 and offset 0.
Session 4: sums above 32 bits, 6,000,000,000 tokens in and 4,000,000,000 line changes.
"""

import pytest

from factories import heartbeat
from features.evaluation import NINE, assert_same, evaluate
from heartline.features.groups import prompt

NONE = None
BEATS = [
    # offset, type, prompt, ai lines, human lines, tokens in, tokens out, is_write
    (0, "file", NONE, 5, NONE, 100, 10, True),
    (10, "app", 40, NONE, NONE, 50, 20, NONE),
    (20, "file", NONE, 0, NONE, NONE, NONE, False),
    (30, "file", 25, 3, NONE, NONE, 30, True),
    (40, "file", 0, NONE, 2, NONE, NONE, True),
    (60, "app", NONE, NONE, NONE, NONE, NONE, NONE),
    (5000, "file", NONE, NONE, NONE, NONE, NONE, True),
    (5030, "file", NONE, NONE, NONE, NONE, NONE, False),
    (10_000, "app", NONE, NONE, NONE, NONE, NONE, NONE),
    (20_000, "app", 1, NONE, NONE, NONE, NONE, NONE),
    (30_000, "file", NONE, 2_000_000_000, NONE, 3_000_000_000, NONE, NONE),
    (30_010, "file", NONE, 2_000_000_000, NONE, 3_000_000_000, NONE, NONE),
    (40_000, "file", 5, NONE, NONE, NONE, NONE, NONE),  # session 5: 59 s of credit
    (40_059, "file", NONE, NONE, NONE, NONE, NONE, NONE),
    (50_000, "file", 5, NONE, NONE, NONE, NONE, NONE),  # session 6: 60 s of credit
    (50_060, "file", NONE, NONE, NONE, NONE, NONE, NONE),
]

# The Claude session (`ai_session`) of the heartbeat at an offset, for the offsets that have one.
AI_SESSION = {0: "a", 10: "a", 20: "a", 30: "b", 40: "b", 60: "b", 20_000: "c"}

# The phase 3 features, by session. Session 0: two Claude sessions (a, b), two prompts, credit
# 10 + 10 + 10 + 10 + 20 = 60 s, so 2 prompts in a sixtieth of an hour = 120 an hour, and the two
# prompts (both with an `ai_session`) over 2 Claude sessions = 1. Session 1: 30 s of credit is
# under the minute that makes a rate. Session 3: one prompt in the Claude session c, no credit.
# Session 5: 59 s, under the minute. Session 6: exactly 60 s, one prompt: 60 an hour.
CADENCE = [
    {"agent_sessions": 2, "prompts_per_credited_hour": 120.0, "prompts_per_agent_session": 1.0},
    {"agent_sessions": 0, "prompts_per_credited_hour": None, "prompts_per_agent_session": None},
    {"agent_sessions": 0, "prompts_per_credited_hour": None, "prompts_per_agent_session": None},
    {"agent_sessions": 1, "prompts_per_credited_hour": None, "prompts_per_agent_session": 1.0},
    {"agent_sessions": 0, "prompts_per_credited_hour": None, "prompts_per_agent_session": None},
    {"agent_sessions": 0, "prompts_per_credited_hour": None, "prompts_per_agent_session": None},
    {"agent_sessions": 0, "prompts_per_credited_hour": 60.0, "prompts_per_agent_session": None},
]

BASE = [
    {
        "prompt_count": 2,
        "prompt_length_mean": 32.5,
        "prompt_length_max": 40,
        "first_prompt_offset_s": 10.0,
        "ai_line_changes_sum": 8,
        "human_line_changes_sum": 2,
        "ai_input_tokens_sum": 150,
        "ai_output_tokens_sum": 60,
        "write_ratio": 0.75,
        "app_heartbeat_ratio": 1 / 3,
    },
    {
        "prompt_count": 0,
        "prompt_length_mean": None,
        "prompt_length_max": None,
        "first_prompt_offset_s": None,
        "ai_line_changes_sum": 0,
        "human_line_changes_sum": 0,
        "ai_input_tokens_sum": 0,
        "ai_output_tokens_sum": 0,
        "write_ratio": 0.5,
        "app_heartbeat_ratio": 0.0,
    },
    {
        "prompt_count": 0,
        "prompt_length_mean": None,
        "prompt_length_max": None,
        "first_prompt_offset_s": None,
        "ai_line_changes_sum": 0,
        "human_line_changes_sum": 0,
        "ai_input_tokens_sum": 0,
        "ai_output_tokens_sum": 0,
        "write_ratio": None,
        "app_heartbeat_ratio": 1.0,
    },
    {
        "prompt_count": 1,
        "prompt_length_mean": 1.0,
        "prompt_length_max": 1,
        "first_prompt_offset_s": 0.0,
        "ai_line_changes_sum": 0,
        "human_line_changes_sum": 0,
        "ai_input_tokens_sum": 0,
        "ai_output_tokens_sum": 0,
        "write_ratio": None,
        "app_heartbeat_ratio": 1.0,
    },
    {
        "prompt_count": 0,
        "prompt_length_mean": None,
        "prompt_length_max": None,
        "first_prompt_offset_s": None,
        "ai_line_changes_sum": 4_000_000_000,
        "human_line_changes_sum": 0,
        "ai_input_tokens_sum": 6_000_000_000,
        "ai_output_tokens_sum": 0,
        "write_ratio": None,
        "app_heartbeat_ratio": 0.0,
    },
    *(
        {
            "prompt_count": 1,
            "prompt_length_mean": 5.0,
            "prompt_length_max": 5,
            "first_prompt_offset_s": 0.0,
            "ai_line_changes_sum": 0,
            "human_line_changes_sum": 0,
            "ai_input_tokens_sum": 0,
            "ai_output_tokens_sum": 0,
            "write_ratio": None,
            "app_heartbeat_ratio": 0.0,
        }
        for _ in range(2)
    ),
]
GOLDEN = [{**row, **cadence} for row, cadence in zip(BASE, CADENCE, strict=True)]


@pytest.fixture
def golden(con, store):
    store(
        [
            heartbeat(
                time=NINE + at,
                entity=f"/f{n}.py",
                type=kind,
                category="ai coding",
                ai_prompt_length=length,
                ai_session=AI_SESSION.get(at),
                ai_line_changes=ai_lines,
                human_line_changes=human_lines,
                ai_input_tokens=tokens_in,
                ai_output_tokens=tokens_out,
                is_write=is_write,
            )
            for n, (at, kind, length, ai_lines, human_lines, tokens_in, tokens_out, is_write) in (
                enumerate(BEATS)
            )
        ]
    )
    return evaluate(con, prompt.FEATURES)


def test_there_is_one_row_per_session_in_time_order(golden):
    assert len(golden) == 7


@pytest.mark.parametrize("session", range(7))
def test_each_session_has_the_numbers_worked_out_by_hand(golden, session):
    assert_same(golden[session], GOLDEN[session])


def test_every_prompt_feature_has_a_golden():
    assert [f.name for f in prompt.FEATURES] == list(GOLDEN[0])
    assert all(list(row) == list(GOLDEN[0]) for row in GOLDEN)


def test_the_sums_have_the_dtype_of_their_columns_and_do_not_overflow(golden):
    # 4,000,000,000 does not fit in 32 bits, and the column the line changes come from does.
    assert golden[4]["ai_line_changes_sum"] > 2**31
    assert isinstance(golden[0]["prompt_count"], int)


def test_a_prompt_count_of_one_is_documented_as_fixed_by_construction():
    count = next(f for f in prompt.FEATURES if f.name == "prompt_count")
    assert "`prompt_count == 1`" in count.definition
    assert "fixed by construction" in count.definition
