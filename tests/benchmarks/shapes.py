"""Three shapes of heartbeats, built inside DuckDB from `range()`, for the 10 million row pass.

Each shape is a number of runs, a run being `per_run` heartbeats `step` seconds apart (plus a
fraction of `jitter`), and a run starting `period` seconds after the one before it (give or take
`offset_jitter`), so a run is a session at the usual 900 s threshold and the pause between two is
longer than that. Times rise with the row number, so each chunk of the build is already in time
order. The shapes are the three profiles of `heartline synth`, in outline only: the pass measures
volume, and a subject of 10 million rows is about twenty years of one person's heartbeats.

- `human`: runs of 800 heartbeats 12 s apart (about 2.7 hours) every 4 hours, six projects, edits
  now and then, no AI columns.
- `autonomous`: runs of 5,000 heartbeats exactly 5 s apart (about 7 hours) every 8 hours, one
  category (`ai coding`), few files, a prompt at the start of each run, tokens on every fifth row.
- `prompted`: runs of 1,500 heartbeats 6 s apart (2.5 hours) every 4 hours, a mix of `coding` and
  `ai coding`, a prompt every 40th row, tokens on every seventh `ai coding` row.
"""

from dataclasses import dataclass

from heartline.store.insert import KEY_COLUMNS, _key_part

BASE = 1_700_000_000.0
CHUNK = 500_000
SUBJECT = "bench"


@dataclass(frozen=True)
class Shape:
    per_run: int
    step: float
    jitter: float
    period: int
    offset_jitter: int
    columns: dict[
        str, str
    ]  # a column, and its SQL over i (the row), r (the run), k (the place in it)

    def time_sql(self) -> str:
        return (
            f"{BASE} + r * {self.period} + (hash(r) % {self.offset_jitter}) + k * {self.step}"
            f" + (hash(i) % 1000) / 1000.0 * {self.jitter}"
        )


HUMAN = Shape(
    per_run=800,
    step=12.0,
    jitter=10.0,
    period=14_400,
    offset_jitter=3_600,
    columns={
        "project": "'proj' || (r % 6)",
        "entity": "'/home/dev/' || project || '/src/file' || ((i // 7) % 400) || '.py'",
        "type": "'file'",
        "category": "'coding'",
        "branch": "'main'",
        "language": "CASE r % 3 WHEN 0 THEN 'Python' WHEN 1 THEN 'TypeScript' ELSE 'Go' END",
        "editor": "'vscode'",
        "operating_system": "'linux'",
        "machine": "'laptop'",
        "is_write": "hash(i) % 5 = 0",
        "lineno": "(i % 300)::INTEGER",
    },
)

AUTONOMOUS = Shape(
    per_run=5_000,
    step=5.0,
    jitter=0.0,
    period=28_800,
    offset_jitter=1_000,
    columns={
        "entity": "'/work/repo/src/mod' || (i % 50) || '.py'",
        "type": "'file'",
        "category": "'ai coding'",
        "project": "'agent' || (r % 3)",
        "branch": "'agent-work'",
        "language": "'Python'",
        "editor": "'claude-code'",
        "operating_system": "'linux'",
        "machine": "'runner'",
        "is_write": "i % 3 = 0",
        "ai_model": "'claude-sonnet-5-5'",
        "ai_session": "'session' || r",
        "ai_input_tokens": "CASE WHEN i % 5 = 0 THEN 1000 + (hash(i) % 5000) END::BIGINT",
        "ai_output_tokens": "CASE WHEN i % 5 = 0 THEN 100 + (hash(i) % 900) END::BIGINT",
        "ai_prompt_length": "CASE WHEN k = 0 THEN 800 END::INTEGER",
    },
)

PROMPTED = Shape(
    per_run=1_500,
    step=6.0,
    jitter=4.0,
    period=14_400,
    offset_jitter=2_400,
    columns={
        "entity": "'/home/dev/app/src/file' || ((i // 5) % 120) || '.py'",
        "type": "'file'",
        "category": "CASE WHEN i % 5 < 2 THEN 'coding' ELSE 'ai coding' END",
        "project": "'app' || (r % 2)",
        "branch": "'main'",
        "language": "'Python'",
        "editor": "'claude-code'",
        "operating_system": "'linux'",
        "machine": "'laptop'",
        "is_write": "hash(i) % 3 = 0",
        "ai_model": "CASE WHEN i % 5 >= 2 THEN 'claude-sonnet-5-5' END",
        "ai_session": "'session' || r",
        "ai_input_tokens": "CASE WHEN i % 35 IN (7, 14, 28) THEN 2000 + hash(i) % 4000 END::BIGINT",
        "ai_output_tokens": "CASE WHEN i % 35 IN (7, 14, 28) THEN 200 + hash(i) % 800 END::BIGINT",
        "ai_prompt_length": "CASE WHEN i % 40 = 0 THEN 30 + (hash(i) % 370) END::INTEGER",
    },
)

SHAPES = {"human": HUMAN, "autonomous": AUTONOMOUS, "prompted": PROMPTED}


def insert_sql(shape: Shape, import_id: int, start: int, stop: int, subject: str = SUBJECT) -> str:
    """The statement that inserts rows `start` to `stop` of the shape for `subject`, with their
    dedupe keys."""
    names = ["time", *shape.columns]
    parts = ", ".join(_key_part(c) if c in names else "NULL" for c in KEY_COLUMNS)
    expressions = ", ".join(
        f"{expression} AS {name}"
        for name, expression in [("time", shape.time_sql()), *shape.columns.items()]
    )
    return f"""
        INSERT INTO heartbeats
            (seq, subject, import_id, dedupe_key, source_format, {", ".join(names)})
        SELECT nextval('seq'), '{subject}', {import_id},
               dedupe_key([CAST('{subject}' AS VARCHAR), {parts}]),
               'hackatime-export', {", ".join(names)}
        FROM (
            SELECT {expressions}
            FROM (
                SELECT i, i // {shape.per_run} AS r, i % {shape.per_run} AS k
                FROM range({start}, {stop}) t(i)
            )
        )
    """
