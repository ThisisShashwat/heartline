"""Where the validation time goes, and whether msgspec would help (T006).

msgspec is deliberately not a dependency. Run with
`uv run --with msgspec pytest -m slow -s tests/benchmarks/test_validation_alternatives.py`.
The tests skip without it. They print rows per second and assert nothing about speed.
"""

import time

import pytest
from pydantic import ConfigDict, create_model, model_validator

from benchmarks.rows import CLI_ROW, EXPORT_ROW
from heartline.model.heartbeat import Heartbeat
from heartline.model.time import normalize_time

pytestmark = pytest.mark.slow

CALLS = 200_000


def clean(row: dict) -> dict:
    """What Heartbeat does to a row, in one pass over the keys that are present."""
    out = {}
    for key, value in row.items():
        if isinstance(value, str):
            value = value.replace("\x00", "") or None
        elif isinstance(value, list):
            value = [v.replace("\x00", "") if isinstance(v, str) else v for v in value]
        out[key] = value
    for key in ("time", "created_at"):
        if out.get(key) is not None:
            out[key] = normalize_time(out[key])
    return out


def clean_for_msgspec(row: dict) -> dict:
    out = clean(row)
    if isinstance(out.get("source_row_id"), int):
        out["source_row_id"] = str(out["source_row_id"])  # msgspec does not turn numbers into text
    return out


_fields = {name: (info.annotation, info) for name, info in Heartbeat.model_fields.items()}
_config = ConfigDict(extra="forbid", frozen=True)
BarePydantic = create_model("BarePydantic", __config__=_config, **_fields)
CleaningPydantic = create_model(
    "CleaningPydantic",
    __config__=_config,
    __validators__={"clean": model_validator(mode="before")(classmethod(lambda cls, d: clean(d)))},
    **_fields,
)


def build_struct(msgspec):
    """The Heartbeat fields as a msgspec Struct. Built here so msgspec is imported lazily."""

    class Struct(msgspec.Struct, frozen=True):
        source_format: str
        time: float
        source_row_id: str | None = None
        created_at: float | None = None
        origin: str | None = None
        entity: str | None = None
        type: str | None = None
        category: str | None = None
        project: str | None = None
        branch: str | None = None
        language: str | None = None
        editor: str | None = None
        operating_system: str | None = None
        machine: str | None = None
        user_agent: str | None = None
        is_write: bool | None = None
        lineno: int | None = None
        lines: int | None = None
        cursorpos: int | None = None
        line_additions: int | None = None
        line_deletions: int | None = None
        project_root_count: int | None = None
        dependencies: list[str] | None = None
        ai_model: str | None = None
        ai_session: str | None = None
        ai_subscription_plan: str | None = None
        ai_input_tokens: int | None = None
        ai_output_tokens: int | None = None
        ai_cached_input_tokens: int | None = None
        ai_prompt_length: int | None = None
        ai_line_changes: int | None = None
        human_line_changes: int | None = None

    return Struct


def rate(fn, row: dict) -> float:
    start = time.perf_counter()
    for _ in range(CALLS):
        fn(row)
    return CALLS / (time.perf_counter() - start)


@pytest.mark.parametrize(("label", "row"), [("export row", EXPORT_ROW), ("cli row", CLI_ROW)])
def test_where_the_time_goes(label, row):
    msgspec = pytest.importorskip("msgspec")
    struct = build_struct(msgspec)

    def convert(r):
        return msgspec.convert(r, struct, strict=False)

    cleaned = clean_for_msgspec(row)
    variants = {
        "Heartbeat.model_validate (current)": (Heartbeat.model_validate, row),
        "pydantic, one model-level cleaner": (CleaningPydantic.model_validate, row),
        "pydantic, input already clean (no cleaning)": (BarePydantic.model_validate, cleaned),
        "cleaning alone": (clean, row),
        "msgspec.convert after cleaning": (lambda r: convert(clean_for_msgspec(r)), row),
        "msgspec.convert, input already clean": (convert, cleaned),
    }
    print(f"--- {label} ({len(row)} keys), {CALLS:,} calls each")
    for name, (fn, argument) in variants.items():
        print(f"{name:46s} {rate(fn, argument):>10,.0f} rows/s")
