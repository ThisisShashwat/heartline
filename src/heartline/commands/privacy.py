"""`heartline privacy`: what leaves this machine is redacted (architecture.md section 9)."""

from pathlib import Path
from typing import Annotated

import typer

from heartline.commands.group import make_app
from heartline.commands.opening import open_readonly
from heartline.commands.options import DEFAULT_DB, DbOption, SubjectOption
from heartline.commands.render import fail
from heartline.privacy.export import Redaction, export_heartbeats
from heartline.privacy.pseudonymize import DEFAULT_BRANCHES
from heartline.privacy.salt import (
    create_salt,
    default_salt_file,
    file_mode_is_enforced,
    read_salt,
    salt_id,
)

app = make_app(help="Redact what leaves this machine.", no_args_is_help=True)

SaltFileOption = Annotated[
    Path | None,
    typer.Option(
        "--salt-file",
        envvar="HEARTLINE_SALT_FILE",
        help="The salt file. heartline.salt beside the database when left out.",
        show_default=False,
    ),
]


@app.command()
def init(db: DbOption = DEFAULT_DB, salt_file: SaltFileOption = None) -> None:
    """Create the secret salt that keys the pseudonyms, once.

    The salt is 32 random bytes in a text file beside the database. It is never replaced: a new
    one would make the exports made after it unlinkable to the ones before. The database is not
    opened.
    """
    path = salt_file or default_salt_file(db)
    try:
        salt = create_salt(path)
    except FileNotFoundError:
        fail(f"cannot write {path}: the folder {path.parent} does not exist")
    except FileExistsError:
        fail(
            f"{path} already exists and is never replaced: a new salt would make new exports "
            "unlinkable to the old ones. Move the file aside yourself to start a new one."
        )
    typer.echo(f"salt written to {path} (id {salt_id(salt)})")
    typer.echo(
        "Keep it private and out of git: with the salt, project and path names can be guessed "
        "back from their pseudonyms."
    )
    if not file_mode_is_enforced():
        typer.echo(
            "Windows does not enforce file modes: any account that can open the folder can read it."
        )


@app.command()
def export(
    out: Annotated[
        Path,
        typer.Argument(
            metavar="OUT",
            dir_okay=False,
            help="The file to write, named .parquet or .json. The report goes beside it.",
        ),
    ],
    subject: SubjectOption = None,
    raw: Annotated[
        bool,
        typer.Option(
            "--raw",
            help="Write the heartbeats as stored, identifiers included. Needs no salt. Never "
            "share the file.",
        ),
    ] = False,
    subject_label: Annotated[
        str | None, typer.Option(help="Write this as the subject instead of its pseudonym.")
    ] = None,
    keep_branch: Annotated[
        list[str] | None,
        typer.Option(
            "--keep-branch",
            help="A branch name to leave as it is, besides main, master, develop, dev and trunk. "
            "Repeatable.",
        ),
    ] = None,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace OUT and its report when they exist.")
    ] = False,
    salt_file: SaltFileOption = None,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Write one subject's heartbeats to Parquet or JSON, redacted.

    Every identifying column is pseudonymised or dropped with the salt `heartline privacy init`
    made (docs/architecture.md section 9), and `OUT.report.json` beside the file counts what
    changed. `--raw` is the explicit opt-out: it writes the rows as stored and says so.
    """
    if raw and (subject_label is not None or keep_branch):
        fail("--subject-label and --keep-branch apply to a redacted export, not to --raw")
    with open_readonly(db) as con:
        redaction = None
        if not raw:
            salt = read_salt(salt_file or default_salt_file(db))
            branches = DEFAULT_BRANCHES | set(keep_branch or ())
            redaction = Redaction(salt, branches, subject_label)
        done = export_heartbeats(con, subject, out, redaction, overwrite)
    if redaction is None:
        typer.echo(
            "warning: --raw writes unredacted identifiers (project, path and machine names) "
            f"to {out}. Do not share it.",
            err=True,
        )
    how = "raw" if redaction is None else f"redacted, salt id {salt_id(redaction.salt)}"
    typer.echo(f"wrote {done.rows} heartbeats of {done.subject} to {done.path} ({how})")
    typer.echo(f"report: {done.report_path}")
