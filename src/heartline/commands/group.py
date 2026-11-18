"""The root command group and the factory for every app: how errors and help text behave."""

import typer
from typer.core import TyperGroup

from heartline.commands.render import fail


class UserErrorGroup(TyperGroup):
    """Reports a ValueError (a bad option value, an unknown engine or zone) or an OSError (a file
    that cannot be read) from any command below it as `error: ...` with exit status 1.

    Anything else is a bug and keeps its traceback.
    """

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
