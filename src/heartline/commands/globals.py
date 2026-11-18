"""The options given once before the command name, as defaults for every command that has them."""


def subcommand_defaults(group, values: dict[str, object]) -> dict:
    """A default map for the commands below `group`, in the shape Click reads it.

    A command gets the entries of `values` that name one of its own parameters (`--json` is
    `as_json` in every command) and are not None, and a group's subcommands are nested under their
    names. An option given on the command itself still wins, and a value here beats an environment
    variable the command reads.
    """
    return {
        name: _command_defaults(sub, values) for name, sub in getattr(group, "commands", {}).items()
    }


def _command_defaults(command, values: dict[str, object]) -> dict:
    own = {
        param.name: values[param.name]
        for param in command.params
        if values.get(param.name) is not None
    }
    return own | subcommand_defaults(command, values)
