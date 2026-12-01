"""`heartline demo`: the static demo, a site over synthetic data that needs no server (T098, T101).

The demo is built by `heartline.demo`, which needs the repository's checkout and its development
tools, so it is imported only when a command runs.
"""

from pathlib import Path
from typing import Annotated

import typer

from heartline.commands.group import make_app
from heartline.commands.render import console, plain

DEFAULT_OUT = Path("build") / "demo"

app = make_app(help="Build the static demo: synthetic data, no server.", no_args_is_help=True)


@app.command()
def build(
    out: Annotated[
        Path,
        typer.Option(
            "--out",
            file_okay=False,
            help="The folder to build the site into (gitignored `build/demo` by default). It must "
            "be new, empty or an earlier demo build.",
        ),
    ] = DEFAULT_OUT,
    public: Annotated[
        bool,
        typer.Option(
            "--public",
            help="Build the copy for a public site: its documentation is the user guide and the "
            "reference pages only, and the build fails if any file of the folder holds a personal "
            "or internal marker (a name, a home folder, the log of runs, a real account's "
            "figures). Into a new folder or an earlier public build.",
        ),
    ] = False,
) -> None:
    """Build the whole demo into one folder: the documentation, a sample report, the dashboard with
    its snapshot, and a home page that links them, all as files with relative links.

    It runs from a checkout of the repository, with `npm` and the documentation tools installed,
    and takes a few minutes. Nothing is published: open `index.html`, or upload the folder. The
    full documentation is the repository's `docs/` as it stands, internal notes included, so a
    folder for a public site is built with `--public`.
    """
    from heartline.demo.site import build_site

    home = build_site(out, public)
    console().print(plain(f"built the {'public ' if public else ''}demo into {out}"))
    console().print(plain(f"open {home}"))


@app.command()
def snapshot(
    out: Annotated[
        Path,
        typer.Option("--out", file_okay=False, help="An existing folder to write demo-data.js in."),
    ],
) -> None:
    """Write the snapshot the dashboard's demo build reads, `demo-data.js`, from a new synthetic
    database. It is every answer the dashboard can ask of the API, as one script."""
    from heartline.demo.site import build_snapshot_only

    target = build_snapshot_only(out)
    console().print(plain(f"wrote {target}. It is synthetic data."))
