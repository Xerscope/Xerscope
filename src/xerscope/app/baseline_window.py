"""The Baseline window: the choices it offers, their names, the per-file table, the undecided updates."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import streamlit as st

from xerscope.analysis import Baseline
from xerscope.analysis.baseline import EV_BASES, KIND_FALLBACK, KIND_IN_FILE, KIND_NONE
from xerscope.analysis.baseline_resolution import NOT_FOUND
from xerscope.analysis.ev_since_baseline import measures_by_baseline
from xerscope.app import sign_in, ui
from xerscope.app.baseline_export import (
    _is_named_in_export,
    _read_export_baseline,
    _resolution,
    baseline_export,
    candidates,
    is_undecided,
    suggestion,
)
from xerscope.app.baseline_file import (
    BASELINES_FOLDER,
    _baseline_file_source,
    _folder_baseline_names,
    _is_baseline_file_offered,
    _picked_folder_baseline,
    drafted_baseline_file,
    is_xml_name,
)
from xerscope.app.baselines import UNDECIDED_FALLBACK, UNDECIDED_NONE
from xerscope.app.session import (
    BASELINE_SCOPE,
    BASELINE_SET,
    BL_EACH,
    BL_FILE,
    BL_NONE,
    BL_PLANNED,
    DRAFT_KEY,
    EV_BASIS_LABEL,
    NBSP,
    UPLOAD_TYPES,
    WINDOW_FILES,
    _baseline_key,
    _baseline_upload_key,
    _close_window,
    _data_locked,
    _parse,
    _undecided_key,
    counted,
)
from xerscope.app.window_draft import WindowDraft, collect_widgets, draw_foot
from xerscope.app.xml_baselines import baseline_per_file, candidates_table
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot, XerError, is_pmxml


def _fallback_options(store: SnapshotStore, exports: list[str]) -> list[str]:
    """Return what an update whose file has no usable baseline can be measured against.

    A separate file on a locked server only when its folder holds a P6 XML export or XERSCOPE_BASELINE
    names a file (nothing can be uploaded there).
    """
    file_choice = _is_baseline_file_offered(os.environ.get("XERSCOPE_BASELINE", ""), exports)
    return ([BL_FILE] if file_choice else []) + store.labels + [BL_PLANNED, BL_NONE]


def banner_kind(baseline: Baseline | None) -> str:
    """Return where ``baseline`` (``baseline_for`` an update) comes from.

    Its file's P6 Project Baseline, the fallback (``_fallback_baseline`` names it so), planned dates, a
    loaded update, a separate file, none.
    """
    if baseline is None:
        return KIND_NONE
    if baseline.kind == KIND_IN_FILE:  # the checks read the file's own baseline whatever the window chose
        return baseline.kind
    if st.session_state.get("baseline") != BL_EACH:  # one baseline for the series, or the planned dates
        return _baseline_short(st.session_state.get("bl_choice", BL_NONE))
    if baseline.kind == KIND_FALLBACK:
        return f"fallback, {_baseline_short(st.session_state.get('bl_fallback', BL_NONE))}"
    return baseline.kind


def _baseline_options(store: SnapshotStore, env_path: str, exports: list[str]) -> tuple[list[str], str]:
    """Return the choices of "Baseline (BL)" and the default one.

    A separate file is offered when it can be had: uploaded, picked in the folder, or named by
    XERSCOPE_BASELINE on a locked server.
    """
    # an update's own baseline: in its file, or in a P6 XML baseline file holding the one its file names
    source = _baseline_file_source(env_path, exports)
    in_files = any(
        snapshot.file_baseline.usable or _is_named_in_export(source, snapshot.file_baseline.proj_id)
        for snapshot in store
    )
    # an export the updates can be looked for in: the separate file, or one of the folder still to pick
    export_at_hand = (source is not None and is_pmxml(source[1])) or any(map(is_xml_name, exports))
    file_choice = _is_baseline_file_offered(env_path, exports)
    options = ([BL_EACH] if in_files or export_at_hand else []) + ([BL_FILE] if file_choice else []) + store.labels
    options += [BL_PLANNED, BL_NONE]
    # BL_EACH leads the list and is the default, unless a baseline file is named by XERSCOPE_BASELINE
    if in_files and not env_path:
        return options, BL_EACH
    return options, BL_FILE if env_path and file_choice else store.labels[0]


def _baseline_short(choice: str) -> str:
    """Return the sidebar line's name for the baseline in use."""
    if choice == BL_FILE:
        if _picked_folder_baseline() is not None:
            return st.session_state["bl_folder_file"]  # as listed: "baselines/<name>" in the subfolder
        held = None if _data_locked() else st.session_state.get("bl_file")
        env_path = os.environ.get("XERSCOPE_BASELINE", "")
        return held[0] if held else Path(env_path).name if Path(env_path).is_file() else "file missing"
    names = {BL_EACH: "in each file", BL_PLANNED: "planned dates", BL_NONE: "none"}
    # a loaded update: its label starts with its data date
    return names.get(choice, f"update {choice.split(' · ')[0]}")


def _reset_stale_drafts(
    draft: WindowDraft, options: list[str], fallback_options: list[str], folder_files: list[str]
) -> None:
    """Start again from the value in force each choice of the draft the store no longer offers.

    ``options``: the baselines offered; ``fallback_options``: what a file with no baseline can be measured
    against; ``folder_files``: the names of the baseline files of the folder.
    """
    offered = {
        "bl_choice": options,
        "ev_basis": list(EV_BASES),
        "bl_fallback": fallback_options,
        "bl_folder_file": folder_files,
        "guid_link": [True, False],
    }
    for key, values in offered.items():
        # the project of a baseline XER is checked against that file's projects by its own picker
        if draft.baseline.get(key) not in values:
            draft.baseline[key] = st.session_state[key]


def _baseline_file_fields(draft: WindowDraft, folder_files: list[str]) -> None:
    """Show the pickers of a baseline file: the one in the folder, and the upload of a .xer or P6 XML.

    The folder picker serves the separate baseline file and each file's own baseline (the file looked for
    in it); the upload only the separate file.
    """
    choice = draft.baseline["bl_choice"]
    wants_file = choice == BL_FILE or (choice == BL_EACH and draft.baseline["bl_fallback"] == BL_FILE)
    if (wants_file or choice == BL_EACH) and len(folder_files) > 1:
        st.selectbox(
            "Baseline file in the folder",
            folder_files,
            index=folder_files.index(draft.baseline["bl_folder_file"]),
            key=_baseline_key("bl_folder_file"),
            format_func=lambda name: name or "(none)",
            help="The P6 XML exports placed next to the .xer files (Export > Primavera P6 XML, Baselines to "
            f"Export), and the .xer and P6 XML files of the '{BASELINES_FOLDER}' subfolder, which can carry the "
            "name of an update. The one picked is the separate baseline file; it is never read as an update. With "
            f"'{BL_EACH}', each update is looked for in a P6 XML one: the baseline its file names, else a copy of "
            "it (Debug, block 5).",
        )
    if wants_file and not _data_locked():
        _baseline_upload(draft)
    draft.baseline_error = ""
    if wants_file:
        _baseline_file_project(draft, folder_files)


def _baseline_upload(draft: WindowDraft) -> None:
    """Show the upload of the separate baseline file."""
    st.file_uploader(
        "Baseline .xer, or a P6 XML export with its baselines",
        type=[*UPLOAD_TYPES, "xml"],
        key=_baseline_upload_key(),
        help="P6 Professional exports a project's baselines in XML only (Export > Primavera P6 XML, "
        "Baselines to Export). Each update is then measured against the baseline its file names.",
    )


def _baseline_file_snapshot(draft: WindowDraft, source: tuple) -> Snapshot | None:
    """Describe the separate baseline file the draft points at, and return its snapshot when it is an XER read.

    Readable: its project, status date and tasks; a P6 XML export is said so. Unreadable: the reason, and
    Done is blocked (``draft.baseline_error``).
    """
    name, data = source
    shown = ui.md_text(name)
    if is_pmxml(data):
        st.caption(f"{shown} — P6 XML export")
        return None
    try:
        snapshot = _parse(*source)
    except XerError as exc:
        draft.baseline_error = f"Baseline file {ui.label_text(name)} cannot be read"
        st.error(ui.md_text(str(exc)))
        return None
    tasks = f"{len(snapshot.tasks):,} tasks".replace(",", NBSP)
    st.caption(
        f"{shown} — readable · {ui.md_text(snapshot.project_code)} · {tasks} · {ui.fmt_date(snapshot.data_date)}"
    )
    return snapshot


def _baseline_file_project(draft: WindowDraft, folder_files: list[str]) -> None:
    """Describe the separate baseline file, and show the project to read from it when it is an XER of several.

    A P6 XML file is read by the baseline the updates name, an XER of one project has nothing to pick.
    """
    source = drafted_baseline_file(draft.baseline["bl_folder_file"], draft.upload, folder_files)
    snapshot = None if source is None else _baseline_file_snapshot(draft, source)
    if snapshot is None or len(snapshot.file_projects) < 2:
        return
    projects = snapshot.file_projects
    codes = dict(zip(projects["proj_id"], projects["proj_short_name"], strict=True))
    if draft.baseline.get("bl_file_project") not in codes:
        draft.baseline["bl_file_project"] = snapshot.project_id
    st.selectbox(
        "Project read from the baseline file",
        list(codes),
        index=list(codes).index(draft.baseline["bl_file_project"]),
        key=_baseline_key("bl_file_project"),
        format_func=lambda proj_id: codes[proj_id] or proj_id,
        help="The baseline XER holds several projects (a project and the baselines exported with it): the one "
        "picked is the baseline. By default, the project the file is read for when no choice is made.",
    )


def _baseline_fields(draft: WindowDraft, store: SnapshotStore) -> None:
    """Show the window's choices: the selectors the sidebar held, same choices, on the draft that Done applies."""
    exports = _folder_baseline_names()
    options, _ = _baseline_options(store, os.environ.get("XERSCOPE_BASELINE", ""), exports)
    fallback_options = _fallback_options(store, exports)
    folder_files = ["", *exports]  # "": none picked
    _reset_stale_drafts(draft, options, fallback_options, folder_files)
    choice = draft.baseline["bl_choice"]
    st.selectbox(
        "Baseline (BL)",
        options,
        index=options.index(choice),
        key=_baseline_key("bl_choice"),
        help="PV, BEI, missed tasks and late tasks are measured against it. "
        "Usually the contract baseline, exported from P6 as its own XER.",
    )
    st.selectbox(
        "Earned value basis",
        list(EV_BASES),
        index=list(EV_BASES).index(draft.baseline["ev_basis"]),
        key=_baseline_key("ev_basis"),
        format_func=EV_BASIS_LABEL.get,
        help="P6 Admin Preferences > Earned Value > 'When calculating earned value from a baseline use' "
        "(P6 default: budgeted values with planned dates). Set it as in your P6 so PV, EV and BAC match. "
        "It also sets the dates of a separate baseline (P6's BL Project Start / Finish): its planned dates, "
        "or its current dates with the two 'current dates' options.",
    )
    st.checkbox(
        "Link renumbered tasks by GUID",
        value=draft.baseline["guid_link"],
        key=_baseline_key("guid_link"),
        help="A task of an update that carries a baseline task's GUID (TASK.guid) under a new Task ID is "
        "measured against that baseline task, as P6 does when the renumbering was carried to the baseline "
        "(Renumber Activity IDs > Renumber Selected Activities in Baselines). Off: it counts as deleted and "
        "new, as P6 does otherwise.",
    )
    if choice == BL_EACH:
        _fallback_fields(draft, store, fallback_options)
    if st.session_state.get(BASELINE_SET):  # before the first Done nothing is read for the baseline
        _baseline_per_file(store, options)
    _baseline_file_fields(draft, folder_files)


def _fallback_fields(draft: WindowDraft, store: SnapshotStore, fallback_options: list[str]) -> None:
    """Show the per-file mode's own fields: the fallback, then the choice of each undecided update."""
    st.selectbox(
        "When a file has no baseline",
        fallback_options,
        index=fallback_options.index(draft.baseline["bl_fallback"]),
        key=_baseline_key("bl_fallback"),
        help="Applies update by update: an update uses the baseline of its own file when it has a usable "
        "one, otherwise this. None: the checks that need a baseline are n/a for that update.",
    )
    if st.session_state.get(BASELINE_SET):
        _undecided_fields(draft, store)


def _undecided_fields(draft: WindowDraft, store: SnapshotStore) -> None:
    """Show, for each baseline undecided updates name, its choice: a candidate of the export, the fallback, none.

    One choice for all the updates naming it, and one button that takes every suggestion.
    """
    groups: dict[str, list[Snapshot]] = {}
    for snapshot in store:
        if is_undecided(snapshot) and candidates(snapshot):
            groups.setdefault(snapshot.file_baseline.proj_id, []).append(snapshot)
    suggested = {pointer: suggestion(updates[0]) for pointer, updates in groups.items()}
    _suggestions_button(draft, groups, suggested)
    for pointer, updates in groups.items():
        _undecided_box(draft, updates, candidates(updates[0]), suggested[pointer])


def _suggestions_button(draft: WindowDraft, groups: dict[str, list[Snapshot]], suggested: dict[str, str]) -> None:
    """Show the button that takes the suggested baseline of each undecided one, when there is any to take."""
    chosen = {update.source: suggested[pointer] for pointer, updates in groups.items() for update in updates}
    chosen = {source: baseline_id for source, baseline_id in chosen.items() if baseline_id}
    if not chosen:
        return
    st.button(
        f"Take the suggested baseline ({counted(len(chosen), 'update')})",
        key="bl_take_suggested",
        on_click=_take_suggested,
        args=(draft, chosen),
        help="The export holds a likely copy of the project, of the status date of these updates; a copy of a "
        "project carries a copy of the baseline then in force. It stays a probable baseline, said so on every "
        "page and in every download. Done applies it.",
    )


def _take_suggested(draft: WindowDraft, chosen: dict[str, str]) -> None:
    """Draft the suggested baseline of each update of ``chosen``; the selectors start from it."""
    collect_widgets(draft)
    draft.undecided.update(chosen)
    ui.start_afresh(BASELINE_SCOPE)


def _undecided_box(draft: WindowDraft, updates: list[Snapshot], held_by: dict[str, str], suggested: str) -> None:
    """Show the selector of the updates naming one undecided baseline, and what tells its candidates apart.

    ``held_by`` is baseline id -> the version of the export holding it. The choice is drafted for each update.
    """
    first = updates[0]
    options = [UNDECIDED_NONE, *held_by, UNDECIDED_FALLBACK]
    labels = {UNDECIDED_NONE: "None: not measured", UNDECIDED_FALLBACK: "The fallback above"}
    labels.update({held: f"Baseline {held}, held by version {version}" for held, version in held_by.items()})
    drafted = draft.undecided.get(first.source)
    others = f" and {counted(len(updates) - 1, 'other update')}" if len(updates) > 1 else ""
    picked = st.selectbox(
        f"Baseline of {first.source}{others} (undecided)",
        options,
        index=options.index(drafted) if drafted in options else 0,
        key=_undecided_key(first.source),
        format_func=labels.__getitem__,
        help="The baseline these files name is not in the export, and the versions of the export created just "
        "before and just after their project hold different baselines: xerscope does not guess. The one you "
        "pick is applied as a probable baseline, said so on every page and in every download.",
    )
    draft.undecided.update({update.source: picked for update in updates})
    _candidates_fields(updates[-1], held_by, suggested)


def _candidates_fields(update: Snapshot, held_by: dict[str, str], suggested: str) -> None:
    """Show the candidates of ``update`` side by side; on demand, the earned value each one gives.

    On demand because each candidate is then read from the export, which can weigh over a gigabyte.
    """
    export = baseline_export()
    if export is None:
        return
    table = candidates_table(update, held_by, suggested, export[2])
    is_measured = st.toggle(
        f"Compare the earned value of {update.source} on each",
        key=ui.fresh_key(BASELINE_SCOPE, f"measure:{update.source}"),
        help="Reads each candidate in the export and gives the BAC, PV, EV and SPI of the update against it, on "
        "the earned value basis in force: how much the choice changes.",
    )
    if is_measured:
        read = {baseline_id: _read_export_baseline(export, baseline_id) for baseline_id in held_by}
        measures = measures_by_baseline(update, {key: one for key, one in read.items() if one is not None})
        table = table.merge(measures, on="baseline", how="left")
    ui.table(table, key=f"bl_candidates_{update.source}", reading="bl_candidates")


def _fallback_label() -> str:
    """Return the fallback in force as the window's table names it, blank for none."""
    fallback = st.session_state.get("fallback")
    if fallback is None:
        return ""
    return BL_PLANNED if fallback == BL_PLANNED else fallback.label


def _per_file_caption(table: pd.DataFrame, options: list[str]) -> str:
    """Return the caption of the window's per-file table.

    The baselines in force in the per-file mode, or what that mode would give beside the single baseline
    in force (when ``options``, the choices offered, hold it); and, without an export, why most updates
    have none.
    """
    would_give = f" and what '{BL_EACH}' would give it" if BL_EACH in options else ""
    choice = st.session_state.get("baseline")
    if choice == BL_EACH:
        caption = "Baseline of each update, as in force now (Done applies the choices above)."
    elif isinstance(choice, Baseline) or choice == BL_PLANNED:
        in_force = BL_PLANNED if choice == BL_PLANNED else choice.label
        caption = (
            f"In force: every update is measured against {in_force}. Below, the baseline each file names{would_give}."
        )
    else:
        caption = f"In force: no baseline. Below, the baseline each file names{would_give}."
    without = int((table["found_by"] == NOT_FOUND).sum())
    if without and baseline_export() is None:
        caption += (
            f" {without} of {len(table)} have none: P6 writes no baseline in an XER. Put the P6 XML export "
            "of the baselines (Export > Primavera P6 XML, Baselines to Export) next to the files."
        )
    return caption


def _baseline_per_file(store: SnapshotStore, options: list[str]) -> None:
    """Show the window's table of the baseline each update names and is, or would be, measured against.

    In the per-file mode (``xml_baselines.baseline_per_file``), with the fallback and the baselines of the
    export that could not be read. Drawn by ``ui.table``, which labels and formats its columns.
    """
    found = {snapshot.source: _resolution(snapshot) for snapshot in store}
    unreadable = frozenset(st.session_state.get("_export_read_errors", {}))
    chosen = {name: pick for name, pick in st.session_state.get("bl_undecided", {}).items() if pick != UNDECIDED_NONE}
    table = baseline_per_file(store, found, _fallback_label(), unreadable, chosen)
    st.caption(_per_file_caption(table, options))
    labels = {"names": "Names (sum_base_proj_id)", "measured_against": "Measured against", "found_by": "Found"}
    overrides = {name: st.column_config.TextColumn(label) for name, label in labels.items()}
    ui.table(table, key="baseline_per_file", overrides=overrides)


@st.dialog("Baseline", width="large", on_dismiss=_close_window)
@sign_in.checked
def baseline_dialog(store: SnapshotStore) -> None:
    """Show the Baseline window of the sidebar's Baseline line, and of a series just read.

    A widget inside it reruns this function only (st.dialog is a fragment): nothing applies before Done,
    which applies the draft shared with the Files window; closing it otherwise changes nothing.
    """
    draft = st.session_state[DRAFT_KEY]
    collect_widgets(draft)
    with st.container(key="files_sheet"):
        _baseline_fields(draft, store)
        draw_foot(draft, store, WINDOW_FILES)
