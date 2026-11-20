"""Finds, in the source, the functions that read what somebody else wrote.

`docs/robustness.md` has a row for each of them, and `test_table.py` fails for one that has none.
A function counts when its own body calls something that reads a file or parses text from one:
`open` in a mode that reads, `read_text`, `read_bytes`, `open_dump`, `json.load(s)`,
`tomllib.load(s)`, `ijson.items` or `ijson.parse`, `zipfile.ZipFile`, `gzip.GzipFile`,
`os.scandir`, or a SQL text that names `read_parquet` or `read_json_auto`. The package's own
resources (`files("heartline...")`) and anything that opens a file to write it are not that.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

SOURCE = Path(__file__).parents[2] / "src" / "heartline"

JSON_LIKE = {"json", "tomllib"}
STREAMING = {"items", "parse", "basic_parse"}
ARCHIVES = {"ZipFile", "GzipFile"}
FILE_READS = {"read_text", "read_bytes", "scandir"}
SQL_READERS = ("read_parquet", "read_json_auto")


def module_name(path: Path) -> str:
    parts = path.relative_to(SOURCE.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def is_writing_mode(call: ast.Call) -> bool:
    """`open(path, "w")` and `path.open("wb")`: the mode, the second argument of the builtin and the
    first of the method, names writing."""
    modes = [
        a.value for a in call.args[:2] if isinstance(a, ast.Constant) and isinstance(a.value, str)
    ]
    modes += [
        k.value.value
        for k in call.keywords
        if k.arg == "mode" and isinstance(k.value, ast.Constant)
    ]
    return any(set("wxa+") & set(mode) for mode in modes if len(mode) <= 3)


def roots_at_files(node: ast.AST) -> bool:
    """Whether an attribute chain starts at a call of `files(...)`, a resource of the package."""
    while isinstance(node, ast.Attribute | ast.Call):
        node = node.func if isinstance(node, ast.Call) else node.value
    return isinstance(node, ast.Name) and node.id == "files"


def reads(call: ast.Call) -> bool:
    func = call.func
    if isinstance(func, ast.Name):
        if func.id == "open":
            return not is_writing_mode(call)
        return func.id in {"open_dump", *ARCHIVES}
    if not isinstance(func, ast.Attribute):
        return False
    owner = func.value.id if isinstance(func.value, ast.Name) else None
    if func.attr == "open":
        return owner != "os" and not is_writing_mode(call)
    if func.attr in FILE_READS:
        return not roots_at_files(func)
    if func.attr in {"load", "loads"}:
        return owner in JSON_LIKE
    if func.attr in STREAMING:
        return owner == "ijson"
    return func.attr in ARCHIVES


def reads_in_sql(node: ast.Constant) -> bool:
    return isinstance(node.value, str) and any(name in node.value for name in SQL_READERS)


def own_nodes(function: ast.AST) -> Iterator[ast.AST]:
    """The nodes of a function's body, not those of a function defined inside it."""
    stack = list(ast.iter_child_nodes(function))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            stack.extend(ast.iter_child_nodes(node))


def functions(tree: ast.Module) -> Iterator[ast.FunctionDef]:
    """Every function and method, nested ones too."""
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield node


def readers() -> dict[str, list[str]]:
    """Module name to the names of its functions that read, public and private alike."""
    found: dict[str, list[str]] = {}
    for path in sorted(SOURCE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = [
            function.name
            for function in functions(tree)
            if any(
                (isinstance(n, ast.Call) and reads(n))
                or (isinstance(n, ast.Constant) and reads_in_sql(n))
                for n in own_nodes(function)
            )
        ]
        if names:
            found[module_name(path)] = names
    return found
