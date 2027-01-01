"""The Baseline window: the choices it offers, their names, the per-file table, the undecided updates."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import streamlit as st

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.ev_since_baseline import measures_by_baseline
from xerscope.analysis.schedule.baseline import (
    EV_BASES,
    KIND_FALLBACK,
    KIND_IN_FILE,
    KIND_NONE,
    KIND_PICKED,
    KIND_PLANNED,
    KIND_TEXT,
)
from xerscope.analysis.schedule.baseline_resolution import NOT_FOUND, Export
from xerscope.app.access import sign_in
from xerscope.app.base import ui
from xerscope.app.base.session import (
    BASELINE_SCOPE,
    BASELINE_SET,
    BL_EACH,
    BL_FILE,
    BL_NONE,
    BL_PLANNED,
    DRAFT_KEY,
    EV_BASIS_LABEL,
    NBSP,
    REFUSED_LINK,
    UPLOAD_TYPES,
    WINDOW_FILES,
    baseline_choice_key,
    baseline_upload_key,
    cached_pmxml_index,
    close_window,
    counted,
    data_locked,
    parsed_snapshot,
    undecided_baseline_key,
)
from xerscope.app.baseline.baseline_comparison import comparison_fields
from xerscope.app.baseline.baseline_export import (
    baseline_export,
    candidates,
    export_baseline_or_none,
    export_contents,
    is_named_in_export,
    is_undecided,
    resolution_of,
    suggestion,
)
from xerscope.app.baseline.baseline_file import (
    BASELINES_FOLDER,
    drafted_baseline_file,
    folder_baseline_names,
    is_baseline_file_offered,
    is_server_file,
    is_xml_name,
    picked_folder_baseline,
    refused_baseline_links,
    separate_baseline_file,
    separate_file_tag,
)
from xerscope.app.baseline.baselines import (
    UNDECIDED_FALLBACK,
    UNDECIDED_NONE,
    baseline_for,
    has_picked_baseline,
    kind_of,
)
from xerscope.app.baseline.window_draft import LAST_CHOICE, LastChoice, WindowDraft, collect_widgets, draw_foot
from xerscope.app.baseline.xml_baselines import baseline_per_file, candidates_table
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot, XerError, is_pmxml

NO_BASELINE_FILE = "Upload or pick the baseline file"
NO_BASELINE_FILE_LOCKED = "Pick the baseline file or another baseline"  # a locked server takes no upload


def fallback_choices(store: SnapshotStore, exports: list[str]) -> list[str]:
    """Return what an update whose file has no usable baseline can be measured against.

    A separate file on a locked server only when its folder holds a P6 XML export or XERSCOPE_BASELINE
    names a file (nothing can be uploaded there).
    """
    file_choice = is_baseline_file_offered(os.environ.get("XERSCOPE_BASELINE", ""), exports)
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
    if baseline.kind == KIND_PICKED and baseline.found_by == BL_FILE:
        return baseline.snapshot.source  # the file it was read from: an earlier update keeps its own
    if baseline.kind in (KIND_PICKED, KIND_PLANNED):
        return baseline_short_name(baseline.found_by)
    if baseline.kind == KIND_FALLBACK:
        return f"fallback, {baseline_short_name(st.session_state.get('bl_fallback', BL_NONE))}"
    return baseline.kind


def baseline_options(store: SnapshotStore, env_path: str, exports: list[str]) -> tuple[list[str], str | None]:
    """Return the baselines the window offers and the one chosen before the user does.

    None is, so that the baseline is a decision and not the first of a list; only the file a server names
    (XERSCOPE_BASELINE) is one already made. A separate file is offered when it can be had: uploaded, picked
    in the folder, or named by XERSCOPE_BASELINE on a locked server.
    """
    # an update's own baseline: in its file, or in a P6 XML baseline file holding the one its file names
    source = separate_baseline_file(env_path, exports)
    in_files = any(
        snapshot.file_baseline.usable or is_named_in_export(source, snapshot.file_baseline.proj_id)
        for snapshot in store
    )
    # an export the updates can be looked for in: the separate file, or one of the folder still to pick
    export_at_hand = (source is not None and is_pmxml(source[1])) or any(map(is_xml_name, exports))
    file_choice = is_baseline_file_offered(env_path, exports)
    options = ([BL_EACH] if in_files or export_at_hand else []) + ([BL_FILE] if file_choice else []) + store.labels
    options += [BL_PLANNED, BL_NONE]
    return options, BL_FILE if env_path and file_choice else None


def _baseline_file_short() -> str:
    """Return the name of the separate baseline file in use, "file missing" without one."""
    if picked_folder_baseline() is not None:
        return st.session_state["bl_folder_file"]  # as listed: "baselines/<name>" in the subfolder
    held = None if data_locked() else st.session_state.get("bl_file")
    if held:
        return held[0]
    env_path = os.environ.get("XERSCOPE_BASELINE", "")
    return Path(env_path).name if is_server_file(env_path) else "file missing"


def baseline_short_name(choice: str | None) -> str:
    """Return the sidebar line's name for the baseline in use."""
    if choice is None:
        return "to choose"
    if choice == BL_FILE:
        return _baseline_file_short()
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


def _baseline_file_fields(draft: WindowDraft, store: SnapshotStore, folder_files: list[str]) -> None:
    """Show the pickers of a baseline file: the one in the folder, and the upload of a .xer or P6 XML.

    The folder picker serves the separate baseline file and the updates' own baselines (the export looked for
    in), so every choice but planned dates; the upload only the separate file.
    """
    choice = draft.baseline["bl_choice"]
    wants_file = choice == BL_FILE or (choice == BL_EACH and draft.baseline["bl_fallback"] == BL_FILE)
    if choice not in (None, BL_PLANNED) and len(folder_files) > 1:
        st.selectbox(
            "Baseline file in the folder",
            folder_files,
            index=folder_files.index(draft.baseline["bl_folder_file"]),
            key=baseline_choice_key("bl_folder_file"),
            format_func=lambda name: name or "(none)",
            help="The P6 XML exports placed next to the .xer files (Export > Primavera P6 XML, Baselines to "
            f"Export), and the .xer and P6 XML files of the '{BASELINES_FOLDER}' subfolder, which can carry the "
            "name of an update. The one picked is the separate baseline file; it is never read as an update. With "
            f"'{BL_EACH}', each update is looked for in a P6 XML one: the baseline its file names, else a copy of "
            "it (Debug, block 5). With another choice, the updates before the latest are.",
        )
    _say_refused_links()
    if wants_file and not data_locked():
        _baseline_upload(draft)
    draft.baseline_error = ""
    if wants_file:
        _baseline_file_project(draft, store, folder_files)
        _refuse_two_baseline_files(draft, choice)


def _say_refused_links() -> None:
    """Name the files of the folder not offered as a baseline because they link outside it."""
    refused = refused_baseline_links()
    if refused:
        st.caption(f"Not offered, {REFUSED_LINK}: {', '.join(map(ui.md_text, refused))}.")


def _refuse_two_baseline_files(draft: WindowDraft, choice: str) -> None:
    """Block Done while a file of the folder is picked and another is uploaded (``draft.baseline_error``).

    One separate file is held, and ``separate_baseline_file`` takes the folder's: the upload would be held and
    never read, without a word. Emptying the folder's list here would lose the updates read from an export.
    """
    folder_file = draft.baseline["bl_folder_file"]
    if draft.upload is None or not folder_file:
        return
    reason = (
        f"Two baseline files: {ui.md_text(folder_file)} of the folder and {ui.md_text(draft.upload.name)}, "
        "uploaded. Set the folder's list to (none), or remove the upload."
    )
    if choice == BL_EACH and is_xml_name(folder_file):
        reason += " With the list on (none), the earlier updates are no longer looked for in the export."
    draft.baseline_error = reason


def _baseline_upload(draft: WindowDraft) -> None:
    """Show the upload of the separate baseline file."""
    st.file_uploader(
        "Baseline .xer, or a P6 XML export with its baselines",
        type=[*UPLOAD_TYPES, "xml"],
        key=baseline_upload_key(),
        help="P6 Professional exports a project's baselines in XML only (Export > Primavera P6 XML, "
        "Baselines to Export). Pick the one to read once the file is uploaded.",
    )


def _baseline_file_snapshot(draft: WindowDraft, source: tuple) -> Snapshot | None:
    """Describe the separate baseline file the draft points at, and return its snapshot when it is an XER read.

    Readable: its project, status date and tasks. Unreadable: the reason, and Done is blocked
    (``draft.baseline_error``).
    """
    name, data = source
    shown = ui.md_text(name)
    try:
        snapshot = parsed_snapshot(*source)
    except XerError as error:
        draft.baseline_error = f"Baseline file {ui.label_text(name)} cannot be read"
        st.error(ui.md_text(str(error)))
        return None
    tasks = f"{len(snapshot.tasks):,} tasks".replace(",", NBSP)
    st.caption(
        f"{shown} — readable · {ui.md_text(snapshot.project_code)} · {tasks} · {ui.fmt_date(snapshot.data_date)}"
    )
    return snapshot


def _export_baseline_field(draft: WindowDraft, source: tuple, latest: Snapshot) -> None:
    """Show the baselines of a P6 XML export, one to pick for the latest update.

    The one that update names starts picked, as P6 measures against it, or the only one of the file. Otherwise
    none does, and Done waits for the pick (``draft.baseline_error``).
    """
    name, data = source
    try:
        listed = {baseline.object_id: baseline for baseline in cached_pmxml_index(name, data).baselines}
    except XerError as error:
        draft.baseline_error = f"Baseline file {ui.label_text(name)} cannot be read"
        st.error(ui.md_text(str(error)))
        return
    pointer = latest.file_baseline.proj_id
    if draft.baseline.get("bl_file_project") not in listed:
        only = next(iter(listed)) if len(listed) == 1 else None
        draft.baseline["bl_file_project"] = pointer if pointer in listed else only
    picked = draft.baseline["bl_file_project"]

    def described(object_id: str) -> str:
        baseline = listed[object_id]
        named = " · named by the update" if object_id == pointer else ""
        return (
            f"{baseline.code} ({object_id}) · {baseline.name} · status date {baseline.data_date[:10]} · "
            f"{baseline.activities} tasks{named}"
        )

    st.selectbox(
        "Baseline read from the P6 XML export",
        list(listed),
        index=None if picked is None else list(listed).index(picked),
        key=baseline_choice_key("bl_file_project"),
        format_func=described,
        placeholder="Pick the baseline in force at this update",
        help="A P6 XML export holds every baseline ticked at the export, drafts included. The one picked is the "
        "baseline the latest update is measured against.",
    )
    if picked is None:
        draft.baseline_error = "Pick the baseline to read from the P6 XML export"


def _baseline_file_project(draft: WindowDraft, store: SnapshotStore, folder_files: list[str]) -> None:
    """Describe the separate baseline file, and show what to read from it when it holds several plans.

    The baselines of a P6 XML export, the projects of an XER; an XER of one project has nothing to pick.
    """
    source = drafted_baseline_file(draft.baseline["bl_folder_file"], draft.upload, folder_files)
    if source is None:
        draft.baseline_error = NO_BASELINE_FILE_LOCKED if data_locked() else NO_BASELINE_FILE
        return
    if is_pmxml(source[1]):
        _export_baseline_field(draft, source, store.latest)
        return
    snapshot = _baseline_file_snapshot(draft, source)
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
        key=baseline_choice_key("bl_file_project"),
        format_func=lambda proj_id: codes[proj_id] or proj_id,
        help="The baseline XER holds several projects (a project and the baselines exported with it): the one "
        "picked is the baseline. By default, the project the file is read for when no choice is made.",
    )


def named_baseline_text(store: SnapshotStore, export: Export | None) -> str:
    """Return which baseline the latest update names, and whether it is the one the update before it named.

    A copy of the project carries its baseline under a new id: only an export, which holds the contents, tells
    a copy from another plan.
    """
    named = store.latest.file_baseline.proj_id
    if not named:
        return "The latest update names no baseline in P6."
    text = f"The latest update names baseline {ui.md_text(named)} in P6"
    before = store[-2].file_baseline.proj_id if len(store) > 1 else ""
    if not before:
        return f"{text}."
    shown = ui.md_text(before)  # as ``named``: free text of the file, the ids themselves kept to compare
    if named == before:
        return f"{text}, as the update before it."
    if export is None or not {named, before} <= export.baseline_ids:
        return f"{text}, the one before it {shown}: another baseline, or a copy of the same. Check which is in force."
    if export.same_content(named, before):
        return f"{text}, a copy of baseline {shown}, which the update before it named."
    return f"{text}, another plan than baseline {shown}, which the update before it named. Check which is in force."


def _baseline_fields(draft: WindowDraft, store: SnapshotStore) -> None:
    """Show the window's choices: the selectors the sidebar held, same choices, on the draft that Done applies."""
    exports = folder_baseline_names()
    options, _ = baseline_options(store, os.environ.get("XERSCOPE_BASELINE", ""), exports)
    fallback_options = fallback_choices(store, exports)
    folder_files = ["", *exports]  # "": none picked
    _reset_stale_drafts(draft, options, fallback_options, folder_files)
    choice = draft.baseline["bl_choice"]
    st.selectbox(
        f"Baseline of the latest update ({ui.fmt_date(store.latest.data_date)})",
        options,
        index=None if choice is None else options.index(choice),
        key=baseline_choice_key("bl_choice"),
        placeholder="Choose the baseline in force at this update",
        help="PV, BEI, missed tasks and late tasks of the latest update are measured against it: the baseline in "
        "force at its status date, usually the contract baseline. The earlier updates keep the baseline their own "
        "file names, when it is held, and are not measured otherwise.",
    )
    st.caption(named_baseline_text(store, export_contents()))
    if choice is None:
        _last_choice_field(draft, options)
    st.selectbox(
        "Earned value basis",
        list(EV_BASES),
        index=list(EV_BASES).index(draft.baseline["ev_basis"]),
        key=baseline_choice_key("ev_basis"),
        format_func=EV_BASIS_LABEL.get,
        help="P6 Admin Preferences > Earned Value > 'When calculating earned value from a baseline use' "
        "(P6 default: budgeted values with planned dates). Set it as in your P6 so PV, EV and BAC match. "
        "It also sets the dates of a separate baseline (P6's BL Project Start / Finish): its planned dates, "
        "or its current dates with the two 'current dates' options.",
    )
    st.checkbox(
        "Link renumbered tasks by GUID",
        value=draft.baseline["guid_link"],
        key=baseline_choice_key("guid_link"),
        help="A task of an update that carries a baseline task's GUID (TASK.guid) under a new Task ID is "
        "measured against that baseline task, as P6 does when the renumbering was carried to the baseline "
        "(Renumber Activity IDs > Renumber Selected Activities in Baselines). Off: it counts as deleted and "
        "new, as P6 does otherwise.",
    )
    comparison_fields(draft, store, folder_files)
    if choice == BL_EACH:
        _fallback_fields(draft, store, fallback_options)
    elif choice != BL_PLANNED and st.session_state.get(BASELINE_SET):
        earlier = [snapshot for snapshot in store if snapshot.source != store.latest.source]
        earlier = [snapshot for snapshot in earlier if not has_picked_baseline(snapshot)]
        _undecided_fields(draft, earlier, is_fallback_offered=False)
    if st.session_state.get(BASELINE_SET):  # before the first Done nothing is read for the baseline
        _baseline_per_file(store, options)
    _baseline_file_fields(draft, store, folder_files)


def _last_choice_field(draft: WindowDraft, options: list[str]) -> None:
    """Show the baseline chosen for the files read before these, and the button that takes it again."""
    last = st.session_state.get(LAST_CHOICE)
    if last is None or last.baseline not in options:
        return
    if last.baseline == BL_FILE and (not last.file or last.file != separate_file_tag()):
        return  # another file under that choice now, or none: not what was chosen
    chosen = ui.md_text(_last_choice_text(last))
    st.caption(f"For {ui.fmt_date(last.data_date)} you chose {chosen}: that update keeps it.")
    st.button(
        "Use it again",
        key="bl_use_again",
        on_click=_take_last_choice,
        args=(draft, last),
        help="Fills in the choice above; Done applies it. Check that this baseline is still the one in force.",
    )


def _last_choice_text(last: LastChoice) -> str:
    """Return the last choice as a sentence names it, with the baseline read when the file holds several."""
    name = baseline_short_name(last.baseline)
    if last.baseline == BL_FILE and last.file_project:
        return f"baseline {last.file_project} of {name}"
    return name


def _take_last_choice(draft: WindowDraft, last: LastChoice) -> None:
    """Draft the baseline chosen for the files read before; the selectors start from it."""
    collect_widgets(draft)
    draft.baseline.update({"bl_choice": last.baseline, "bl_file_project": last.file_project})
    ui.start_afresh(BASELINE_SCOPE)


def _fallback_fields(draft: WindowDraft, store: SnapshotStore, fallback_options: list[str]) -> None:
    """Show the per-file mode's own fields: the fallback, then the choice of each undecided update."""
    st.selectbox(
        "When a file has no baseline",
        fallback_options,
        index=fallback_options.index(draft.baseline["bl_fallback"]),
        key=baseline_choice_key("bl_fallback"),
        help="Applies update by update, to one whose file has no usable baseline; an undecided update takes it only "
        "once you set it to the fallback. Planned dates serve all of these; a file or an update picked here serves "
        "only the latest update and the undecided ones so set. None: the checks that need a baseline are n/a for "
        "that update.",
    )
    if st.session_state.get(BASELINE_SET):
        _undecided_fields(draft, list(store), is_fallback_offered=True)


def _undecided_fields(draft: WindowDraft, updates: list[Snapshot], is_fallback_offered: bool) -> None:
    """Show, for each baseline undecided ``updates`` name, its choice: a candidate of the export, the fallback, none.

    One choice for all the updates naming it, and one button that takes every suggestion. The fallback is offered
    in the per-file mode only, which draws its control.
    """
    groups: dict[str, list[Snapshot]] = {}
    for snapshot in updates:
        if is_undecided(snapshot) and candidates(snapshot):
            groups.setdefault(snapshot.file_baseline.proj_id, []).append(snapshot)
    suggested = {pointer: suggestion(updates[0]) for pointer, updates in groups.items()}
    _suggestions_button(draft, groups, suggested)
    for pointer, alike in groups.items():
        _undecided_box(draft, alike, candidates(alike[0]), suggested[pointer], is_fallback_offered)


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


def _undecided_box(
    draft: WindowDraft, updates: list[Snapshot], held_by: dict[str, str], suggested: str, is_fallback_offered: bool
) -> None:
    """Show the selector of the updates naming one undecided baseline, and what tells its candidates apart.

    ``held_by`` is baseline id -> the version of the export holding it. The choice is drafted for each update.
    """
    first = updates[0]
    drafted = draft.undecided.get(first.source)
    labels = {UNDECIDED_NONE: "None: not measured", UNDECIDED_FALLBACK: "The fallback above"}
    labels.update({held: f"Baseline {held}, held by version {version}" for held, version in held_by.items()})
    options = [UNDECIDED_NONE, *held_by]
    if is_fallback_offered:
        options.append(UNDECIDED_FALLBACK)
    elif drafted == UNDECIDED_FALLBACK:
        # drafted in the per-file mode: the entry reads "None" here and keeps that value until another is picked
        options[0], labels[UNDECIDED_FALLBACK] = UNDECIDED_FALLBACK, labels[UNDECIDED_NONE]
    others = f" and {counted(len(updates) - 1, 'other update')}" if len(updates) > 1 else ""
    picked = st.selectbox(
        f"Baseline of {ui.label_text(first.source)}{others} (undecided)",
        options,
        index=options.index(drafted) if drafted in options else 0,
        key=undecided_baseline_key(first.source),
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
        f"Compare the earned value of {ui.label_text(update.source)} on each",
        key=ui.fresh_key(BASELINE_SCOPE, f"measure:{update.source}"),
        help="Reads each candidate in the export and gives the BAC, PV, EV and SPI of the update against it, on "
        "the earned value basis in force: how much the choice changes.",
    )
    if is_measured:
        read = {baseline_id: export_baseline_or_none(export, baseline_id) for baseline_id in held_by}
        measures = measures_by_baseline(update, {key: one for key, one in read.items() if one is not None})
        table = table.merge(measures, on="baseline", how="left")
    ui.table(table, key=f"bl_candidates_{update.source}", reading="bl_candidates")


def _fallback_label() -> str:
    """Return the fallback in force as the window's table names it, blank for none."""
    fallback = st.session_state.get("fallback")
    if fallback is None:
        return ""
    return BL_PLANNED if fallback == BL_PLANNED else fallback.label


def _in_force_text(choice: Baseline | str | None) -> str:
    """Return the baseline in force as the table's caption opens with it: picked, it is the latest update's."""
    if choice == BL_PLANNED:
        return f"In force: {BL_PLANNED}"
    in_force = choice.label if isinstance(choice, Baseline) else "no baseline"
    return f"In force for the latest update: {in_force}"


def _per_file_caption(table: pd.DataFrame, options: list[str]) -> str:
    """Return the caption of the window's per-file table.

    The baselines in force in the per-file mode, or what that mode would give beside the single baseline
    in force (when ``options``, the choices offered, hold it); and, without an export, why most updates
    have none.
    """
    choice = st.session_state.get("baseline")
    if choice == BL_EACH:
        caption = "Baseline of each update, as in force now (Done applies the choices above)."
    else:
        would_give = f" and what '{BL_EACH}' would give it" if BL_EACH in options else ""
        caption = f"{_in_force_text(choice)}. Below, the baseline each file names{would_give}."
        if BL_EACH in options:
            caption += " A baseline kept for an earlier update is not in it."
    without = int((table["found_by"] == NOT_FOUND).sum())
    if without and baseline_export() is None:
        caption += (
            f" {without} of {len(table)} have none: P6 writes no baseline in an XER. Put the P6 XML export "
            "of the baselines (Export > Primavera P6 XML, Baselines to Export) next to the files."
        )
    return caption


def _in_force(store: SnapshotStore, table: pd.DataFrame) -> pd.DataFrame:
    """Return ``table`` saying of each update the baseline its pages read (``baseline_for``), by source and kind.

    Where there is none, ``table`` gives the reason: it is built without a fallback.
    """
    rows = table.to_dict("records")
    for row, snapshot in zip(rows, store, strict=True):
        baseline = baseline_for(snapshot, link=False)
        if baseline is not None:
            row["measured_against"], row["found_by"] = baseline.source, KIND_TEXT[kind_of(baseline)]
        elif row["found_by"] != NOT_FOUND:
            row["measured_against"], row["found_by"] = "none", NOT_FOUND
    return pd.DataFrame(rows, columns=table.columns)


def _baseline_per_file(store: SnapshotStore, options: list[str]) -> None:
    """Show the window's table of the baseline each update names and is, or would be, measured against.

    In the per-file mode, what the pages read (``_in_force``); else what that mode would give
    (``xml_baselines.baseline_per_file``). Drawn by ``ui.table``, which labels and formats its columns.
    """
    found = {snapshot.source: resolution_of(snapshot) for snapshot in store}
    unreadable = frozenset(st.session_state.get("_export_read_errors", {}))
    chosen = {name: pick for name, pick in st.session_state.get("bl_undecided", {}).items() if pick != UNDECIDED_NONE}
    if st.session_state.get("baseline") == BL_EACH:
        table = _in_force(store, baseline_per_file(store, found, "", unreadable, chosen))
    else:
        table = baseline_per_file(store, found, _fallback_label(), unreadable, chosen)
    st.caption(_per_file_caption(table, options))
    labels = {"names": "Names (sum_base_proj_id)", "measured_against": "Measured against", "found_by": "Found"}
    overrides = {name: st.column_config.TextColumn(label) for name, label in labels.items()}
    ui.table(table, key="baseline_per_file", overrides=overrides)


@st.dialog("Baseline", width="large", on_dismiss=close_window)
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
