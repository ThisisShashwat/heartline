"""The command tree as the tests walk it, so that a new command is held to the rules at once."""

import typer

from heartline.cli import app


def runnable() -> dict[str, dict]:
    """Every command a user can run, by its words, with its parameters by name: the leaves, and
    the groups that run without a subcommand."""
    found = {}

    def walk(command, words):
        below = getattr(command, "commands", {})
        if words and (not below or command.invoke_without_command):
            found[" ".join(words)] = {param.name: param for param in command.params}
        for name, sub in below.items():
            walk(sub, (*words, name))

    walk(typer.main.get_command(app), ())
    return found


COMMANDS = runnable()
