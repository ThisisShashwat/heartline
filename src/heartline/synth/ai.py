"""What an AI-coding heartbeat looks like, for the two profiles that have them (T060).

Claude Code's plugin sends `ai coding` heartbeats for the prompts and the tool results of a
session (docs/claude-parser-rules.md): a file heartbeat on the file the agent touched, with the
lines it changed, the tokens it spent and, on the one that carries a prompt, the prompt's length.
**Synthetic**: the sizes and the odds here are invented, for tests and demos, and measured from
no session.
"""

import math
import random

from heartline.synth.human import File, Project

AGENT = (
    "wakatime/v2.28.4 (linux-6.1.0-x86_64) go1.24.0 claude-code/2.1.0 claude-code-wakatime/1.0.0"
)
TOOL_GAP_MEDIAN_S = 12.0  # between two tool results while the agent works
TOOL_GAP_SPREAD = 0.5  # the sigma of the log of that gap: seldom under 5 s or over 30 s
EDITOR = "claude-code"  # the plugin's name in `editor`, which is how a row is told to be an agent's
MODEL = "opus/4-5"
EDIT_CHANCE = 0.5  # of a tool result that it changed the file
TOKEN_CHANCE = 0.5  # of a heartbeat that it carries the tokens spent since the last one
SWITCH_CHANCE = 0.3  # of a tool result that it is on another file than the one before


def tool_gap(rng: random.Random) -> float:
    """Seconds until the agent's next tool result."""
    return rng.lognormvariate(math.log(TOOL_GAP_MEDIAN_S), TOOL_GAP_SPREAD)


def touch(rng: random.Random, projects: list[Project], project: Project, file: File):
    """The project and file the agent works on next: usually another file of the same project,
    one time in ten another project."""
    if rng.random() < SWITCH_CHANCE:
        project = rng.choice(projects) if rng.random() < 0.1 else project
        file = rng.choice(project.files)
    return project, file


def beat(
    rng: random.Random,
    project: Project,
    file: File,
    now: float,
    session: str,
    prompt: int | None = None,
) -> dict:
    """An `ai coding` heartbeat on `file`. With `prompt` it is the heartbeat that carries a prompt
    of that many characters. Otherwise it is a tool result, which changed the file with the odds
    of `EDIT_CHANCE`."""
    edited = prompt is None and rng.random() < EDIT_CHANCE
    if edited:
        file.lines = max(1, file.lines + rng.randint(-5, 40))
    spent = rng.random() < TOKEN_CHANCE
    return {
        "time": now,
        "entity": file.path,
        "project": project.name,
        "language": file.language,
        "category": "ai coding",
        "editor": EDITOR,
        "user_agent": AGENT,
        "is_write": edited,
        "lines": file.lines,
        "dependencies": file.dependencies,
        "ai_model": MODEL,
        "ai_session": session,
        "ai_prompt_length": prompt,
        "ai_line_changes": rng.randint(1, 80) if edited else None,
        "ai_input_tokens": rng.randint(200, 20_000) if spent else None,
        "ai_output_tokens": rng.randint(20, 3_000) if spent else None,
    }
