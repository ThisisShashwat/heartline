"""The `autonomous` profile: an agent working a tool loop, day and night, with nobody there.

**This is synthetic.** It was invented to look like a Claude Code session left to run and measured
from nothing (a real autonomous run is what a `runs.jsonl` labels; this is not one). What it
assumes:

- Runs of 2 to 5 hours, one after another, each starting a median 25 minutes after the one before
  ended (log-normal, so about a quarter of the gaps are under the 15 minutes that would join two
  runs into one session). The first starts within the first hour. Nights and weekends are like
  any other time.
- A run opens with one prompt of 600 to 3,000 characters and then nothing from a person.
- After that a tool result arrives about every 12 s (`ai.tool_gap`: log-normal, so seldom under 5 s
  or over 30 s, and never a break), and each one is a heartbeat. Half of them change the file by
  1 to 80 lines, three in ten are on another file, and no human edits anything.
"""

import math
import random
from collections.abc import Iterator

from heartline.synth import ai
from heartline.synth.clock import whole_seconds
from heartline.synth.human import DAY_S, HOUR_S, workspace

RUN_HOURS = (2.0, 5.0)
BETWEEN_RUNS_MEDIAN_S = 25 * 60.0
BETWEEN_RUNS_SPREAD = 0.8  # the sigma of the log of the gap between runs
PROMPT_LENGTH = (600, 3000)


def beats(rng: random.Random, first_midnight: int, days: int) -> Iterator[dict]:
    """The heartbeats of `days` days from the UTC midnight `first_midnight`, in time order."""
    return whole_seconds(runs(rng, first_midnight, days), first_midnight)


def runs(rng: random.Random, first_midnight: int, days: int) -> Iterator[dict]:
    projects = workspace(rng)
    end = first_midnight + days * DAY_S
    start = first_midnight + rng.uniform(0, HOUR_S)
    number = 0
    while start < end:
        number += 1
        stop = min(end, start + rng.uniform(*RUN_HOURS) * HOUR_S)
        yield from run(rng, projects, start, stop, f"synthetic-session-{number}")
        start = stop + rng.lognormvariate(math.log(BETWEEN_RUNS_MEDIAN_S), BETWEEN_RUNS_SPREAD)


def run(rng: random.Random, projects: list, start: float, stop: float, session: str) -> Iterator:
    """One run: the opening prompt, then a tool result every few seconds until `stop`."""
    project = rng.choice(projects)
    file = rng.choice(project.files)
    now = start
    yield ai.beat(rng, project, file, now, session, prompt=rng.randint(*PROMPT_LENGTH))
    while True:
        now += ai.tool_gap(rng)
        if now >= stop:
            return
        project, file = ai.touch(rng, projects, project, file)
        yield ai.beat(rng, project, file, now, session)
