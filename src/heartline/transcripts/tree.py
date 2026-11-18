"""Predict the heartbeats of every transcript under a directory (the walk, the prediction, the
rewrite), in the order wakatime-cli concatenates them."""

from collections.abc import Sequence
from pathlib import Path

from heartline.transcripts.claude import read_lines, walk
from heartline.transcripts.lines import LogLine
from heartline.transcripts.predict import Predicted, predict_transcript
from heartline.transcripts.relabel import relabel_in_batches


def predict_tree(
    root: Path, *, sync_times: Sequence[float] | None = None, plugin: str | None = None
) -> list[Predicted]:
    """The heartbeats a sync of every transcript under `root` would send.

    The transcripts are taken in `filepath.WalkDir` order and their heartbeats concatenated, not
    sorted by time, and then the app ones are rewritten (`relabel.py`). `sync_times` are the epoch
    seconds at which syncs ran, which decide where the rewrite's batches begin and end; with none
    the whole tree is one sync. `plugin` is the hook's `--plugin` string (useragent.py has the
    default). The cutoff, the checkpoints and the 10 MiB tail are not modelled.
    """
    predicted: list[Predicted] = []
    for path in walk(root):
        lines = [item for item in read_lines(path) if isinstance(item, LogLine)]
        predicted.extend(predict_transcript(path, lines, plugin))
    return relabel_in_batches(predicted, sync_times)
