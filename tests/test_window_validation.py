"""The windows refuse what Done could not read, before Done: truncated, unreadable and doubled files, a bad baseline.

A file cut short (no %E line), one that cannot be read and one sharing its status date with an earlier file
have their box disabled, in the folder and among the uploads alike, described by the one function; if one is
ticked anyway (a draft carried over, a click the browser sent) the foot says why and Done is disabled, so it
never reads nothing and unloads the series. A separate baseline file is described and checked in the Baseline
window; the empty page shows the read errors the sidebar shows.
"""

import hashlib
from pathlib import Path

import pytest
from conftest import (
    baseline_upload,
    file_boxes,
    file_name,
    files_upload,
    open_baseline,
    open_files,
    read_folder,
    widget_named,
)
from streamlit.testing.v1 import AppTest

import xerscope
from xerscope.app import baseline_window, ui
from xerscope.app.session import BL_EACH, BL_FILE, BL_PLANNED
from xerscope.app.window_draft import WindowDraft, problems

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
GARBAGE = b"not an xer at all\n"
DIGEST_OF_1 = hashlib.sha256(b"1").hexdigest()


@pytest.fixture
def folder(sample_dir, tmp_path, monkeypatch):
    """Three updates, a copy of the first (same status date), one cut short (no %E line), one unreadable."""
    files = sorted(sample_dir.glob("*.xer"))[:3]
    for path in files:
        (tmp_path / path.name).write_bytes(path.read_bytes())
    (tmp_path / "copy.xer").write_bytes(files[0].read_bytes())
    cut = files[2].read_bytes().rsplit(b"%E", 1)[0]
    (tmp_path / "cut.xer").write_bytes(cut + b"%T\tTAS")
    (tmp_path / "garbage.xer").write_bytes(GARBAGE)
    for name in ("XERSCOPE_BASELINE", "XERSCOPE_DATA_LOCKED"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    return tmp_path


def _shown(text: str) -> str:
    return text.replace("\\", "")


def _said(at, text: str) -> bool:
    """Whether a caption of the page, the window's foot included, says ``text``."""
    return any(text in _shown(caption.value) for caption in at.caption)


def _done_is_blocked(at) -> bool:
    return at.button(key="files_done").disabled


@pytest.mark.oracle("property")
def test_a_file_that_cannot_be_ticked_has_its_box_disabled_and_says_why(folder):
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    boxes = {file_name(box): box for box in file_boxes(at)}
    assert [name for name, box in boxes.items() if box.disabled] == ["copy.xer", "cut.xer", "garbage.xer"]
    assert _shown(boxes["cut.xer"].label) == "cut.xer — truncated (no %E end line)"
    assert _shown(boxes["garbage.xer"].label) == "garbage.xer — unreadable"
    assert _shown(boxes["copy.xer"].label).endswith(f" — same date as {sorted(boxes)[0]}")
    assert not boxes[sorted(boxes)[0]].disabled  # the first of two files of one date stays tickable


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("name", "reason"),
    [("copy.xer", "same date as "), ("cut.xer", "truncated"), ("garbage.xer", "unreadable")],
)
def test_ticked_anyway_it_blocks_done_and_the_foot_names_it(folder, name, reason):
    """Done would read nothing and unload the series: it is blocked, with the file and the reason."""
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run(), 2)
    assert at.session_state["store"] is not None
    open_files(at)
    at.session_state[next(box.key for box in file_boxes(at) if file_name(box) == name)] = True  # a disabled box
    at.run()  # cannot be clicked: the tick comes from a draft carried over, or a browser out of step
    assert _done_is_blocked(at)
    assert _said(at, f"{name}: {reason}")


@pytest.mark.oracle("property")
def test_select_all_ticks_none_of_them(folder):
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    next(button for button in at.button if button.label == "Select all").click()
    at.run()
    assert {file_name(box) for box in file_boxes(at) if box.value} == set(
        sorted(p.name for p in folder.glob("PRJ*"))[:3]
    )


@pytest.mark.oracle("property")
def test_uploads_are_described_like_the_files_of_a_folder(folder):
    """One description for both: project, status date, tasks; ticked by default unless refused."""
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    good = sorted(path.name for path in folder.glob("PRJ*"))[0]
    names = [good, "copy.xer", "cut.xer", "garbage.xer"]
    files_upload(at).set_value([(name, (folder / name).read_bytes(), "text/plain") for name in names]).run()
    boxes = {_shown(box.label).split(" — ")[0]: box for box in at.checkbox if box.key.startswith("keep:")}
    assert {name: (box.value, box.disabled) for name, box in boxes.items()} == {
        good: (True, False),
        "copy.xer": (False, True),
        "cut.xer": (False, True),
        "garbage.xer": (False, True),
    }
    label = _shown(boxes[good].label)
    assert label.startswith(f"{good} — PRJ-ALPHA · 31 Aug 2026 · 29") and label.endswith(" tasks")
    assert "Status date: 31 Aug 2026" in boxes[good].help and "MB" in boxes[good].help
    assert _shown(boxes["copy.xer"].label).endswith(f" — same date as {good}")
    assert _shown(boxes["cut.xer"].label) == "cut.xer — truncated (no %E end line)"
    assert _shown(boxes["garbage.xer"].label) == "garbage.xer — unreadable"


@pytest.mark.oracle("property")
def test_a_double_among_the_uploads_is_the_later_one(folder):
    first = sorted(folder.glob("PRJ*"))[0]
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    files_upload(at).set_value(
        [(first.name, first.read_bytes(), "text/plain"), ("zz.xer", first.read_bytes(), "")]
    ).run()
    boxes = [box for box in at.checkbox if box.key.startswith("keep:")]
    assert [(box.value, box.disabled) for box in boxes] == [(True, False), (False, True)]
    assert _shown(boxes[1].label).endswith(f" — same date as {first.name}")
    assert not _done_is_blocked(at)


@pytest.mark.oracle("property")
def test_a_garbage_baseline_file_is_described_and_blocks_done(folder):
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run(), 2)
    open_baseline(at)
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    baseline_upload(at).set_value([("garbage.xer", GARBAGE, "text/plain")]).run()
    assert _done_is_blocked(at)
    assert _said(at, "Baseline file garbage.xer cannot be read")
    assert at.error, "the reason it cannot be read is shown"
    baseline_upload(at).set_value(
        [(sorted(folder.glob("PRJ*"))[0].name, sorted(folder.glob("PRJ*"))[0].read_bytes(), "")]
    ).run()
    assert not _done_is_blocked(at)
    assert any(
        "readable · PRJ-ALPHA" in _shown(caption.value) and "29 tasks" in _shown(caption.value)
        for caption in at.caption
    )


@pytest.mark.oracle("property")
def test_a_garbage_baseline_does_not_block_done_once_another_choice_is_made(folder):
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run(), 2)
    open_baseline(at)
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    baseline_upload(at).set_value([("garbage.xer", GARBAGE, "text/plain")]).run()
    widget_named(at, "bl_choice").set_value(BL_PLANNED).run()
    assert not _done_is_blocked(at)


@pytest.mark.oracle("property")
def test_the_empty_page_shows_the_errors_of_the_read(folder):
    """The sidebar carried them alone; a page with nothing loaded said only to load files."""
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.session_state["files_source"] = ("folder", str(folder), ("garbage.xer",))
    at.run()
    assert at.session_state["store"] is None
    sidebar = [error.value for error in at.sidebar.error]
    assert sidebar and [error.value for error in at.main.error] == sidebar
    assert any("Load your weekly XER exports" in info.value for info in at.info)


# ---- problems: what the draft refuses ---------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (WindowDraft(True, files=("folder", "/x", ("a.xer",)), refused={("b.xer", ""): "unreadable"}), []),
        (
            WindowDraft(True, files=("folder", "/x", ("a.xer", "b.xer")), refused={("b.xer", ""): "unreadable"}),
            ["b.xer: unreadable"],
        ),
        (
            WindowDraft(
                True, files=("upload", (("a.xer", b"1"),)), refused={("a.xer", DIGEST_OF_1): "same date as z.xer"}
            ),
            ["a.xer: same date as z.xer"],
        ),
        (
            WindowDraft(True, files=("folder", "/x", ("a.xer",)), baseline_error="Baseline file g.xer cannot be read"),
            ["Baseline file g.xer cannot be read"],
        ),  # fmt: skip
    ],
    ids=["refused-not-ticked", "folder-refused", "upload-refused", "baseline-unreadable"],
)
def test_done_is_blocked_by_a_refused_file_ticked_and_by_an_unreadable_baseline(draft, expected):
    assert problems(draft, object()) == expected


# ---- texts ---------------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_per_file_legend_cites_the_option_only_when_it_is_offered(monkeypatch):
    import pandas as pd

    table = pd.DataFrame({"found_by": ["in its file"]})
    monkeypatch.setattr(baseline_window, "baseline_export", lambda: ("export.xml", b""))
    offered = baseline_window._per_file_caption(table, [BL_EACH, BL_PLANNED])
    absent = baseline_window._per_file_caption(table, [BL_PLANNED])
    assert BL_EACH in offered
    assert absent == "In force: no baseline. Below, the baseline each file names."
    assert BL_EACH not in absent


@pytest.mark.oracle("property")
def test_the_baseline_line_names_the_fallback_only_when_the_window_offers_it(folder):
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run(), 2)
    options = widget_named(open_baseline(at), "bl_choice").options
    help_text = at.button(key="baseline_button").help
    assert (BL_EACH in options) == help_text.endswith("and the fallback.")
    assert help_text.startswith("Open to change the baseline")


@pytest.mark.oracle("property")
def test_the_baseline_line_has_no_fallback_in_its_help_without_the_per_file_option(folder, monkeypatch):
    from xerscope.app import baseline_warnings

    monkeypatch.setattr(baseline_warnings, "_baseline_options", lambda *args: ([BL_PLANNED], BL_PLANNED))
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run(), 2)
    assert at.button(key="baseline_button").help == "Open to change the baseline and the earned value basis."


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("name", "label"),
    [
        ("PRJ-ALPHA_2026-08-31.xer", "PRJ-ALPHA_2026-08-31.xer"),  # nothing to read out of an ordinary name
        ("a (1) - copy.xer", "a (1) - copy.xer"),
        ("1. plan.xer", "1\\. plan.xer"),  # a line start stays escaped: no list
        ("- plan.xer", "\\- plan.xer"),
        ("_a_.xer", "\\_a\\_.xer"),
        ("*a*.xer", "\\*a\\*.xer"),
        ("[a](b).xer", "\\[a\\](b).xer"),
        ("a$b.xer", "a\\$b.xer"),
    ],
)
def test_a_label_reads_its_file_name_plainly_where_markdown_cannot_mistake_it(name, label):
    assert ui.label_text(name) == label


# ---- the style sheet -----------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_style_sheet_rings_a_focused_checkbox_and_hides_done_s_badge_on_a_phone():
    css = (Path(xerscope.__file__).parent / "app" / "style.css").read_text(encoding="utf-8")
    assert '[data-testid="stCheckbox"] label:has(input:focus-visible)' in css
    phone = css.split("@media (max-width: 640px)", 1)[1].split("\n}", 1)[0]
    assert ".st-key-files_done button kbd" in phone
