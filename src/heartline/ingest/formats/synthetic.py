"""The file `heartline synth` writes: a Hackatime export that says it is synthetic.

The shape is exactly `hackatime_export`'s, and its rows are read by the same parser. What differs
is the label: a file whose `export_info` holds a `synthetic` entry is stored with
`source_format = 'synthetic'`, so no query, report or model can mistake generated heartbeats for a
person's (docs/synthetic.md).
"""

from collections.abc import Iterator
from typing import BinaryIO

from heartline.ingest.formats import hackatime_export
from heartline.ingest.rows import Rejected, map_row
from heartline.ingest.stream import iter_items
from heartline.model.heartbeat import Heartbeat

SOURCE_FORMAT = "synthetic"
PREFIX = hackatime_export.PREFIX
MARKER = "synthetic"  # the key of `export_info` that makes a file this format


def read(stream: BinaryIO) -> Iterator[Heartbeat | Rejected]:
    """Yield a `Heartbeat` or a `Rejected` for each row of the file, in file order."""
    for index, raw in enumerate(iter_items(stream, PREFIX)):
        yield parse_row(index, raw)


def parse_row(index: int, raw: object) -> Heartbeat | Rejected:
    return map_row(
        index,
        raw,
        SOURCE_FORMAT,
        hackatime_export.ACCEPTED,
        hackatime_export.RENAMES,
        hackatime_export.IGNORED,
    )
