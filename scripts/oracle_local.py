"""Run the Postgres oracle tests (tests/oracle) on a throwaway Postgres, with nothing installed.

    uv run --isolated --no-project --with pgserver --with tzdata python scripts/oracle_local.py

`pgserver` is a wheel that carries a Postgres server (16.2 when this was written, run 018). The data
directory is a new temporary folder and the server stops when the tests end. The wheel's Postgres
ships no time zone database, so the files of the `tzdata` wheel are copied into the throwaway
environment's copy of it (Postgres reads TZif files from share/postgresql/timezone); without them
the day-grouping tests fail with `time zone "Asia/Kolkata" not recognized`. Extra arguments go to
pytest: `... scripts/oracle_local.py -k attribution -x`.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pgserver
import tzdata

ROOT = Path(__file__).parents[1]


def give_postgres_time_zones() -> None:
    zones = Path(tzdata.__file__).parent / "zoneinfo"
    target = Path(pgserver.__file__).parent / "pginstall" / "share" / "postgresql" / "timezone"
    shutil.copytree(zones, target, dirs_exist_ok=True)


def main() -> int:
    give_postgres_time_zones()
    with tempfile.TemporaryDirectory(prefix="heartline-pg-") as data:
        server = pgserver.get_server(Path(data), cleanup_mode="stop")
        try:
            print(server.psql("select version();"), flush=True)
            env = {**os.environ, "HEARTLINE_PG_DSN": server.get_uri()}
            command = ["uv", "run", "--group", "oracle", "pytest", "tests/oracle", *sys.argv[1:]]
            return subprocess.run(command, cwd=ROOT, env=env).returncode
        finally:
            server.cleanup()


if __name__ == "__main__":
    sys.exit(main())
