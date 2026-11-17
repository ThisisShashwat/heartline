"""Tell which format a JSON file is from its first top-level keys (architecture.md section 3).

| Format              | What gives it away                                              |
|---------------------|-----------------------------------------------------------------|
| `wakatime-cli-json` | the file is a top-level array                                   |
| `hackatime-export`  | the top-level key `export_info`                                 |
| `wakatime-dump`     | the top-level key `days`                                        |
| `hackatime-api`     | the top-level keys `total_seconds` and `heartbeats`             |

Only keys are looked at, one event at a time, and reading stops as soon as the format is known or
a top-level array that tells nothing begins, so a multi-gigabyte file is not read to the end.
"""

from typing import BinaryIO

import ijson

from heartline.ingest.stream import READ_SIZE

CLI = "wakatime-cli-json"
EXPORT = "hackatime-export"
DUMP = "wakatime-dump"
API = "hackatime-api"


def detect_format(stream: BinaryIO, read_size: int = READ_SIZE) -> str | None:
    """The format name, or None when the file matches none of them (or is not JSON)."""
    keys: set[str] = set()
    last_key = None
    try:
        for prefix, event, value in ijson.parse(stream, buf_size=read_size):
            if prefix == "" and event == "start_array":
                return CLI
            if prefix == "" and event == "map_key":
                last_key = value
                keys.add(last_key)
                if found := _format_of(keys):
                    return found
            elif event == "start_array" and prefix == last_key:
                return None  # the first big array of an object that matched nothing
    except ijson.JSONError:
        return None
    return None


def _format_of(keys: set[str]) -> str | None:
    if "export_info" in keys:
        return EXPORT
    if "days" in keys:
        return DUMP
    if {"total_seconds", "heartbeats"} <= keys:
        return API
    return None
