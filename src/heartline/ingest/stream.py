"""Stream the items of a big JSON document without holding it in memory (architecture.md section 3).

`prefix` is an ijson path: `heartbeats.item` is each element of the top-level `heartbeats` array,
`item` each element of a top-level array.
"""

from collections.abc import Iterator
from typing import Any, BinaryIO

import ijson

READ_SIZE = 64 * 1024  # bytes ijson reads from the stream at a time, its own default


def iter_items(stream: BinaryIO, prefix: str, read_size: int = READ_SIZE) -> Iterator[Any]:
    """Yield each value found at `prefix`, one at a time.

    `use_float=True` matters: without it ijson returns a `Decimal` for every non-integer number,
    and `time` has to stay a float for `normalize_time`. Integers stay `int`.
    """
    return ijson.items(stream, prefix, use_float=True, buf_size=read_size)
