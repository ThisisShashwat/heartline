"""What the robustness tests feed the readers: arbitrary JSON, and the fixtures' own rows with one
field spoiled."""

import json
from pathlib import Path

from hypothesis import strategies as st

from factories import heartbeat
from heartline.ingest.formats import (
    hackatime_api,
    hackatime_export,
    heartline_export,
    synthetic,
    wakatime_cli,
    wakatime_dump,
)

FIXTURES = Path(__file__).parents[1] / "fixtures"

# Every JSON value, as ijson or DuckDB would hand it over, plus what a Parquet column can hold that
# JSON text cannot: NaN and infinities.
JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers(-(10**30), 10**30) | st.floats() | st.text(max_size=20),
    lambda inner: (
        st.lists(inner, max_size=4) | st.dictionaries(st.text(max_size=8), inner, max_size=4)
    ),
    max_leaves=12,
)


# The same without what JSON text has no spelling for, and with the integers ijson reads (it refuses
# one beyond plus or minus 2**63 - 1, the lower limit itself included), for the files the tests
# write.
FINITE_JSON = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(-(2**63) + 1, 2**63 - 1)
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(max_size=20),
    lambda inner: (
        st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=8), inner, max_size=3)
    ),
    max_leaves=10,
)


def load(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def export_rows() -> list[dict]:
    return load(FIXTURES / "hackatime-export" / "export.json")["heartbeats"]


def api_rows() -> list[dict]:
    return load(FIXTURES / "hackatime-api" / "listing.json")["heartbeats"]


def dump_rows() -> list[dict]:
    days = load(FIXTURES / "wakatime-dump" / "dump.json")["days"]
    return [row for day in days for row in day["heartbeats"]]


def cli_rows() -> list[dict]:
    return load(FIXTURES / "wakatime-cli-json" / "heartbeats.json")


def heartline_rows() -> list[dict]:
    row = heartbeat(project="alpha", dependencies=["x"], ai_prompt_length=3).model_dump(mode="json")
    return [{**row, "source_format": "hackatime-export"}]


def keys_of(reader) -> list[str]:
    """The names a reader accepts, which are the names a spoiled row should reuse. The synthetic
    format reads rows by the export's rules."""
    reader = hackatime_export if reader is synthetic else reader
    return sorted(reader.COLUMNS if reader is hackatime_api else reader.ACCEPTED)


# reader module, rows that are its own (valid ones and rejects), the names its rows may have
READERS = [
    (hackatime_export, export_rows),
    (synthetic, export_rows),
    (hackatime_api, api_rows),
    (wakatime_dump, dump_rows),
    (wakatime_cli, cli_rows),
    (heartline_export, heartline_rows),
]


@st.composite
def spoiled_rows(draw, reader, rows) -> object:
    """One of the reader's own rows with a key set to any JSON value, or removed."""
    row = dict(draw(st.sampled_from([row for row in rows if isinstance(row, dict)])))
    key = draw(st.sampled_from(sorted({*row, *keys_of(reader)})))
    if draw(st.booleans()):
        row.pop(key, None)
    else:
        row[key] = draw(JSON_VALUES)
    return row


def any_row(reader, rows) -> st.SearchStrategy[object]:
    """Anything a reader may be handed as a row: any JSON value, an object of its own names with
    any values, or one of its own rows with one field spoiled."""
    names = st.sampled_from(keys_of(reader)) | st.text(max_size=6)
    return st.one_of(
        JSON_VALUES,
        st.dictionaries(names, JSON_VALUES, max_size=12),
        spoiled_rows(reader, rows()),
    )
