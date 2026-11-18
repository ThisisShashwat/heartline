"""Read Claude Code transcripts: walk a directory for `*.jsonl` and decode each line.

The walk and the line handling follow `transcriptPaths` and `parseTranscriptWithPrefix` in
wakatime-cli's pkg/ai/claude.go (docs/claude-parser-rules.md sections 3, 4 and 14):

- Every `*.jsonl` anywhere under the root is a transcript, `<session>/subagents/agent-*.jsonl`
  included. Entries of a directory are visited in lexical order and a directory is entered when it
  is reached, as `filepath.WalkDir` does, so a session's directory (and its subagents) comes before
  the `<session>.jsonl` file of the same name. That order matters later: the relabel of app
  heartbeats runs over the transcripts concatenated in walk order.
- An empty line is skipped, and a line that is not a JSON object is malformed: counted and skipped,
  never fatal. A field with an unexpected shape loses only itself (`heartline.transcripts.lenient`).
- Out of scope, as the rules say: the modification time cutoff, the 10 MiB tail of a large file and
  a line over 10 MiB, which wakatime-cli handles and a prediction states it assumes away.
"""

import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from heartline.transcripts.lines import LogLine

SUFFIX = ".jsonl"


@dataclass(frozen=True)
class Malformed:
    """A non-empty line that is not a JSON object, with where it was and why it was refused."""

    line_number: int
    reason: str


@dataclass
class Transcript:
    """One transcript read whole: its lines, what was refused, and how many lines were empty."""

    path: Path
    session_id: str  # the file name without `.jsonl`: the session until a line names one
    lines: list[LogLine] = field(default_factory=list)
    malformed: list[Malformed] = field(default_factory=list)
    empty: int = 0


def walk(root: Path) -> Iterator[Path]:
    """The transcripts under `root` in `filepath.WalkDir` order. Raises FileNotFoundError and
    NotADirectoryError for a root that is not a directory. A symlinked root is followed."""
    yield from _walk(root.resolve(strict=True))


def _walk(directory: Path) -> Iterator[Path]:
    if not directory.is_dir():
        raise NotADirectoryError(f"{directory} is not a directory")
    for entry in sorted(os.scandir(directory), key=lambda entry: entry.name):
        path = Path(entry.path)
        if entry.is_dir(follow_symlinks=False):
            yield from _walk(path)
        elif entry.name.endswith(SUFFIX) and entry.is_file():
            yield path


def session_id_of(path: Path) -> str:
    """`sessionIDFromPath`: the file name without its extension."""
    return path.stem


def read_lines(path: Path) -> Iterator[LogLine | Malformed]:
    """The lines of one transcript in file order, each a `LogLine` or a `Malformed`. Empty lines
    are not yielded. Raises OSError when the file cannot be read."""
    with path.open("rb") as handle:
        yield from parse_lines(handle)


def parse_lines(raw_lines: Iterable[bytes]) -> Iterator[LogLine | Malformed]:
    """`read_lines` over any iterable of lines, so it can be tried without a file."""
    yield from (item for item in _decode(raw_lines) if item is not None)


def read_transcript(path: Path) -> Transcript:
    """The whole transcript, with the malformed lines and the empty ones counted."""
    transcript = Transcript(path, session_id_of(path))
    with path.open("rb") as handle:
        for item in _decode(handle):
            if item is None:
                transcript.empty += 1
            elif isinstance(item, Malformed):
                transcript.malformed.append(item)
            else:
                transcript.lines.append(item)
    return transcript


def _decode(raw_lines: Iterable[bytes]) -> Iterator[LogLine | Malformed | None]:
    """Every line in order: a `LogLine`, a `Malformed`, or None for an empty line."""
    for number, raw in enumerate(raw_lines, 1):
        if not (text := _without_newline(raw)):
            yield None
            continue
        try:
            line = LogLine.model_validate_json(text)
        except ValidationError as error:
            yield Malformed(number, error.errors()[0]["msg"])
        else:
            line.line_number = number
            yield line


def _without_newline(raw: bytes) -> bytes:
    """The line as `bufio.ScanLines` hands it over: no `\\n`, and no `\\r` before it."""
    return raw.removesuffix(b"\n").removesuffix(b"\r")
