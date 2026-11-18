"""`heartline privacy`: what leaves this machine is redacted (architecture.md section 9)."""

from contextlib import closing
from pathlib import Path
from typing import Annotated

import duckdb
import typer

from heartline.commands.group import make_app
from heartline.commands.opening import open_readonly
from heartline.commands.options import DEFAULT_DB, DbOption, JsonOption, SubjectOption
from heartline.commands.render import fail, print_json
from heartline.privacy.export import Redaction, export_heartbeats
from heartline.privacy.pseudonymize import DEFAULT_BRANCHES
from heartline.privacy.salt import (
    create_salt,
    default_salt_file,
    file_mode_is_enforced,
    read_salt,
    salt_id,
)
from heartline.privacy.scan import (
    Scan,
    computer_names,
    kept_words,
    load_file,
    scan_relation,
    stored_names,
)
from heartline.store.queries import resolve_subject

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


ShiftWeeksOption = Annotated[
    int,
    typer.Option(
        "--shift-weeks",
        help="Move every time by this many whole weeks (negative moves it back). The weekday and "
        "the gaps stay. The report says the times were shifted and not by how much.",
    ),
]
WholeSecondsOption = Annotated[
    bool,
    typer.Option(
        "--whole-seconds",
        help="Cut every time to a whole second, as a Hackatime export has them.",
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
    shift_weeks: ShiftWeeksOption = 0,
    whole_seconds: WholeSecondsOption = False,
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
    if raw and (subject_label is not None or keep_branch or shift_weeks or whole_seconds):
        fail(
            "--subject-label, --keep-branch, --shift-weeks and --whole-seconds apply to a "
            "redacted export, not to --raw"
        )
    with open_readonly(db) as con:
        redaction = None
        if not raw:
            salt = read_salt(salt_file or default_salt_file(db))
            branches = DEFAULT_BRANCHES | set(keep_branch or ())
            redaction = Redaction(salt, branches, subject_label, shift_weeks, whole_seconds)
        done = export_heartbeats(con, subject, out, redaction, overwrite)
    if redaction is None:
        typer.echo(
            "warning: --raw writes unredacted identifiers (project, path and machine names) "
            f"to {out}. Do not share it.",
            err=True,
        )
    typer.echo(f"wrote {done.rows} heartbeats of {done.subject} to {done.path} ({how(redaction)})")
    typer.echo(f"report: {done.report_path}")


def how(redaction: Redaction | None) -> str:
    """The parenthesis of a write's summary line: raw, or the salt and what happened to the times.
    The shift is never named, since the number would let a reader undo it."""
    if redaction is None:
        return "raw"
    changes = redaction.time_treatment
    times = "" if changes == "kept" else f", times {changes}"
    return f"redacted, salt id {salt_id(redaction.salt)}{times}"


@app.command()
def scan(
    file: Annotated[
        Path,
        typer.Argument(
            metavar="FILE",
            exists=True,
            dir_okay=False,
            help="A .parquet or .json file to check.",
        ),
    ],
    subject: SubjectOption = None,
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Check a file for what must not leave the machine.

    The two passes an export runs before it writes: shapes that identify (email and IP addresses,
    user folders, WakaTime keys, long tokens, URLs with a query string) and the names the database
    holds for the subject (projects, branches, machines, paths), with this computer's user and host
    name. Exit status 0 when clean, 1 when anything is found. Without a database only the shapes
    and this computer's names are checked, and the output says so.
    """
    relation = "hl_file"
    with closing(duckdb.connect()) as memory:
        load_file(memory, file, relation)
        names = computer_names()
        note = None
        if db.exists():
            with open_readonly(db) as con, closing(con.cursor()) as cursor:
                found = resolve_subject(cursor, subject)
                names |= stored_names(cursor, found, (), kept_words(memory, relation))
        else:
            note = f"no database at {db}: stored names were not checked"
        result = scan_relation(memory, relation, names)
    if as_json:
        print_json(scan_as_dict(file, result))
    else:
        print_scan(result, note)
    if not result.clean:
        raise typer.Exit(1)


def scan_as_dict(file: Path, result: Scan) -> dict:
    counts = result.summary()
    hits = [{"column": h.column, "kind": h.kind, "values": h.values} for h in result.hits]
    return {"file": file, "clean": result.clean, **counts, "hits": hits}


def print_scan(result: Scan, note: str | None) -> None:
    if result.clean:
        typer.echo(
            f"clean: checked {result.values} values against {result.needles} names "
            f"and {result.patterns} patterns"
        )
    else:
        typer.echo(f"found {len(result.hits)} problems:")
        for hit in result.hits:
            typer.echo(f"  column {hit.column}: {hit.values} value(s) hold {hit.kind}")
    if note is not None:
        typer.echo(note)
