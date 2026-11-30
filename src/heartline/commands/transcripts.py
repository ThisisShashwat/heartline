"""`heartline transcripts`: the heartbeats wakatime-cli would make from Claude Code transcripts."""

from pathlib import Path
from typing import Annotated

import typer

from heartline.commands.group import make_app
from heartline.commands.opening import open_writable
from heartline.commands.options import DEFAULT_DB, DbOption, bound
from heartline.commands.render import console, fail, plain, table
from heartline.durations.base import check_zone
from heartline.transcripts.predict import APP, FILE
from heartline.transcripts.store import (
    SOURCE_FORMAT,
    Machine,
    observed_sync_times,
    store_predicted,
)
from heartline.transcripts.tree import Prediction, scan_tree
from heartline.transcripts.useragent import WAKATIME_CLI_VERSION

app = make_app(
    help="Claude Code transcripts: what heartbeats wakatime-cli would make from them.",
    no_args_is_help=True,
)

LISTED = 20  # transcripts shown in the table


@app.command()
def predict(
    root: Annotated[
        Path,
        typer.Argument(
            exists=True, file_okay=False, help="A projects directory, such as ~/.claude/projects."
        ),
    ],
    subject: Annotated[
        str, typer.Option(help="The label to store the predicted heartbeats under.")
    ],
    sync_time: Annotated[
        list[str] | None,
        typer.Option(
            metavar="WHEN",
            help="When a sync ran: epoch seconds, a date or an ISO 8601 time, repeatable. The "
            "app heartbeats are rewritten per sync, so these decide which become file "
            "heartbeats. With none, the whole tree is one sync, which rewrites the most.",
        ),
    ] = None,
    sync_times_from: Annotated[
        str | None,
        typer.Option(
            metavar="SUBJECT",
            help="Take the syncs from the heartbeats Hackatime recorded: every distinct "
            "`created_at` of this subject, in the same database, is one sync. Added to any "
            "--sync-time.",
        ),
    ] = None,
    tz: Annotated[
        str, typer.Option(help="Time zone in which a --sync-time with no offset is read.")
    ] = "UTC",
    plugin: Annotated[
        str | None,
        typer.Option(help="The --plugin string of the hook. Its own, built from the transcript."),
    ] = None,
    os_name: Annotated[
        str | None,
        typer.Option(
            "--os",
            help="The OS wakatime-cli ran on (linux, windows, darwin). Adds wakatime-cli's header "
            "to the user agent, which is where Hackatime reads the OS. Without it the "
            "operating system is left empty.",
        ),
    ] = None,
    cli_version: Annotated[
        str, typer.Option(help="wakatime-cli's version, for the header that --os adds.")
    ] = WAKATIME_CLI_VERSION,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Predict the heartbeats of every transcript under ROOT and store them as claude-predicted.

    The rules are docs/claude-parser-rules.md. The prediction assumes the first sync reads
    everything: the cutoff, the checkpoints and the 10 MiB tail of a large file are not modelled.
    Predicting the same tree again under the same subject inserts nothing.
    """
    check_zone(tz)
    syncs = [bound(text, tz, "--sync-time") for text in sync_time or []]
    machine = None if os_name is None else Machine(cli_version, os_name)
    with open_writable(db) as con:
        if sync_times_from is not None:
            observed = observed_sync_times(con, sync_times_from)
            if not observed:
                fail(f"subject {sync_times_from!r} has no heartbeats with a created_at")
            syncs += observed
        prediction = scan_tree(root, sync_times=syncs or None, plugin=plugin)
        if not prediction.transcripts:
            fail(f"no *.jsonl transcripts under {root}")
        meta = {"root": str(root), "sync_times": syncs, "plugin": plugin, "os": os_name}
        if sync_times_from is not None:
            meta["sync_times_from"] = sync_times_from
        stored = store_predicted(con, subject, prediction.heartbeats, root.name, machine, meta)
    _show(root, prediction, subject, stored.inserted, stored.duplicate)


def _show(root: Path, prediction: Prediction, subject: str, inserted: int, duplicate: int) -> None:
    kinds = [beat.entity_type for beat in prediction.heartbeats]
    files = prediction.transcripts
    console().print(
        plain(
            f"{len(files)} transcripts, {sum(c.lines for c in files)} lines, "
            f"{sum(c.malformed for c in files)} malformed and {sum(c.empty for c in files)} empty "
            f"skipped, {sum(c.heartbeats for c in files)} heartbeats predicted"
        )
    )
    listing = table(None, "transcript", "lines", "malformed", "heartbeats")
    for count in files[:LISTED]:
        listing.add_row(
            plain(count.path.relative_to(root.resolve()).as_posix()),
            str(count.lines),
            str(count.malformed),
            str(count.heartbeats),
        )
    console().print(listing)
    if len(files) > LISTED:
        console().print(plain(f"{len(files) - LISTED} more transcripts."))
    console().print(
        plain(
            f"After the rewrite: {len(kinds)} heartbeats, {kinds.count(FILE)} file and "
            f"{kinds.count(APP)} app. Stored under {subject} as {SOURCE_FORMAT}: "
            f"{inserted} inserted, {duplicate} duplicate."
        )
    )
