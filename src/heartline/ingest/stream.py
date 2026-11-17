"""Stream the items of a big JSON document without holding it in memory (architecture.md section 3).

`prefix` is an ijson path: `heartbeats.item` is each element of the top-level `heartbeats` array,
`item` each element of a top-level array.
"""

from collections.abc import Iterable, Iterator
from typing import Any, BinaryIO

import ijson

READ_SIZE = 64 * 1024  # bytes ijson reads from the stream at a time, its own default
SCALAR_EVENTS = frozenset({"null", "boolean", "integer", "double", "number", "string"})


def iter_items(stream: BinaryIO, prefix: str, read_size: int = READ_SIZE) -> Iterator[Any]:
    """Yield each value found at `prefix`, one at a time.

    `use_float=True` matters: without it ijson returns a `Decimal` for every non-integer number,
    and `time` has to stay a float for `normalize_time`. Integers stay `int`.
    """
    return ijson.items(stream, prefix, use_float=True, buf_size=read_size)


def read_header(
    stream: BinaryIO, keys: Iterable[str], stop_before: str, read_size: int = READ_SIZE
) -> dict[str, Any]:
    """The top-level scalar values of `keys` that come before the key `stop_before`.

    For files that put a few summary values ahead of a large array. It stops at the first of: all
    keys found, the `stop_before` key reached, or the end. It never reads the array, so a value
    written after it is reported missing and not loaded. Keys with an object or array value are
    ignored.
    """
    wanted = set(keys)
    found: dict[str, Any] = {}
    for prefix, event, value in ijson.parse(stream, use_float=True, buf_size=read_size):
        if prefix == "" and event == "map_key" and value == stop_before:
            break
        if prefix in wanted and event in SCALAR_EVENTS:
            found[prefix] = value
            if len(found) == len(wanted):
                break
    return found
