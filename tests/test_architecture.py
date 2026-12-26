"""The layer rules of docs/architecture.md (Layer rules), checked against every import of src/xerscope."""

import ast
import re
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src" / "xerscope"

LAYERS = {  # layer -> exactly what it imports from the other layers
    "__init__": set(),
    "config": set(),  # tunable defaults: imports nothing of xerscope
    "csv_safe": set(),  # docs/architecture.md: "csv_safe.py imports nothing of xerscope"
    "xer": {"config"},
    "dalux": set(),  # reads its own file format: imports nothing of xerscope
    "store": {"xer", "config"},
    "export": {"store", "config", "csv_safe"},
    "own_words": {"xer"},
    "anonymize": {"xer", "export", "own_words"},
    "analysis": {"xer", "store", "dalux.P6Names", "dalux.matching_text"},
    "viz": {"config", "analysis.wbs.ROOT"},
    "report": {"store", "xer", "analysis", "viz"},
    "verify": {"xer", "analysis.cpm", "config"},
    "crosscheck": {"verify"},
    "sample": {"xer", "analysis.cpm", "config", "sample_units"},
    "sample_units": set(),
    "app": {"xer", "store", "analysis", "viz", "export", "anonymize", "report", "dalux", "config"},
    "cli": {
        "xer",
        "store",
        "analysis",
        "export",
        "report",
        "sample",
        "verify",
        "crosscheck",
        "dalux",
        "app.diagnostic",
        "config",
    },
}


def imports(path):  # every name the file imports, absolute: 'xerscope.layer.module.name'
    package = ["xerscope", *path.relative_to(SRC).parts[:-1]]
    yield from imported_names(path.read_text(encoding="utf-8"), package)


def imported_names(text, package):  # every name the source imports, absolute, ``package`` the source's own
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):  # relative: drop node.level - 1 trailing packages
            base = ".".join(filter(None, [*package[: len(package) - node.level + 1 if node.level else 0], node.module]))
            yield from (f"{base}.{a.name}" for a in node.names)


def rule_for(name, allowed):
    """The rule of LAYERS that admits an imported name, else the name itself (so it shows in the diff)."""
    return next((rule for rule in allowed if f"{name}.".startswith(f"{rule}.")), name)


def test_layer_imports_match_the_architecture_doc():
    layer = {p: p.relative_to(SRC).parts[0].removesuffix(".py") for p in SRC.rglob("*.py")}
    cross = set()  # (layer, imported name) for every import that leaves its layer
    for path, source in layer.items():
        for name in imports(path):
            if name.startswith("xerscope."):
                target = name.removeprefix("xerscope.")
                if target.split(".")[0] != source:
                    cross.add((source, target))
    assert set(layer.values()) <= set(LAYERS)  # a layer missing from LAYERS would escape the comparison below
    for source, allowed in LAYERS.items():
        used = {rule_for(target, allowed) for s, target in cross if s == source}
        assert used == allowed, source
    assert {source for source, target in cross if target.split(".")[0] == "app"} == {"cli"}


# The folders of analysis/ (ADR-0049), named after what a calculation compares. Each imports only the ones before it.
ANALYSIS_FOLDERS = ["schedule", "updates", "quality", "against_baseline", "site", "ask"]
STILL_FLAT = {  # module not moved yet -> the folder that waits for it; an entry leaves with its module, none is added
    "schedule": "baseline baseline_resolution cpm populations resource_placement task_filters wbs",
    "updates": "activity_trail changelog forensics logic_graph logic_history longest_path progress "
    "relationship_changes",
    "quality": "audit checks dcma decm explain integrity p6 rules standards task_selection",
    "against_baseline": "baseline_lookahead confidence delay_by_code earned_schedule_min_max ev_anomalies "
    "ev_since_baseline evm variance_by_group week_by_week",
}
FOLDER_OF = {module: folder for folder, modules in STILL_FLAT.items() for module in modules.split()}
AT_THE_ROOT = {"readings"}  # stays beside the facade: the texts of the pages (ADR-0043), which read no folder
ENTRY_POINTS = {"query": "ask"}  # stays there too: what the rest of xerscope imports of its folder; it defines nothing
FOLDER_LIMIT = 10  # modules in one folder
CROWDED = {
    "analysis": 33,
    "analysis/ask": 13,
    "app": 36,
    "app/views": 16,
}  # folder over the limit -> its modules today: it only shrinks


def analysis_folder(parts):
    """The folder of a module of analysis/ from its path below it: where it is, where it is to go, or the one it is
    the entry point of."""
    if parts[0] in ANALYSIS_FOLDERS:
        return parts[0]
    return FOLDER_OF.get(parts[0]) or ENTRY_POINTS.get(parts[0])


def is_of_an_entry_point(statement):
    """True for what an entry point may hold: its docstring, an import, the list ``__all__``."""
    if isinstance(statement, (ast.Import, ast.ImportFrom)):
        return True
    if isinstance(statement, ast.Expr):
        return isinstance(statement.value, ast.Constant)
    return isinstance(statement, ast.Assign) and ast.unparse(statement.targets[0]) == "__all__"


def folder_rank(parts):
    """The place of a module of analysis/ in the order of imports: its folder's, and -1 at the root (AT_THE_ROOT)."""
    if parts[0] in AT_THE_ROOT:
        return -1
    folder = analysis_folder(parts)
    assert folder, f"{'.'.join(parts)} is in no folder"
    return ANALYSIS_FOLDERS.index(folder)


def analysis_imports_back():
    """(module, folder) for each import of analysis/ that reads a folder placed after the module's own."""
    root = SRC / "analysis"
    found = set()
    for path in root.rglob("*.py"):
        parts = path.relative_to(root).with_suffix("").parts
        if parts == ("__init__",):  # the facade reads every folder
            continue
        own = folder_rank(parts)
        for name in imports(path):
            if name.startswith("xerscope.analysis."):
                read = name.split(".")[2:]
                if folder_rank(read) > own:
                    found.add((parts[-1], analysis_folder(read)))
    return found


@pytest.mark.oracle("property")
def test_a_module_of_analysis_goes_in_a_folder():
    root = SRC / "analysis"
    flat = {path.stem for path in root.iterdir() if path.suffix == ".py" or (path / "__init__.py").exists()}
    assert flat - {"__init__", *ANALYSIS_FOLDERS} == set(FOLDER_OF) | AT_THE_ROOT | set(ENTRY_POINTS)


@pytest.mark.oracle("property")
def test_an_entry_point_of_a_folder_defines_nothing():
    for module, folder in ENTRY_POINTS.items():
        tree = ast.parse((SRC / "analysis" / f"{module}.py").read_text(encoding="utf-8"))
        own = [ast.unparse(statement)[:60] for statement in tree.body if not is_of_an_entry_point(statement)]
        assert own == [], f"analysis/{module}.py holds code of its own, which goes in {folder}/: {own}"


@pytest.mark.oracle("property")
def test_the_folders_of_analysis_import_one_way():
    assert analysis_imports_back() == set()


@pytest.mark.oracle("property")
def test_a_folder_holds_at_most_ten_modules():
    folders = {path.parent for path in SRC.rglob("*.py")}
    counts = {
        folder.relative_to(SRC).as_posix(): len([path for path in folder.glob("*.py") if path.stem != "__init__"])
        for folder in folders
    }
    assert {folder: count for folder, count in counts.items() if count > FOLDER_LIMIT} == CROWDED


def is_private(name):  # one leading underscore; a dunder name is Python's own
    return name.startswith("_") and not name.startswith("__")


def private_names_of_others(path, modules):
    """(line, name) for each private name ``path`` takes from another module of xerscope: imported, or
    read as ``module._name``; ``modules`` are the dotted names of every module of xerscope."""
    package = ["xerscope", *path.relative_to(SRC).parts[:-1]]
    tree = ast.parse(path.read_text(encoding="utf-8"))
    bound, found = {}, set()  # local name -> the dotted name an import binds it to
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        for alias, name in zip(node.names, imported_names(ast.unparse(node), package), strict=True):
            if isinstance(node, ast.Import):  # ``import a.b`` binds a, ``import a.b as c`` binds c to a.b
                bound[alias.asname or name.split(".")[0]] = name if alias.asname else name.split(".")[0]
                continue
            bound[alias.asname or alias.name] = name
            if name.startswith("xerscope.") and is_private(alias.name):
                found.add((node.lineno, name))
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and is_private(node.attr):
            head, dot, rest = ast.unparse(node.value).partition(".")
            module = bound.get(head, "") + dot + rest
            if module in modules:
                found.add((node.lineno, f"{module}.{node.attr}"))
    return sorted(found)


@pytest.mark.oracle("property")
def test_no_module_takes_a_private_name_of_another():
    """A name starting with "_" is read by its own module only: one that another module needs is public,
    or lives in the module that needs it. Imports (relative and function-level too) and ``module._name``."""
    paths = sorted(SRC.rglob("*.py"))
    modules = {
        ".".join(["xerscope", *path.relative_to(SRC).with_suffix("").parts]).removesuffix(".__init__") for path in paths
    }
    found = [
        f"{path.relative_to(SRC).as_posix()}:{line}: {name}"
        for path in paths
        for line, name in private_names_of_others(path, modules)
    ]
    assert not found, "private names of another module:\n" + "\n".join(found)


# The app's own modules, as docs/architecture.md §7 lays them out (Import edges). Every module of app/
# has an entry and its edges are compared exactly: a new module, a new edge or an edge no longer used
# fails here, and is written in the doc in the same change.
APP = Path(__file__).resolve().parents[1] / "src" / "xerscope" / "app"
APP_EDGES = {  # module -> exactly the app modules it imports
    "__init__": set(),
    "base.__init__": set(),
    "base.columns": set(),
    "code_picker": set(),
    "expected_finish_forms": set(),
    "gantt_drawing": set(),
    "glossary": set(),
    "page.__init__": set(),
    "reading": set(),
    "recalculation_departures": set(),
    "table_filters": set(),
    "theme": set(),
    "ui": {"base.columns", "glossary", "table_filters", "theme"},
    "explanation_panel": {"ui"},
    "task_panel": {"ui"},
    "activity_details": {"ui"},
    "xml_baselines": {"ui"},
    "session": {"ui"},
    "file_headers": {"ui"},
    "kept_baselines": {"session"},
    "baseline_file": {"file_headers", "kept_baselines", "session"},
    "baseline_export": {"baseline_file", "session", "xml_baselines"},
    "baselines": {"baseline_export", "baseline_file", "kept_baselines", "session", "ui"},
    "cache": {"baselines"},
    "ask_field": {"cache", "loading", "ui"},
    "window_draft": {"baseline_file", "kept_baselines", "session", "ui"},
    "baseline_comparison": {"baseline_file", "baselines", "kept_baselines", "session", "ui", "window_draft"},
    "baseline_window": {
        "baseline_comparison",
        "baseline_export",
        "baseline_file",
        "baselines",
        "session",
        "sign_in",
        "ui",
        "window_draft",
        "xml_baselines",
    },
    "baseline_warnings": {
        "baseline_export",
        "baseline_file",
        "baseline_window",
        "baselines",
        "kept_baselines",
        "session",
        "ui",
        "window_draft",
    },
    "files_window": {"baseline_window", "file_headers", "session", "sign_in", "ui", "window_draft"},
    "loading": {
        "baseline_warnings",
        "files_window",
        "kept_baselines",
        "reading",
        "session",
        "sign_in",
        "ui",
        "window_draft",
    },
    "downloads": {"baseline_file", "session"},
    "sets": {"downloads", "session", "ui"},
    "xer_columns": {"table_filters"},
    "diagnostic": {"expected_finish_forms", "recalculation_departures", "table_filters", "xer_columns"},
    "state": {
        "baseline_export",
        "baseline_warnings",
        "baseline_window",
        "baselines",
        "downloads",
        "loading",
        "session",
        "ui",
        "window_draft",
    },
    "id_token": set(),  # the ID token of the remote stack verified (ADR-0031)
    "remote_server": {"sign_in"},  # the server of the remote stack (ADR-0031): each HTTP request checked
    "sign_in": {"id_token"},  # the reader of the remote stack (ADR-0031): readers file, limits
    "streamlit_app": {"loading", "session", "sign_in", "theme", "ui"},
}
BASELINE_DOMAIN = {
    "kept_baselines",
    "baseline_file",
    "baseline_export",
    "baselines",
    "baseline_comparison",
    "baseline_window",
    "baseline_warnings",
}


# The folders of app/ (ADR-0049). Each imports only the ones before it; the pages and the scripts read them all.
APP_FOLDERS = ["access", "base", "baseline", "files", "page", "debug"]
APP_STILL_FLAT = {  # module not moved yet -> the folder that waits for it; an entry leaves with its module
    "access": "id_token sign_in",
    "base": "code_picker file_headers glossary reading session table_filters theme ui xer_columns",
    "baseline": "baseline_comparison baseline_export baseline_file baseline_warnings baseline_window baselines "
    "kept_baselines window_draft xml_baselines",
    "files": "files_window loading",
    "page": "activity_details ask_field cache downloads explanation_panel gantt_drawing sets state task_panel",
    "debug": "diagnostic expected_finish_forms recalculation_departures",
}
APP_FOLDER_OF = {module: folder for folder, modules in APP_STILL_FLAT.items() for module in modules.split()}
APP_SCRIPTS = {"streamlit_app", "remote_server"}  # what Streamlit runs: they stay at the root


def subpackages():
    """The sub-packages of app/: its folders that hold an ``__init__.py`` (``views`` holds none)."""
    return {path.parent.name for path in APP.glob("*/__init__.py")}


def app_rank(module):
    """The place of a module of app/, named as in APP_EDGES, in the order of imports: its folder's (where it is,
    else where it is to go), and after them all for a script."""
    if module in APP_SCRIPTS:
        return len(APP_FOLDERS)
    folder = module.split(".")[0] if "." in module else APP_FOLDER_OF[module]
    return APP_FOLDERS.index(folder)


@pytest.mark.oracle("property")
def test_a_module_of_app_goes_in_a_folder():
    flat = {path.stem for path in APP.glob("*.py")} - {"__init__"}
    assert flat == set(APP_FOLDER_OF) | APP_SCRIPTS
    assert len(APP_FOLDER_OF) == sum(len(modules.split()) for modules in APP_STILL_FLAT.values())  # one folder each
    assert subpackages() <= set(APP_FOLDERS)


@pytest.mark.oracle("property")
def test_a_folder_of_app_holds_no_code_of_its_own():
    """Its ``__init__`` is its docstring alone: the graph of imports below leaves it out."""
    for folder in subpackages():
        body = ast.parse((APP / folder / "__init__.py").read_text(encoding="utf-8")).body
        assert [type(statement) for statement in body] == [ast.Expr], f"app/{folder}/__init__.py"


@pytest.mark.oracle("property")
def test_the_folders_of_app_import_one_way():
    """On the imports written in APP_EDGES, which the test below holds equal to the code's."""
    back = {
        (module, read) for module, reads in APP_EDGES.items() for read in reads if app_rank(read) > app_rank(module)
    }
    assert back == set()


def app_module(name, packages):
    """The app module an absolute imported name lies in, dotted below app/: ``xerscope.app.ui.table``
    gives ``ui``; ``xerscope.app.baseline.baselines.kind_of`` gives ``baseline.baselines`` when
    ``baseline`` is one of ``packages``."""
    parts = name.split(".")[2:]
    if parts[0] in packages and len(parts) > 1:
        return ".".join(parts[:2])
    return parts[0]


def app_modules(names, packages=frozenset()):
    """The app modules the absolute imported names lie in (``app_module``)."""
    return {app_module(name, packages) for name in names if name.startswith("xerscope.app.")}


def module_key(path):
    """A module of app/ as APP_EDGES names it: ``ui``, or ``baseline.baselines`` in a sub-package."""
    return ".".join(path.relative_to(APP).with_suffix("").parts)


def app_imports(path, packages=frozenset()):
    """The app modules ``path`` imports, in every form (``from xerscope.app import ui``,
    ``from xerscope.app.ui import table``, ``import xerscope.app.ui``, relative), itself left out."""
    return app_modules(imports(path), packages) - {module_key(path)}


def test_every_form_of_an_import_of_an_app_module_is_read():
    """The reader behind the graph below, one line per form Python allows. The first form is the one
    the reader missed until 2026-11-22: 22 imports of ``ui`` were invisible to the graph. The names are
    invented: a module that moves leaves them alone."""
    source = "\n".join(
        [
            "from xerscope.app import dial, gauge",
            "from xerscope.app.lamp import lit",
            "import xerscope.app.meter",
            "from .needle import turned",
            "from xerscope.analysis import cpm",
        ]
    )
    names = imported_names(source, ["xerscope", "app"])
    assert app_modules(names) == {"dial", "gauge", "lamp", "meter", "needle"}


def test_an_import_from_an_app_sub_package_reads_as_its_dotted_module():
    """A module in a sub-package of app/ is named with its package, in every form, relative included."""
    source = "\n".join(
        [
            "from xerscope.app.baseline import baselines",
            "from xerscope.app.baseline.baseline_file import read",
            "from .baseline_export import resolutions",
            "from xerscope.app import ui",
        ]
    )
    names = imported_names(source, ["xerscope", "app", "baseline"])
    assert app_modules(names, {"baseline"}) == {
        "baseline.baselines",
        "baseline.baseline_file",
        "baseline.baseline_export",
        "ui",
    }
    assert module_key(APP / "baseline" / "baselines.py") == "baseline.baselines"
    assert module_key(APP / "ui.py") == "ui"


def test_the_app_modules_import_one_way_and_the_pages_read_each_name_from_its_module():
    """The import graph of app/*.py: the edges written above, exactly, for every module; the baseline
    domain reading none of the pages' machinery (state, loading, downloads, cache); state.py imported by
    the pages only; no module importing a page and no page importing another; no cycle."""
    packages = subpackages()
    in_folders = [path for package in packages for path in (APP / package).glob("*.py") if path.stem != "__init__"]
    modules = [*APP.glob("*.py"), *in_folders]
    graph = {module_key(path): app_imports(path, packages) for path in modules}
    assert set(graph) == set(APP_EDGES), sorted(set(graph) ^ set(APP_EDGES))
    for module, allowed in APP_EDGES.items():
        edges = {target for target in graph[module] if target in graph}
        assert edges == allowed, (module, "not written:", sorted(edges - allowed), "unused:", sorted(allowed - edges))
    pages = {path.stem: app_imports(path) for path in (APP / "views").rglob("*.py")}
    assert not {module for module, targets in graph.items() if "views" in targets}
    assert not {page for page, targets in pages.items() if "views" in targets}
    machinery = {"state", "loading", "downloads", "cache"}
    assert machinery <= set(graph)  # a name a move left behind would empty the two rules below
    for module in BASELINE_DOMAIN:
        assert not graph[module] & machinery, module
    importers_of_state = {module for module, targets in graph.items() if "state" in targets}
    assert importers_of_state <= {"streamlit_app"}, sorted(
        importers_of_state
    )  # the pages read state.py, nothing else does

    def reaches(start, seen):
        for target in graph.get(start, ()):
            if target in seen:
                return seen + [target]
            found = reaches(target, seen + [target])
            if found:
                return found
        return []

    cycles = [reaches(module, [module]) for module in graph]
    assert not any(cycles), [cycle for cycle in cycles if cycle]


DOC = Path(__file__).resolve().parents[1] / "docs" / "architecture.md"
EDGES_SENTENCE = re.compile(r"Each module reads exactly these modules of `app/`:(.*?)\.\s", re.DOTALL)
MODULE_NAME = re.compile(r"`([\w.]+)`")  # a module as the doc writes it: `ui`, `baseline.baselines`


def edge_clauses(text):
    """The clauses of the doc's sentence of import edges (Import edges, §7), separated by ``;``:
    ``"`a` and `b` read `ui`"``, ``"`ui` reads `glossary`, `table_filters` and `theme`"``."""
    sentences = EDGES_SENTENCE.findall(text)
    assert len(sentences) == 1, "docs/architecture.md holds one sentence of import edges"
    return [" ".join(clause.split()) for clause in sentences[0].split(";")]


def edges_of_clause(clause):
    """The modules a clause is about and the modules it says they read (none for "no app module")."""
    parts = re.split(r" reads? ", clause)
    assert len(parts) == 2, f"not '<modules> read(s) <modules>': {clause}"
    subjects, targets = (MODULE_NAME.findall(part) for part in parts)
    assert subjects and (targets or parts[1] == "no app module"), clause
    return subjects, set(targets)


@pytest.mark.oracle("property")
def test_the_import_edges_written_in_the_doc_are_those_of_app_edges():
    """docs/architecture.md §7 (Import edges) names every module of APP_EDGES once, with exactly its
    edges, and no other module: the prose cannot drift from the graph the test above compares."""
    written = {}
    for clause in edge_clauses(DOC.read_text(encoding="utf-8")):
        subjects, targets = edges_of_clause(clause)
        for module in subjects:
            assert module not in written, f"{module} is written twice"
            written[module] = targets
    assert set(written) == set(APP_EDGES), sorted(set(written) ^ set(APP_EDGES))
    for module, edges in APP_EDGES.items():
        assert written[module] == edges, (
            module,
            "doc only:",
            sorted(written[module] - edges),
            "missing:",
            sorted(edges - written[module]),
        )
