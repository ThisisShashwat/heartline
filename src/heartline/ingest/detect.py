"""Tell which format a JSON file is from its first top-level keys (architecture.md section 3).

| Format              | What gives it away                                              |
|---------------------|-----------------------------------------------------------------|
| `wakatime-cli-json` | the file is a top-level array                                   |
| `heartline-export`  | a top-level array whose first row has a `source_format` key     |
| `hackatime-export`  | the top-level key `export_info`                                 |
| `synthetic`         | `export_info` with a `synthetic` key, which `heartline synth` writes |
| `wakatime-dump`     | the top-level key `days`                                        |
| `hackatime-api`     | the top-level keys `total_seconds` and `heartbeats`             |

A Parquet export is not JSON, so `runner._detect` tells it by its first bytes before this runs.

Only keys are looked at, one event at a time, and reading stops as soon as the format is known or
a top-level array that tells nothing begins, so a multi-gigabyte file is not read to the end.
"""

from typing import BinaryIO

import ijson

from heartline.ingest.stream import READ_SIZE

CLI = "wakatime-cli-json"
HEARTLINE = "heartline-export"
EXPORT = "hackatime-export"
SYNTHETIC = "synthetic"
DUMP = "wakatime-dump"
API = "hackatime-api"
INFO = "export_info"


def detect_format(stream: BinaryIO, read_size: int = READ_SIZE) -> str | None:
    """The format name, or None when the file matches none of them (or is not JSON).

    An `export_info` is read to its end, which is a handful of keys, because `synthetic` among
    them (the file `heartline synth` writes) makes the file `synthetic` and not `hackatime-export`.
    """
    keys: set[str] = set()
    last_key = None
    try:
        events = ijson.parse(stream, buf_size=read_size)
        for prefix, event, value in events:
            if prefix == "" and event == "start_array":
                return HEARTLINE if _first_row_names_its_source(events) else CLI
            if prefix == "" and event == "map_key":
                last_key = value
                keys.add(last_key)
                if value != INFO and (found := _format_of(keys)):
                    return found
            elif prefix == INFO and event == "map_key" and value == SYNTHETIC:
                return SYNTHETIC
            elif prefix == INFO and event == "end_map":
                return EXPORT
            elif event == "start_array" and prefix == last_key:
                return None  # the first big array of an object that matched nothing
    except ijson.JSONError:
        return EXPORT if INFO in keys else None  # a file cut off inside `export_info`
    return EXPORT if INFO in keys else None


def _first_row_names_its_source(events) -> bool:
    """Whether the first element of the array that has just begun is an object with a
    `source_format` key of its own, which heartline's export writes and wakatime-cli's heartbeat
    does not. Nothing past the first row is read. A file cut off inside that row is not one."""
    try:
        if next(events, (None, None, None))[1] != "start_map":
            return False
        for prefix, event, value in events:
            if prefix == "item" and event == "map_key" and value == "source_format":
                return True
            if prefix == "item" and event == "end_map":
                return False
    except ijson.JSONError:
        pass
    return False


def _format_of(keys: set[str]) -> str | None:
    if "days" in keys:
        return DUMP
    if {"total_seconds", "heartbeats"} <= keys:
        return API
    return None
