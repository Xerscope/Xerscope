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
    files_done,
    files_upload,
    open_baseline,
    open_files,
    read_folder,
    widget_named,
)
from streamlit.testing.v1 import AppTest

import xerscope
from xerscope.app.base import ui
from xerscope.app.base.session import BL_EACH, BL_FILE, BL_PLANNED
from xerscope.app.baseline import baseline_window, window_draft
from xerscope.app.baseline.window_draft import WindowDraft, problems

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
    assert [name for name, box in boxes.items() if box.disabled] == ["cut.xer", "garbage.xer"]  # no date twin ticked
    assert _shown(boxes["cut.xer"].label) == "cut.xer — truncated (no %E end line)"
    assert _shown(boxes["garbage.xer"].label) == "garbage.xer — unreadable"
    first = sorted(boxes)[0]
    boxes[first].check()
    at.run()
    boxes = {file_name(box): box for box in file_boxes(at)}
    assert boxes["copy.xer"].disabled and not boxes[first].disabled  # the twin of the ticked file waits
    assert _shown(boxes["copy.xer"].label).endswith(f" — same date as {first}")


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
    ],
    ids=["refused-not-ticked", "folder-refused", "upload-refused"],
)
def test_done_is_blocked_by_a_refused_file_ticked(draft, expected):
    assert problems(draft, object()) == expected


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("read", "expected"), [("a.xer", ["Baseline file g.xer cannot be read"]), ("b.xer", [])])
def test_done_is_blocked_by_an_unreadable_baseline_for_the_files_read(monkeypatch, read, expected):
    """For other files the baseline is asked again once they are read: the one drafted is dropped."""
    monkeypatch.setattr(window_draft.st, "session_state", {"files_source": ("folder", "/x", (read,))})
    error = "Baseline file g.xer cannot be read"
    files, choice = ("folder", "/x", ("a.xer",)), {"bl_choice": BL_FILE}
    assert problems(WindowDraft(True, files=files, baseline=choice, baseline_error=error), object()) == expected


# ---- texts ---------------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_per_file_legend_cites_the_option_only_when_it_is_offered(monkeypatch):
    import pandas as pd

    table = pd.DataFrame({"found_by": ["in its file"]})
    monkeypatch.setattr(baseline_window, "baseline_export", lambda: ("export.xml", b""))
    offered = baseline_window._per_file_caption(table, [BL_EACH, BL_PLANNED])
    absent = baseline_window._per_file_caption(table, [BL_PLANNED])
    assert BL_EACH in offered
    assert absent == "In force for the latest update: no baseline. Below, the baseline each file names."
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
    from xerscope.app.baseline import baseline_warnings

    monkeypatch.setattr(baseline_warnings, "baseline_options", lambda *args: ([BL_PLANNED], BL_PLANNED))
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
    css = (Path(xerscope.__file__).parent / "app" / "base" / "style.css").read_text(encoding="utf-8")
    assert '[data-testid="stCheckbox"] label:has(input:focus-visible)' in css
    phone = css.split("@media (max-width: 640px)", 1)[1].split("\n}", 1)[0]
    assert ".st-key-files_done button kbd" in phone


# ---- a date double is refused as an update only: it can still be the baseline -----------------------------


def _tick_the_enabled(at):
    """Tick every box a user can, one click and run each: a box a tick disables cannot be clicked."""
    for name in [file_name(box) for box in file_boxes(at)]:
        box = next(box for box in file_boxes(at) if file_name(box) == name)
        if not box.disabled:
            box.check()
            at.run()
    return at


def _sample_copy(directory, sample_dir, names):
    """Write the first demo files under ``names``: the first two share no date, a third name doubles the first."""
    sources = sorted(sample_dir.glob("*.xer"))
    for name, source in zip(names, [sources[0], sources[1], sources[0]], strict=False):
        (directory / name).write_bytes(source.read_bytes())


@pytest.fixture
def week_and_final(sample_dir, tmp_path, monkeypatch):
    """a-week1.xer and a-week1_final.xer (one status date), a-week2.xer."""
    _sample_copy(tmp_path, sample_dir, ["a-week1.xer", "a-week2.xer", "a-week1_final.xer"])
    for name in ("XERSCOPE_BASELINE", "XERSCOPE_DATA_LOCKED"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    return tmp_path


@pytest.mark.oracle("property")
def test_a_date_double_is_refused_as_an_update_but_offered_and_accepted_as_the_baseline(week_and_final):
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    _tick_the_enabled(at)
    boxes = {file_name(box): box for box in file_boxes(at)}
    assert boxes["a-week1_final.xer"].disabled and not boxes["a-week1.xer"].disabled
    assert _shown(boxes["a-week1_final.xer"].label).endswith(" — same date as a-week1.xer")
    files_done(at)
    open_baseline(at)
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    picker = widget_named(at, "bl_folder_file")
    assert picker.options == ["(none)", "a-week1_final.xer"]  # the double, and no other update of the folder
    picker.set_value("a-week1_final.xer").run()
    assert _said(at, "a-week1_final.xer — readable · PRJ-ALPHA · 29 tasks · 31 Aug 2026")
    assert not _done_is_blocked(at)
    at.button(key="files_done").click().run()
    assert at.session_state["bl_choice"] == BL_FILE and at.session_state["bl_folder_file"] == "a-week1_final.xer"
    assert "a-week1_final.xer" in at.button(key="baseline_button").label


@pytest.mark.oracle("property")
def test_a_date_double_uploaded_is_accepted_as_the_baseline(week_and_final):
    at = read_folder_enabled(AppTest.from_file(APP, default_timeout=120).run())
    open_baseline(at)
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    double = week_and_final / "a-week1_final.xer"
    baseline_upload(at).set_value([(double.name, double.read_bytes(), "text/plain")]).run()
    assert not _done_is_blocked(at)
    assert _said(at, "a-week1_final.xer — readable · PRJ-ALPHA")


def read_folder_enabled(at):
    """Open the Files window, tick the boxes that can be ticked, press Done."""
    return files_done(_tick_the_enabled(open_files(at)))


@pytest.mark.oracle("property")
def test_a_truncated_or_unreadable_file_is_not_offered_as_a_baseline(folder):
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run(), 2)
    open_baseline(at)
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    assert widget_named(at, "bl_folder_file").options == [
        "(none)",
        "copy.xer",
    ]  # the double only: not cut.xer, garbage.xer


# ---- gaps the mutants showed ----------------------------------------------------------------------------


def _undated(data: bytes) -> bytes:
    """A file without a status date: the PROJECT row's plan_start_date and last_recalc_date blanked."""
    lines = data.decode("cp1252").splitlines(keepends=True)
    at = lines.index("%T\tPROJECT" + lines[0][len(lines[0].rstrip("\r\n")) :])
    names, row = lines[at + 1].rstrip("\r\n").split("\t"), lines[at + 2].rstrip("\r\n").split("\t")
    for column in ("plan_start_date", "last_recalc_date"):
        row[names.index(column)] = ""
    lines[at + 2] = "\t".join(row) + lines[at + 2][len(lines[at + 2].rstrip("\r\n")) :]
    return "".join(lines).encode("cp1252")


@pytest.mark.oracle("property")
def test_two_files_without_a_status_date_are_refused_as_such_not_as_doubles(sample_dir, tmp_path, monkeypatch):
    data = sorted(sample_dir.glob("*.xer"))[0].read_bytes()
    (tmp_path / "u1.xer").write_bytes(_undated(data))
    (tmp_path / "u2.xer").write_bytes(_undated(data + b" "))
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    assert [box.disabled for box in file_boxes(at)] == [True, True]
    assert all("same date" not in box.label and "no status date" in box.label for box in file_boxes(at))


@pytest.mark.oracle("property")
def test_an_unticked_upload_stays_unticked_over_a_rerun_and_a_visit_to_the_other_window(folder):
    names = sorted(p.name for p in folder.glob("PRJ*"))[:2]
    at = open_files(read_folder(AppTest.from_file(APP, default_timeout=120).run(), 2))
    files_upload(at).set_value([(name, (folder / name).read_bytes(), "text/plain") for name in names]).run()
    next(box for box in at.checkbox if box.key.startswith("keep:")).uncheck()
    at.run()
    values = [box.value for box in at.checkbox if box.key.startswith("keep:")]
    assert values == [False, True]
    at.button(key="window_link").click().run()
    at.button(key="window_link").click().run()
    assert [box.value for box in at.checkbox if box.key.startswith("keep:")] == values


@pytest.mark.oracle("property")
def test_the_same_date_reason_names_the_other_file_as_a_label_does(sample_dir, tmp_path, monkeypatch):
    """A name with Markdown characters in the reason is escaped where it matters, as ``label_text`` does it."""
    data = sorted(sample_dir.glob("*.xer"))[0].read_bytes()
    (tmp_path / "_x_.xer").write_bytes(data)
    (tmp_path / "zz.xer").write_bytes(data)
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    next(box for box in file_boxes(at) if file_name(box) == "_x_.xer").check()
    at.run()
    double = next(box for box in file_boxes(at) if file_name(box) == "zz.xer")
    assert double.label.endswith(" — same date as \\_x\\_.xer")
    files_upload(at).set_value([("_x_.xer", data, ""), ("zz.xer", data, "")]).run()
    kept = [box for box in at.checkbox if box.key.startswith("keep:")]
    assert kept[1].label.endswith("same date as \\_x\\_.xer")


# ---- the user chooses which file of one status date is read ---------------------------------------------


def _folder_state(at):
    return {file_name(box): (box.value, box.disabled) for box in file_boxes(at)}


@pytest.mark.oracle("property")
def test_the_user_picks_which_file_of_one_date_is_read(week_and_final):
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    assert _folder_state(at)["a-week1.xer"] == (False, False) and _folder_state(at)["a-week1_final.xer"] == (
        False,
        False,
    )
    next(box for box in file_boxes(at) if file_name(box) == "a-week1.xer").check()
    at.run()
    box = next(box for box in file_boxes(at) if file_name(box) == "a-week1_final.xer")
    assert box.disabled and _shown(box.label).endswith(" — same date as a-week1.xer")
    next(box for box in file_boxes(at) if file_name(box) == "a-week1.xer").uncheck()
    at.run()
    assert _folder_state(at)["a-week1_final.xer"] == (False, False)  # unticking frees the other
    next(box for box in file_boxes(at) if file_name(box) == "a-week1_final.xer").check()
    at.run()
    other = next(box for box in file_boxes(at) if file_name(box) == "a-week1.xer")
    assert other.disabled and _shown(other.label).endswith(" — same date as a-week1_final.xer")
    next(box for box in file_boxes(at) if file_name(box) == "a-week2.xer").check()
    at.run()
    files_done(at)
    assert sorted(snapshot.source for snapshot in at.session_state["store"]) == ["a-week1_final.xer", "a-week2.xer"]


@pytest.mark.oracle("property")
def test_select_all_ticks_the_first_of_each_date_and_the_others_wait(week_and_final):
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    next(button for button in at.button if button.label == "Select all").click()
    at.run()
    assert _folder_state(at) == {
        "a-week1.xer": (True, False),
        "a-week1_final.xer": (False, True),
        "a-week2.xer": (True, False),
    }


@pytest.mark.oracle("property")
def test_two_uploads_of_one_date_are_picked_by_the_user_too(week_and_final):
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    names = ["a-week1.xer", "a-week1_final.xer"]
    files_upload(at).set_value([(name, (week_and_final / name).read_bytes(), "text/plain") for name in names]).run()

    def state():
        return [(box.value, box.disabled) for box in at.checkbox if box.key.startswith("keep:")]

    assert state() == [(True, False), (False, True)]  # the first is ticked by default, its twin waits
    next(box for box in at.checkbox if box.key.startswith("keep:")).uncheck()
    at.run()
    assert state() == [(False, False), (False, False)]
    [box for box in at.checkbox if box.key.startswith("keep:")][1].check()
    at.run()
    assert state() == [(False, True), (True, False)]
    assert _said(at, "") and [box.label for box in at.checkbox if box.key.startswith("keep:")][0].endswith(
        "same date as a-week1_final.xer"
    )
    files_done(at)
    assert [snapshot.source for snapshot in at.session_state["store"]] == ["a-week1_final.xer"]


@pytest.mark.oracle("property")
def test_a_file_without_a_status_date_cannot_be_ticked():
    """``reading.store_of`` skips a file without a status date: ticked alone, Done would unload the series."""
    from dataclasses import replace

    import pandas as pd

    from xerscope.app.base.file_headers import first_of_each_date, refusal_reasons, settle_ticks
    from xerscope.xer.model import FileHeader

    dated = FileHeader("a.xer", "P", "only", {"1": 1}, pd.Timestamp("2026-03-02 08:00"), "last_recalc_date")
    undated = replace(dated, data_date=None)
    names, headers = ["a.xer", "b.xer", "c.xer"], [undated, dated, undated]
    assert refusal_reasons(names, headers, [False] * 3) == ["no status date", None, "no status date"]
    assert settle_ticks(names, headers, [None] * 3) == [False, True, False]
    assert first_of_each_date(names, headers) == ["b.xer"]
