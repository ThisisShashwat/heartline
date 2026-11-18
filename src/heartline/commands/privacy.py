"""`heartline privacy`: what leaves this machine is redacted (architecture.md section 9)."""

from pathlib import Path
from typing import Annotated

import typer

from heartline.commands.group import make_app
from heartline.commands.options import DEFAULT_DB, DbOption
from heartline.commands.render import fail
from heartline.privacy.salt import create_salt, default_salt_file, file_mode_is_enforced, salt_id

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
