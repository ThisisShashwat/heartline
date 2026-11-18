"""Predict the heartbeats of every transcript under a directory (the walk, the prediction, the
rewrite), in the order wakatime-cli concatenates them."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from heartline.transcripts.claude import read_transcript, walk
from heartline.transcripts.predict import Predicted, predict_transcript
from heartline.transcripts.relabel import relabel_in_batches


@dataclass(frozen=True)
class TranscriptCount:
    """What reading and predicting one transcript came to."""

    path: Path
    lines: int  # lines that decoded
    malformed: int
    empty: int
    heartbeats: int  # predicted from it, before the rewrite


@dataclass(frozen=True)
class Prediction:
    heartbeats: list[Predicted]  # after the rewrite
    transcripts: list[TranscriptCount]  # in walk order


def scan_tree(
    root: Path, *, sync_times: Sequence[float] | None = None, plugin: str | None = None
) -> Prediction:
    """The heartbeats a sync of every transcript under `root` would send, and what was read.

    The transcripts are taken in `filepath.WalkDir` order and their heartbeats concatenated, not
    sorted by time, and then the app ones are rewritten (`relabel.py`). `sync_times` are the epoch
    seconds at which syncs ran, which decide where the rewrite's batches begin and end; with none
    the whole tree is one sync. `plugin` is the hook's `--plugin` string (useragent.py has the
    default). The cutoff, the checkpoints and the 10 MiB tail are not modelled.
    """
    predicted: list[Predicted] = []
    counts: list[TranscriptCount] = []
    for path in walk(root):
        transcript = read_transcript(path)
        made = predict_transcript(path, transcript.lines, plugin)
        counts.append(
            TranscriptCount(
                path, len(transcript.lines), len(transcript.malformed), transcript.empty, len(made)
            )
        )
        predicted.extend(made)
    return Prediction(relabel_in_batches(predicted, sync_times), counts)


def predict_tree(
    root: Path, *, sync_times: Sequence[float] | None = None, plugin: str | None = None
) -> list[Predicted]:
    """`scan_tree`'s heartbeats alone."""
    return scan_tree(root, sync_times=sync_times, plugin=plugin).heartbeats
