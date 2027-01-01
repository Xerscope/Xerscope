"""Compare the code with the architecture declared in docs/architecture.toml: the declaration decides.

Declared: the layers and what each imports (read by tests/test_architecture.py), the pages and the commands,
the calculations each one names itself, the panels that pages share. What those calculations call in turn is
read in the code (``code_graph.py``), not declared.

    uv run python scripts/architecture.py    # one line per difference, and exit 1 if there is one
"""

import ast
import sys
import tomllib
from collections.abc import Iterable, Iterator

from code_graph import CodeGraph, Key, read_code
from codemap import ROOT, SRC

DECLARATION = ROOT / "docs" / "architecture.toml"
MENU = ("app.streamlit_app", "app.access.sign_in")  # the modules that write the entries of the menu
VIEWS = "app.views."
CHECKED_TABLES = ("pages", "commands", "panels")
TEXTS = ("title", "section", "help")
LISTS = ("panels", "uses")
SENTENCES = {"layers": "role", "pages": "question", "unattached": "why"}  # what only a person can write


def declared() -> dict:
    return tomllib.loads(DECLARATION.read_text(encoding="utf-8"))


# --- What the code does, in the shape of the declaration ---


def is_calculation(key: Key) -> bool:
    return key[0].split(".")[0] == "analysis" and key[1] != ""


def is_shared_panel(module: str) -> bool:
    return module.startswith("app.") and not module.startswith(VIEWS)


def dotted(keys: Iterable[Key]) -> list[str]:
    return sorted(f"{module}.{name}" for module, name in keys)


def named_by(graph: CodeGraph, starts: set[Key]) -> dict[str, list[str]]:
    """The panels and the calculations that ``starts`` name themselves."""
    named = {used for key in starts for used in graph.uses[key]} - starts
    return {
        "panels": sorted({module for module, _ in named if is_shared_panel(module)}),
        "uses": dotted(filter(is_calculation, named)),
    }


def menu_entries(tree: ast.Module) -> Iterator[tuple[str, ast.Call]]:
    """Each ``st.Page(...)`` of a menu ``{"section": [pages]}``, with its section."""
    menus = [node for node in ast.walk(tree) if isinstance(node, ast.Dict)]
    for section, entries in [row for menu in menus for row in zip(menu.keys, menu.values, strict=True)]:
        if isinstance(section, ast.Constant):  # not ``**another_menu``, read where it is written
            yield from ((section.value, call) for call in ast.walk(entries) if is_page(call))


def is_page(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and ast.unparse(node.func) == "st.Page"


def pages(graph: CodeGraph) -> dict[str, dict]:
    """The pages the menu opens, by the name of their file."""
    found = {}
    for module in MENU:
        for section, call in menu_entries(graph.trees[module]):
            file = next(node.value for node in ast.walk(call.args[0]) if isinstance(node, ast.Constant))
            title = next(keyword.value.value for keyword in call.keywords if keyword.arg == "title")
            name = file.removesuffix(".py")
            starts = graph.in_module(VIEWS + name)
            found[f"{name} (opened twice)" if name in found else name] = {
                "title": title,
                "section": section,
                **named_by(graph, starts),
            }
    return found


def commands(graph: CodeGraph) -> dict[str, dict]:
    """The commands of the ``COMMANDS`` table of cli/: its help, and what its functions of cli/ name."""
    table = next(
        node.value
        for node in graph.trees["cli"].body
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "COMMANDS"
    )
    found = {}
    for name, row in zip(table.keys, table.values, strict=True):
        help_text, _, run = row.elts
        starts = {key for key in graph.reached({graph.meanings["cli"][run.id]}) if key[0].split(".")[0] == "cli"}
        found[name.value] = {"help": ast.literal_eval(help_text), **named_by(graph, starts)}
    return found


def panels(graph: CodeGraph) -> dict[str, dict]:
    """The modules pages share that name a calculation, and which."""
    uses = {
        module: named_by(graph, graph.in_module(module))["uses"] for module in graph.trees if is_shared_panel(module)
    }
    return {module: {"uses": named} for module, named in uses.items() if named}


def observed(graph: CodeGraph) -> dict:
    return {"pages": pages(graph), "commands": commands(graph), "panels": panels(graph)}


def unreached_calculations(graph: CodeGraph) -> list[str]:
    """The public functions and classes of the calculation that nothing leads to.

    What leads somewhere: the body of a module, which runs when it is imported, and a rule, which a standard
    calls by name.
    """
    reached = graph.reached({key for key in graph.uses if key[1] == ""} | graph.rules)
    return dotted(key for key in graph.uses.keys() - reached if is_calculation(key) and not key[1].startswith("_"))


# --- The differences ---


def differences(declaration: dict, graph: CodeGraph) -> list[str]:
    """One line per place where the code does not do what is declared, or where the declaration is not complete."""
    code = observed(graph)
    found = []
    for table in CHECKED_TABLES:
        found += table_differences(table, declaration.get(table, {}), code[table])
    found += files_not_opened(graph, code["pages"])
    found += unattached_differences(declaration.get("unattached", {}), unreached_calculations(graph))
    found += sentences_to_write(declaration)
    return found


def table_differences(table: str, declaration: dict, code: dict) -> Iterator[str]:
    for name in sorted(declaration.keys() | code.keys()):
        if name not in declaration:
            yield f"{table}.{name}: in the code, not declared"
        elif name not in code:
            yield f"{table}.{name}: declared, gone from the code"
        else:
            yield from entry_differences(f"{table}.{name}", declaration[name], code[name])


def entry_differences(entry: str, declaration: dict, code: dict) -> Iterator[str]:
    """The differences of one page, command or panel."""
    for field in TEXTS:
        if declaration.get(field) != code.get(field):
            yield f"{entry} {field}: {code.get(field)!r} in the code, {declaration.get(field)!r} declared"
    for field in LISTS:
        named, listed = set(code.get(field, [])), set(declaration.get(field, []))
        yield from (f"{entry} {field} {name}: in the code, not declared" for name in sorted(named - listed))
        yield from (f"{entry} {field} {name}: declared, not in the code" for name in sorted(listed - named))


def files_not_opened(graph: CodeGraph, opened: dict) -> Iterator[str]:
    for module in sorted(graph.trees):
        if module.startswith(VIEWS) and module.removeprefix(VIEWS) not in opened:
            yield f"{module}: the file of a page, and the menu does not open it"


def unattached_differences(declaration: dict, unreached: list[str]) -> Iterator[str]:
    for name in unreached:
        if name not in declaration:
            yield f"{name}: public, and no page, command or rule reaches it"
    for name in declaration:
        if name not in unreached:
            yield f"unattached.{name}: declared, and it is used or gone"


def sentences_to_write(declaration: dict) -> Iterator[str]:
    for table, field in SENTENCES.items():
        for name, entry in declaration.get(table, {}).items():
            if not entry.get(field):
                yield f"{table}.{name} {field}: to write"


def report(found: list[str]) -> str:
    if not found:
        return "the code is as docs/architecture.toml declares it"
    return "\n".join([*found, "docs/architecture.toml decides: change the code, or declare the change there."])


def main() -> int:
    found = differences(declared(), read_code(SRC))
    print(report(found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
