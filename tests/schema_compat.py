"""Whether one version of a JSON Schema can still describe what the other describes (T091).

A consumer of a document reads the keys it knows, so what breaks it is a key that is gone, a key
whose type changed, or a key that was always there and may now be missing. A key that is new, or an
`anyOf` that gained a member, breaks nobody and keeps the major version (docs/schemas.md).
"""

# A break that was accepted without a new major, with why: the schema's name and the line
# `breaking_changes` gives for it. docs/schemas.md says when this is right. Each must still be a
# break of the release's frozen copy, so the entry goes when a release is frozen again.
ACCEPTED = {
    ("cohort-table", "$.window|array[] was number and is anyOf(null, number)"): (
        "an open end of the window was always written as null (`cohort.write._bound`) and the "
        "model said number, so `cohort table --json --since D` failed its own check and printed "
        "no document: nothing held a null there, and a major would have changed every document"
    ),
}


def unaccepted(name: str, lines: list[str]) -> list[str]:
    """`lines` of `breaking_changes` for the schema `name`, less the ones in `ACCEPTED`."""
    return [line for line in lines if (name, line) not in ACCEPTED]


def breaking_changes(old: dict, new: dict) -> list[str]:
    """What the new schema takes away from the old one, one line each, empty when nothing."""
    before, after = _paths(old), _paths(new)
    found = [f"{path} is gone" for path in before if path not in after]
    found += [
        f"{path} was {before[path]} and is {after[path]}"
        for path in before
        if path in after
        and before[path] != after[path]
        and not path.endswith("?")
        and not _gained_members(before[path], after[path])
    ]
    found += [
        f"{path[:-1]} was always there and may now be missing"
        for path in before
        if path.endswith("?") and before[path] == "required" and after.get(path) == "optional"
    ]
    return found


def _gained_members(old: str, new: str) -> bool:
    """Whether both are `anyOf(...)` and the new one has every member of the old one."""
    if not (old.startswith("anyOf(") and new.startswith("anyOf(")):
        return False
    return set(old[6:-1].split(", ")) <= set(new[6:-1].split(", "))


def _paths(schema: dict) -> dict[str, str]:
    found: dict[str, str] = {}
    _walk(schema, schema.get("$defs", {}), "$", found, ())
    return found


def _walk(schema: dict, defs: dict, path: str, found: dict, seen: tuple) -> None:
    schema, seen = _resolve(schema, defs, seen)
    if schema is None:
        found[path] = "(recursive)"
        return
    found[path] = _describe(schema, defs)
    required = set(schema.get("required", []))
    for key, sub in schema.get("properties", {}).items():
        found[f"{path}.{key}?"] = "required" if key in required else "optional"
        _walk(sub, defs, f"{path}.{key}", found, seen)
    if isinstance(schema.get("items"), dict):
        _walk(schema["items"], defs, f"{path}[]", found, seen)
    if isinstance(schema.get("additionalProperties"), dict):
        _walk(schema["additionalProperties"], defs, f"{path}{{}}", found, seen)
    for member in schema.get("anyOf", []):
        _walk(
            member, defs, f"{path}|{_describe(_resolve(member, defs, seen)[0], defs)}", found, seen
        )


def _resolve(schema: dict, defs: dict, seen: tuple):
    """The schema a `$ref` points at, and the refs followed; None for one met twice (a cycle)."""
    while "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        if name in seen:
            return None, seen
        seen = (*seen, name)
        schema = defs[name]
    return schema, seen


def _describe(schema: dict | None, defs: dict) -> str:
    if schema is None:
        return "(recursive)"
    if "anyOf" in schema:
        members = sorted({_describe(_resolve(m, defs, ())[0], defs) for m in schema["anyOf"]})
        return "anyOf(" + ", ".join(members) + ")"
    kind = schema.get("type", "any")
    kind = "/".join(sorted(kind)) if isinstance(kind, list) else kind
    extra = f" const {schema['const']!r}" if "const" in schema else ""
    extra += f" enum {sorted(map(repr, schema['enum']))}" if "enum" in schema else ""
    return kind + extra
