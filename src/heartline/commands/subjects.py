"""`heartline subjects`: make a subject out of part of another (backlog T097a, docs/cli.md)."""

from typing import Annotated

import typer

from heartline.commands import outputs
from heartline.commands.group import make_app
from heartline.commands.opening import open_writable
from heartline.commands.options import DEFAULT_DB, DbOption, JsonOption
from heartline.commands.render import console, emit_json, fail, plain, span, table
from heartline.store.subject_copy import Copied, copy_project

app = make_app(help="Make a subject out of part of another.", no_args_is_help=True)


@app.command(name="copy")
def copy_command(
    project: Annotated[
        str, typer.Option(help="The project to copy, named exactly as it is stored.")
    ],
    source: Annotated[str, typer.Option("--from", help="The subject that has the project.")],
    target: Annotated[
        str,
        typer.Option("--to", help="The subject to add the rows to. It is made when it is new."),
    ],
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Copy the heartbeats of one project of a subject into a subject of its own.

    Every engine, session, flag and report works on a subject, so this is how to ask about one
    project: copy it, then pass the new subject as `--subject`. The rows keep everything but their
    `seq`, key and import, and the source is not changed. Run it again and it adds nothing; copy
    a second project into the same subject and the subject holds both. Note that `cohort` counts
    the copy as a subject of its own, beside the one it came from.
    """
    if not db.exists():
        fail(f"no database at {db}. Run `heartline import` first.")
    with open_writable(db) as con:
        copied = copy_project(con, source, target, project)
    if as_json:
        emit_json(outputs.SubjectsCopy, _document(source, target, project, copied))
        return
    _show(source, target, project, copied)


def _document(source: str, target: str, project: str, copied: Copied) -> dict:
    return {
        "source": source,
        "target": target,
        "project": project,
        "import_id": copied.import_id,
        "read": copied.read,
        "inserted": copied.inserted,
        "duplicate": copied.duplicate,
        "time_range": [copied.first, copied.last],
    }


def _show(source: str, target: str, project: str, copied: Copied) -> None:
    listing = table(
        "Copied", "from", "project", "to", "read", "inserted", "duplicate", "time range (UTC)"
    )
    listing.add_row(
        plain(source),
        plain(project),
        plain(target),
        str(copied.read),
        str(copied.inserted),
        str(copied.duplicate),
        span(copied.first, copied.last),
    )
    console().print(listing)
