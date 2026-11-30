"""When a heartbeat reaches the server, by the tool that sent it (backlog T114, docs/synthetic.md).

`created_at` is the moment the server stored a heartbeat, and how long after its `time` that is
depends on who sent it. **Synthetic**: the numbers are invented to have the shape phase 3 found in a
real account (docs/signals.md "Arrival and editor fields") and are measured from nobody.

- An editor plugin's heartbeat is stored `EDITOR_LAG_S` = 1 s after it was made
  (`rows.CREATED_AFTER_S`, what every row had before T114). A real editor's median is 15 to 35 s,
  so this is the profile's cleanest case and makes the arrival features separate a person at an
  editor from an agent by more than any real account would.
- The Claude Code plugin syncs a session's heartbeats at most once a minute
  (docs/claude-parser-rules.md section 2), so its heartbeats are stored `AGENT_LAG_MIN_S` = 60 s
  late at the least. The lag beyond that is log-normal with a median of `AGENT_LAG_EXTRA_MEDIAN_S`
  = 60 s (so about two minutes in all) and a sigma of `AGENT_LAG_SPREAD` = 0.7. A real account also
  has Claude Code heartbeats stored within a minute (22 percent of its prompts), which no profile
  models.

The lag of an agent heartbeat is drawn from a generator of its own, seeded from the profile's seed,
so the profile's random stream is untouched: every time, entity and field of every profile is what
it was before, and only `created_at` and `updated_at` of an agent's heartbeats moved.
"""

import math
import random

from heartline.synth.ai import EDITOR as AGENT_EDITOR
from heartline.synth.rows import CREATED_AFTER_S as EDITOR_LAG_S

AGENT_LAG_MIN_S = 60
AGENT_LAG_EXTRA_MEDIAN_S = 60.0
AGENT_LAG_SPREAD = 0.7


def arrivals(seed: int) -> random.Random:
    """The generator the lags come from: the profile's seed under a key of its own."""
    return random.Random(f"{seed}:arrival")


def lag_s(rng: random.Random, beat: dict) -> int:
    """Whole seconds from `beat`'s time to the moment the server stored it."""
    if beat.get("editor") != AGENT_EDITOR:
        return EDITOR_LAG_S
    extra = rng.lognormvariate(math.log(AGENT_LAG_EXTRA_MEDIAN_S), AGENT_LAG_SPREAD)
    return AGENT_LAG_MIN_S + int(extra)
