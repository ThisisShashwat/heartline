"""The root command group and the factory for every app: how errors and help text behave."""

import sys

import typer
from typer.core import TyperGroup

from heartline.commands.render import fail


class UserErrorGroup(TyperGroup):
    """Reports a ValueError (a bad option value, an unknown engine or zone) or an OSError (a file
    that cannot be read) from any command below it as `error: ...` with exit status 1.

    Anything else is a bug and keeps its traceback.
    """

    def main(self, *args, **kwargs):
        """Escapes what the output's encoding cannot hold. A pipe or a file on Windows is written in
        the ANSI code page, which has no byte for a project called `🚀 launch`, and Python's strict
        default made the first such cell an `error: 'charmap' codec ...` halfway through a table.
        `\\U0001f680` says which character it was where a `?` would not."""
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="backslashreplace")
        return super().main(*args, **kwargs)

    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except (ValueError, OSError) as error:
            fail(str(error))


def make_app(**options) -> typer.Typer:
    """A Typer app whose help is Markdown. Typer's default keeps the line breaks of a docstring,
    which leaves a paragraph wrapped in the source ragged at any other terminal width; Markdown
    wraps it again to the terminal."""
    return typer.Typer(rich_markup_mode="markdown", **options)
