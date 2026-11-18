"""The `human` profile: one person at an editor, working days of a few blocks each.

**This is synthetic.** Everything below is invented to look like a person's day and was measured
from nobody: a seeded random generator made it, for tests and demos. What it assumes:

- The person lives in UTC and works a morning block, an afternoon block and, now and then, an
  evening one. Weekdays are mostly worked, Saturdays sometimes, Sundays rarely.
- Within a block there is something to do every 25 s on average (exponential gaps), and one in a
  hundred of those is a break of a few minutes.
- The editor plugin sends a heartbeat when the person changes file, saves (a write), or when two
  minutes have passed since the last one. That is how WakaTime-style plugins are documented to
  throttle, and it is what puts many gaps just above Hackatime's 120 s cap.
- Three projects of a dozen files each, in Python and TypeScript, with a Markdown or JSON file
  now and then. File lengths drift a few lines on every save.
"""

import random
from collections.abc import Iterator
from dataclasses import dataclass, field

from heartline.synth.clock import whole_seconds

HOUR_S = 3600
DAY_S = 24 * HOUR_S

# The chance that a day of the week (Monday is 0) is worked at all.
WORKED = (0.92, 0.92, 0.92, 0.92, 0.88, 0.35, 0.2)
# (chance, start hour, spread of the start in hours, shortest and longest length in hours)
BLOCKS = ((0.95, 9.5, 0.5, 2.5, 3.5), (0.9, 13.5, 0.5, 3.0, 4.0), (0.25, 20.0, 0.7, 1.0, 2.0))
ACTIVITY_GAP_S = 25.0  # mean time between things the person does
BREAK_CHANCE = 0.01  # of those things, the chance that a break follows
BREAK_MEDIAN_S = 360.0
BREAK_SPREAD = 0.8  # the sigma of the log of the break's length
SWITCH_CHANCE = 0.06  # of changing file (one in four of those changes the project too)
WRITE_CHANCE = 0.04  # of saving the file
THROTTLE_S = 120  # the plugin sends one heartbeat this often at the most when nothing else happens
DEBUGGING_CHANCE = 0.08

PROJECTS = {"synthetic-api": "Python", "synthetic-web": "TypeScript", "synthetic-tools": "Python"}
EXTENSIONS = {"Python": "py", "TypeScript": "ts"}
DEPENDENCIES = {"Python": ("flask", "sqlalchemy"), "TypeScript": ("react",)}
FOLDERS = ("src", "src/core", "src/views", "tests")
WORDS = ("auth", "billing", "cache", "config", "events", "forms", "models", "routes", "users")


@dataclass
class File:
    path: str
    language: str
    dependencies: tuple[str, ...]
    lines: int


@dataclass
class Project:
    name: str
    files: list[File] = field(default_factory=list)


def workspace(rng: random.Random) -> list[Project]:
    """The three projects, each with a dozen files (a Markdown or JSON file among them)."""
    projects = []
    for name, language in PROJECTS.items():
        project = Project(name)
        for n in range(12):
            if n == 10:
                path, kind, deps = f"/home/synthetic/{name}/README.md", "Markdown", ()
            elif n == 11:
                path, kind, deps = f"/home/synthetic/{name}/package.json", "JSON", ()
            else:
                folder = rng.choice(FOLDERS)
                word = rng.choice(WORDS)
                path = f"/home/synthetic/{name}/{folder}/{word}{n}.{EXTENSIONS[language]}"
                kind, deps = language, DEPENDENCIES[language]
            project.files.append(File(path, kind, deps, rng.randint(40, 400)))
        projects.append(project)
    return projects


def beats(rng: random.Random, first_midnight: int, days: int) -> Iterator[dict]:
    """The heartbeats of `days` days from the UTC midnight `first_midnight`, in time order, each at
    a whole second later than the one before."""
    projects = workspace(rng)
    work = (
        beat
        for start, end in schedule(rng, first_midnight, days)
        for beat in block(rng, projects, start, end)
    )
    return whole_seconds(work, first_midnight)


def schedule(rng: random.Random, first_midnight: int, days: int) -> Iterator[tuple[float, float]]:
    """The working blocks, as (start, end) epoch seconds, of `days` days from the UTC midnight
    `first_midnight`. The draws are made as the blocks are asked for, so a caller that generates
    each block before asking for the next draws in the order the profile always did."""
    for day in range(days):
        midnight = first_midnight + day * DAY_S
        weekday = (midnight // DAY_S + 3) % 7  # 1970-01-01 was a Thursday
        if rng.random() >= WORKED[weekday]:
            continue
        for chance, hour, spread, shortest, longest in BLOCKS:
            if rng.random() < chance:
                start = midnight + rng.gauss(hour, spread) * HOUR_S
                yield start, start + rng.uniform(shortest, longest) * HOUR_S


def block(rng: random.Random, projects: list[Project], start: float, end: float) -> Iterator[dict]:
    """One working block: the person does things and the plugin sends a heartbeat for some."""
    project = rng.choice(projects)
    file = rng.choice(project.files)
    now, sent = start, None
    while True:
        now += rng.expovariate(1 / ACTIVITY_GAP_S)
        if now >= end:
            return
        if rng.random() < BREAK_CHANCE:
            now += rng.lognormvariate(0.0, BREAK_SPREAD) * BREAK_MEDIAN_S
        switched = rng.random() < SWITCH_CHANCE
        if switched:
            project = rng.choice(projects) if rng.random() < 0.25 else project
            file = rng.choice(project.files)
        wrote = rng.random() < WRITE_CHANCE
        if sent is None or switched or wrote or now - sent >= THROTTLE_S:
            sent = now
            yield heartbeat(rng, project, file, now, wrote)


def heartbeat(rng: random.Random, project: Project, file: File, now: float, wrote: bool) -> dict:
    if wrote:
        file.lines = max(1, file.lines + rng.randint(-3, 8))
    debugging = rng.random() < DEBUGGING_CHANCE
    return {
        "time": now,
        "entity": file.path,
        "project": project.name,
        "language": file.language,
        "category": "debugging" if debugging else "coding",
        "is_write": wrote,
        "lines": file.lines,
        "lineno": rng.randint(1, file.lines),
        "cursorpos": rng.randint(1, 90),
        "dependencies": file.dependencies,
    }
