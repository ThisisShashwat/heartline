"""`heartline privacy`: what leaves this machine is redacted (architecture.md section 9)."""

from contextlib import closing
from pathlib import Path
from typing import Annotated

import duckdb
import typer

from heartline.commands import outputs
from heartline.commands.group import make_app
from heartline.commands.opening import open_readonly
from heartline.commands.options import (
    DEFAULT_DB,
    DbOption,
    JsonOption,
    KeepBranchOption,
    RawOption,
    SaltFileOption,
    ShiftWeeksOption,
    SubjectLabelOption,
    SubjectOption,
    WholeSecondsOption,
)
from heartline.commands.redaction import how, refuse_options_with_raw
from heartline.commands.render import emit_json, fail
from heartline.privacy.export import Redaction, export_heartbeats
from heartline.privacy.pseudonymize import DEFAULT_BRANCHES, LAST_PROJECT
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
    raw: RawOption = False,
    subject_label: SubjectLabelOption = None,
    keep_branch: KeepBranchOption = None,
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
    refuse_options_with_raw(
        raw,
        **{
            "--subject-label": subject_label is not None,
            "--keep-branch": keep_branch,
            "--shift-weeks": shift_weeks,
            "--whole-seconds": whole_seconds,
        },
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
    keep_branch: KeepBranchOption = None,
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Check a file for what must not leave the machine.

    The two passes an export runs before it writes: shapes that identify (email and IP addresses,
    user folders, WakaTime keys, long tokens, URLs with a query string) and the names the database
    holds for the subject (projects, branches, machines, paths), with this computer's user and host
    name. Exit status 0 when clean, 1 when anything is found. Without a database only the shapes
    and this computer's names are checked, and the output says so. The values an export keeps on
    purpose (`main` and the other default branches, the last-project placeholder and any
    `--keep-branch`) are not stored names to look for.
    """
    relation = "hl_file"
    with closing(duckdb.connect()) as memory:
        load_file(memory, file, relation)
        names = computer_names()
        note = None
        if db.exists():
            with open_readonly(db) as con, closing(con.cursor()) as cursor:
                found = resolve_subject(cursor, subject)
                kept = {*DEFAULT_BRANCHES, *(keep_branch or ()), LAST_PROJECT}
                names |= stored_names(cursor, found, kept, kept_words(memory, relation))
        else:
            note = f"no database at {db}: stored names were not checked"
        result = scan_relation(memory, relation, names)
    if as_json:
        emit_json(outputs.PrivacyScan, scan_as_dict(file, result))
    else:
        print_scan(result, note)
    if not result.clean:
        raise typer.Exit(1)


def scan_as_dict(file: Path, result: Scan) -> dict:
    counts = result.summary()
    hits = [{"column": h.column, "kind": h.kind, "values": h.values} for h in result.hits]
    return {"file": file, "clean": result.clean, **counts, "hits": hits}


def _names_looked_for(result: Scan, note: str | None) -> str:
    """The stored names counted, and this computer's said in words: how many it has depends on the
    machine (`report --all` does the same). A note means no database, so no stored name."""
    computer = "this computer's user and host names"
    return computer if note is not None else f"{result.stored} stored names, {computer}"


def print_scan(result: Scan, note: str | None) -> None:
    if result.clean:
        typer.echo(
            f"clean: checked {result.values} values against {_names_looked_for(result, note)} "
            f"and {result.patterns} patterns"
        )
    else:
        typer.echo(f"found {len(result.hits)} problems:")
        for hit in result.hits:
            typer.echo(f"  column {hit.column}: {hit.values} value(s) hold {hit.kind}")
    if note is not None:
        typer.echo(note)
