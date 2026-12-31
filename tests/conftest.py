import os
from pathlib import Path

import pytest
from hypothesis import HealthCheck, settings
from reference.mpxj_cpm import JAR as MPXJ_CPM_JAR

from xerscope.sample import generate
from xerscope.store import SnapshotStore

# MPXJ's scheduler built from its pinned commit (tests/reference/mpxj_cpm.py), first on the
# classpath of whichever test starts the JVM.
# The jar of the pinned commit and no other: an older one may stay beside it.
if MPXJ_CPM_JAR.exists():
    os.environ.setdefault("XERSCOPE_MPXJ_CPM_JAR", str(MPXJ_CPM_JAR))


# AppTest returns when the script run ends: the app reads every file and computes the Overview
# scores in that run (loading.background_jobs). test_app_background.py lifts this for its own tests.
os.environ.setdefault("XERSCOPE_SYNC_LOAD", "1")


# A figure drawn without its "How to read" key raises (app/base/ui.py chart), so no test draws one by accident.
os.environ.setdefault("XERSCOPE_STRICT_READINGS", "1")


# The fuzz tests (tests/test_fuzz_parser.py, tests/test_fuzz_ask.py): 200 examples per property,
# 1000 with HYPOTHESIS_PROFILE=ci, which the `test` job of .github/workflows/tests.yml sets on every run.
_HEALTH = [HealthCheck.too_slow, HealthCheck.filter_too_much]
settings.register_profile("default", max_examples=200, deadline=None, suppress_health_check=_HEALTH)
settings.register_profile("ci", max_examples=1000, deadline=None, suppress_health_check=_HEALTH)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))


# What a test's expected values come from (marker declared in pyproject.toml; counted by
# scripts/oracle_report.py): P6's own output, MPXJ, the text of a standard, a calculation written
# in the test ("hand"), a property that holds on any input, two paths of xerscope or two forms of
# one input that must agree ("differential", no evidence for a value), or the frozen output of
# xerscope itself (golden file).
ORACLE_KINDS = ("p6", "mpxj", "standard", "hand", "property", "differential", "characterization")


def pytest_collection_modifyitems(config, items):
    """An ``oracle`` marker with a kind outside ORACLE_KINDS, or two kinds on one function (a module's
    kind is overridden by a function's), stops the run before any test."""
    bad = []
    for item in items:
        own_kinds = {mark.args for mark in item.own_markers if mark.name == "oracle"}
        if len(own_kinds) > 1:
            bad.append(f"{item.nodeid}: two kinds, {sorted(own_kinds)}")
        for mark in item.iter_markers("oracle"):
            if mark.args not in [(kind,) for kind in ORACLE_KINDS] or mark.kwargs:
                bad.append(f"{item.nodeid}: oracle{mark.args}")
    if bad:
        raise pytest.UsageError(f"oracle kind must be one of {ORACLE_KINDS}:\n" + "\n".join(bad))


@pytest.fixture(scope="session")
def sample_dir(tmp_path_factory):
    out = tmp_path_factory.mktemp("sample")
    generate(out, weeks=8)
    return out


@pytest.fixture(scope="session")
def store(sample_dir):
    return SnapshotStore.from_folder(sample_dir)


REFERENCE_HINT = "uv run python tests/reference/fetch.py"
P6_CORPUS_HINT = "uv run python tests/reference/fetch_p6_heldout.py"


def missing(what: str, hint: str) -> None:
    """Skip the test for want of ``what`` (reference, p6-corpus, mpxj, witness, root); fail instead when
    XERSCOPE_REQUIRE names it, so CI cannot pass by skipping its evidence."""
    msg = f"{what} missing: {hint}"
    if what in os.environ.get("XERSCOPE_REQUIRE", "").split(","):
        pytest.fail(msg, pytrace=False)
    pytest.skip(msg)


def mpxj_or_skip():
    """The MPXJ cross-check: jpype + mpxj installed, a Java runtime on PATH."""
    import importlib.util
    import shutil

    for mod in ("jpype", "mpxj"):
        if importlib.util.find_spec(mod) is None:
            missing("mpxj", f"{mod} not installed: uv sync --extra crosscheck")
    if shutil.which("java") is None:
        missing("mpxj", "no Java runtime on PATH")


@pytest.fixture
def require_reference():
    """Path of a pinned third-party XER, or a skip with the fetch instruction."""

    def get(name: str) -> Path:
        path = Path(__file__).parent / "reference" / "data" / name
        if not path.exists():
            missing("reference", REFERENCE_HINT)
        return path

    return get


def file_boxes(at):
    """The tick boxes of the folder's files in the Files… window (empty while it is closed)."""
    return [box for box in at.checkbox if box.key and box.key.startswith("read:")]


def file_name(box) -> str:
    """The file a tick box of the window stands for: its key is ``read:<folder>:<name>@<opening>``."""
    return box.key.rsplit(":", 1)[1].rsplit("@", 1)[0]


def baseline_upload(at):
    """The baseline upload of the window as opened now (its key carries the opening: ``bl_upload:file@n``)."""
    return next(box for box in at.get("file_uploader") if box.key.startswith("bl_upload"))


def files_upload(at):
    """The files upload of the window as opened now (its key carries the opening: ``files_upload:files@n``)."""
    return next(box for box in at.get("file_uploader") if box.key.startswith("files_upload"))


def open_files(at):
    """Press the sidebar's Files line: the Files window opens."""
    at.button(key="files_button").click()
    return at.run()


def open_baseline(at):
    """Press the sidebar's Baseline line: the Baseline window opens."""
    at.button(key="baseline_button").click()
    return at.run()


def widget_named(at, name):
    """The selector or tick box of the Baseline window for choice ``name`` (``bl_choice``, ``guid_link``…):
    its key carries the opening (``baseline:bl_choice@n``). None while the window does not show it."""
    wanted = f"baseline:{name.replace('bl_undecided:', 'undecided:')}"  # the choice of an undecided update
    found = [box for box in [*at.selectbox, *at.checkbox] if box.key and box.key.split("@")[0] == wanted]
    return found[0] if found else None


def folder_input(at):
    """The folder field of the Files window as opened now (its key carries the opening)."""
    return next(box for box in at.text_input if box.key.startswith("files_folder:"))


def files_done(at):
    """Press Done in the open window. Once a new series is read, the Baseline window opens by itself with
    nothing chosen and the pages wait: a baseline is chosen (``choose_a_baseline``), then Done."""
    if is_waiting_for_baseline(at):  # already open on the baseline, the series read in the background
        choose_a_baseline(at)
    at.button(key="files_done").click()
    at.run()
    if is_waiting_for_baseline(at):
        choose_a_baseline(at)
        at.button(key="files_done").click()
        at.run()
    return at


def choose_a_baseline(at):
    """Choose, in the Baseline window open on a series just read, the baseline the tests start from: each
    file's own when a file holds one, else the first update. A choice already made is left alone."""
    box = widget_named(at, "bl_choice")
    if box is None or box.value is not None:
        at.run()  # what was ticked in the window is taken into account, as a browser does at once
        return
    holds_one = any(update.file_baseline.usable for update in at.session_state["store"])
    in_each_file = next((option for option in box.options if option.startswith("Baseline in each file")), None)
    box.set_value(in_each_file if holds_one else at.session_state["store"].labels[0])
    at.run()


def is_waiting_for_baseline(at) -> bool:
    """A series is read and its baseline not yet set by Done on the window's Baseline section."""
    state = at.session_state
    return "baseline_set" in state and not state["baseline_set"] and state["store"] is not None


def read_folder(at, count=None):
    """Nothing is read until files are ticked: open the Files… window, tick every file of the
    folder (or the first ``count``) and press Done."""
    open_files(at)
    for box in file_boxes(at)[:count]:
        box.check()
    return files_done(at)


def files_line(at):
    """The sidebar's Files line: ``Files · <N> files · <K> projects``, or ``Files · none read``."""
    return at.button(key="files_button").label


def window(at):
    """The Files window: opened from the Files line if it is closed, reached by the link if the Baseline one is open."""
    state = at.session_state
    if "files_open" in state and state["files_open"] and state["window_section"] == "baseline":
        at.button(key="window_link").click()
        at.run()
    elif not ("files_open" in state and state["files_open"]):
        open_files(at)
    return at


def close_window(at):
    """Close the window without Done (what Esc or a click outside does: ``close_window``)."""
    at.session_state["files_open"] = False
    if "window_draft" in at.session_state:
        del at.session_state["window_draft"]
    return at.run()


def project_box(at, source):
    """The list of the projects of file ``source`` in the window (opened if closed); None when the
    file holds one project and has no list."""
    boxes = [box for box in window(at).selectbox if box.key and box.key.split("@")[0] == f"file_project:{source}"]
    return boxes[0] if boxes else None


def pick_project(at, source, proj_id):
    """Pick project ``proj_id`` for file ``source`` in the window, then press Done."""
    project_box(at, source).set_value(proj_id)
    at.run()
    return files_done(at)


def selection(at):
    """The window's Selection details table (file, project, picked by…); the window is closed after."""
    table = next(frame for frame in window(at).dataframe if "selected_by" in frame.value.columns).value
    close_window(at)
    return table


class BaselineBox:
    """A baseline selector of the window (``bl_choice``, ``ev_basis``, ``bl_fallback``), read and set
    as a user does: the window opened from the sidebar's Baseline line, the choice made on its draft,
    then Done. The window is opened again after Done, so the selectors can be read back; it stays open on
    its draft when the choice leaves Done waiting (a separate file not given yet)."""

    def __init__(self, at, key):
        self.at, self.key = at, key

    @property
    def element(self):
        if widget_named(self.at, self.key) is None:
            open_baseline(self.at)
        return widget_named(self.at, self.key)

    @property
    def value(self):
        return self.element.value

    @property
    def options(self):
        return self.element.options

    @property
    def label(self):
        return self.element.label

    def set_value(self, value):
        self.element.set_value(value)
        self.at.run()
        if self.at.button(key="files_done").disabled:
            waiting = {"Upload or pick the baseline file", "Pick the baseline file or another baseline"}
            assert waiting & {caption.value for caption in self.at.caption}
            return self
        self.at.button(key="files_done").click()
        self.at.run()
        self.at.button(key="baseline_button").click()
        self.at.run()
        return self

    select = set_value

    def run(self):
        return self.at.run()


def notices(area, *levels) -> list[str]:
    """Each message of ``area`` (``ui.notices``) in full: its sentence, then what its "Why" button says of it."""
    whys = [element.value for element in area.markdown]
    said = []
    for box in [box for level in levels or ("error", "warning", "info") for box in area.get(level)]:
        why = next((text.partition("  \n")[2] for text in whys if text.startswith(f"**{box.value}**")), "")
        said.append(f"{box.value} {why}".strip().replace("\\", ""))
    return said


def baseline_box(at, key="bl_choice"):
    return BaselineBox(at, key)
