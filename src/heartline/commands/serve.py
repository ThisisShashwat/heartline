"""`heartline serve`: the dashboard's API, read-only, on this machine unless told otherwise."""

import errno
import ipaddress
import socket
from typing import Annotated

import typer
import uvicorn

from heartline.commands.opening import open_readonly
from heartline.commands.options import DEFAULT_DB, DbOption
from heartline.commands.render import fail
from heartline.web.app import create_app
from heartline.web.frontend import BUNDLED, has_frontend

LOCAL_HOST = "127.0.0.1"

# What a checkout runs, in this order, to get the dashboard (the README and the install guide say
# the same): the second fails on a fresh checkout without the first.
BUILD_STEPS = ("npm --prefix web ci", "npm --prefix web run build")


def serve(
    host: Annotated[
        str,
        typer.Option(
            help="Address to listen on. Anything but a loopback address can be reached from other "
            "machines, and the server has no authentication."
        ),
    ] = LOCAL_HOST,
    port: Annotated[int, typer.Option(min=1, max=65535, help="Port to listen on.")] = 8000,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Serve the API of the dashboard over the database, read-only, until interrupted.

    The database is opened read-only, so another process can read it at the same time but none can
    import into it. The dashboard is at `/`, the API at `/api`, its schema at `/openapi.json` and
    its documentation at `/docs`.
    """
    with open_readonly(db):
        pass  # a missing or foreign file is an error line here, not a traceback from the app
    if port_is_taken(host, port):
        fail(f"port {port} is in use on {host}, pass --port with another number")
    if not is_loopback(host):
        typer.echo(
            f"warning: {host} is not a loopback address. Other machines can reach this server, "
            "it has no authentication and it shows the raw heartbeats: file paths, project "
            "names and times.",
            err=True,
        )
    typer.echo(f"serving {db} at http://{host}:{port}")
    if not has_frontend(BUNDLED):
        typer.echo(
            "note: the dashboard is not built here, so only the API is served. "
            f"From a checkout, build it once with `{BUILD_STEPS[0]}` and then `{BUILD_STEPS[1]}`.",
            err=True,
        )
    uvicorn.run(create_app(db), host=host, port=port, log_level="warning")


def port_is_taken(host: str, port: int) -> bool:
    """True when something else holds the port, found by binding it and letting go at once.

    `socket.create_server` sets `SO_REUSEADDR` where asyncio does (POSIX, never Windows), so the
    probe and uvicorn's own bind agree about a port in `TIME_WAIT` and about a second server that
    Windows would let in. Any other failure (a name that does not resolve, an address this machine
    has not got) is left for uvicorn to report.
    """
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        socket.create_server((host, port), family=family).close()
    except OSError as error:
        return error.errno == errno.EADDRINUSE
    return False


def is_loopback(host: str) -> bool:
    """True for `localhost` and for an IP address that only this machine can reach."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
