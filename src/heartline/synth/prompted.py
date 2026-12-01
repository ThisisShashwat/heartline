"""The `prompted` profile: a person working with an AI agent, one prompt at a time.

**This is synthetic.** It was invented to look like someone prompting Claude Code through a working
day and measured from nobody (a real person prompting an agent is what a labelled set would hold
on this side; this is not one). What it assumes:

- The person keeps the hours of the `human` profile: the same days, and a morning, an afternoon and
  now and then an evening block, in UTC. A block is one Claude session.
- A cycle is: the person writes a prompt (a median 90 s, log-normal), a heartbeat carries its
  length (10 characters and a log-normal median 90 more); the agent then works 3 to 25 tool
  results, a median 12 s apart as in the `autonomous` profile; the person reads the result
  (a median 150 s, log-normal) and, four times in ten, edits a file by hand (1 to 12 lines) before
  the next prompt. So the person is at the keyboard throughout and the pace comes in bursts.
"""

import math
import random
from collections.abc import Iterator
from itertools import chain

from heartline.synth import ai
from heartline.synth.clock import whole_seconds
from heartline.synth.human import Project, heartbeat, schedule, workspace

COMPOSE_MEDIAN_S = 90.0  # writing a prompt
REVIEW_MEDIAN_S = 150.0  # reading what came back
SPREAD = 0.7  # the sigma of the log of those two
PROMPT_EXTRA_LENGTH = 90.0  # the median of the characters beyond the first ten
BURST = (3, 25)  # tool results after a prompt
HAND_EDIT_CHANCE = 0.4
HAND_EDIT_LINES = (1, 12)


def beats(rng: random.Random, first_midnight: int, days: int) -> Iterator[dict]:
    """The heartbeats of `days` days from the UTC midnight `first_midnight`, in time order."""
    projects = workspace(rng)
    sessions = (
        cycles(rng, projects, start, end, f"synthetic-session-{number}")
        for number, (start, end) in enumerate(schedule(rng, first_midnight, days), 1)
    )
    return whole_seconds(chain.from_iterable(sessions), first_midnight)


def cycles(
    rng: random.Random, projects: list[Project], start: float, stop: float, session: str
) -> Iterator[dict]:
    """One working block: prompt, agent burst, review, and maybe a hand edit, until `stop`."""
    project = rng.choice(projects)
    file = rng.choice(project.files)
    now = start
    while True:
        now += rng.lognormvariate(math.log(COMPOSE_MEDIAN_S), SPREAD)
        if now >= stop:
            return
        length = 10 + int(rng.lognormvariate(math.log(PROMPT_EXTRA_LENGTH), SPREAD))
        yield ai.beat(rng, project, file, now, session, prompt=length)
        for _ in range(rng.randint(*BURST)):
            now += ai.tool_gap(rng)
            project, file = ai.touch(rng, projects, project, file)
            yield ai.beat(rng, project, file, now, session)
        now += rng.lognormvariate(math.log(REVIEW_MEDIAN_S), SPREAD)
        if rng.random() < HAND_EDIT_CHANCE:
            edit = heartbeat(rng, project, file, now, True)
            yield edit | {"human_line_changes": rng.randint(*HAND_EDIT_LINES)}
