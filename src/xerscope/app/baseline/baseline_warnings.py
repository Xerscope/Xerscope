"""The sidebar's Baseline line and what the sidebar says about the baseline in use."""

from __future__ import annotations

import os
from functools import partial

import streamlit as st

from xerscope.analysis import Baseline
from xerscope.analysis.schedule.baseline import (
    DEFAULT_EV_BASIS,
    EV_BASES,
    KIND_CHOSEN,
    KIND_FALLBACK,
    KIND_NONE,
    KIND_PROBABLE,
    KIND_TEXT,
    absent_project_baselines,
    other_project_baselines,
    project_codes,
    renumbered_by_guid,
    uses_project_baseline,
)
from xerscope.analysis.schedule.baseline_resolution import LOADED_UPDATE
from xerscope.app.base import ui
from xerscope.app.base.session import (
    BASELINE_ASKED,
    BASELINE_SET,
    BL_EACH,
    BL_FILE,
    BL_NONE,
    BL_PLANNED,
    counted,
    session_cache,
)
from xerscope.app.baseline.baseline_export import baseline_export_or_error, export_contents, is_undecided
from xerscope.app.baseline.baseline_file import (
    BASELINE_FILES,
    baseline_files_tag,
    folder_baseline_names,
    is_xml_name,
    separate_items,
    server_file_error,
)
from xerscope.app.baseline.baseline_window import baseline_options, baseline_short_name, fallback_choices
from xerscope.app.baseline.baselines import (
    apply_fallback_choice,
    baseline_for,
    baseline_from_choice,
    data_identity,
    kind_of,
)
from xerscope.app.baseline.kept_baselines import keep_baselines
from xerscope.app.baseline.window_draft import open_window
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot


def _describe_baseline(sidebar, store: SnapshotStore, baseline: Baseline) -> list[ui.Notice]:
    """Show the baseline in force, and return what to say when it is dated after the latest update."""
    sidebar.caption(f"{ui.md_text(baseline.label)} · {len(baseline.frame)} tasks · {baseline.bac_hours:,.0f} labor h")
    baseline_date, latest_date = baseline.snapshot.data_date, store.latest.data_date
    if baseline_date is not None and latest_date is not None and baseline_date > latest_date:
        return [
            ui.Notice(
                "Baseline dated after the latest update: figures not comparable.",
                f"Its status date is {ui.fmt_date(baseline_date)}, the latest update's {ui.fmt_date(latest_date)}: "
                "that plan did not exist yet.",
            )
        ]
    return []


def _kinds(store: SnapshotStore) -> dict[str, str]:
    """Return the kind of baseline each update of the series is measured against, by file name."""
    return {snapshot.source: kind_of(baseline_for(snapshot, link=False)) for snapshot in store}


def _which_updates(snapshots: list[Snapshot]) -> str:
    """Return the updates a sidebar line is about, short.

    The file of a single one, else a count and the dates (a list of long file names made the lines
    unreadable on a long series).
    """
    if len(snapshots) == 1:
        return ui.md_text(snapshots[0].source)
    count = counted(len(snapshots), "update")
    span = _date_span(snapshots)
    if span:
        return f"{count}, {span}"
    return count


def _dates_or_file(snapshots: list[Snapshot]) -> str:
    """Return the file of a single update, else the first and last data dates of the updates."""
    if len(snapshots) == 1:
        return ui.md_text(snapshots[0].source)
    return _date_span(snapshots)


def _date_span(snapshots: list[Snapshot]) -> str:
    """Return the ``first → last`` data date of the updates, or the only date; empty when none has one."""
    dates = sorted(snapshot.data_date for snapshot in snapshots if snapshot.data_date is not None)
    if not dates:
        return ""
    first, last = ui.fmt_date(dates[0]), ui.fmt_date(dates[-1])
    return first if len(dates) == 1 else f"{first} → {last}"


def _files_name(snapshots: list[Snapshot]) -> str:
    """Return the subject and verb of a sentence on one update ("its file names") or several."""
    return "its file names" if len(snapshots) == 1 else "their files name"


def _export_errors(store: SnapshotStore, choice: str) -> list[ui.Notice]:
    """Say why the export the updates are looked for in, or one of its baselines, cannot be read.

    The separate file says it itself when it is the choice (``baseline_from_choice``).
    """
    _kinds(store)  # reads the baseline of each update: what cannot be is recorded
    export_error = "" if choice == BL_FILE else baseline_export_or_error()[1]
    found = [ui.Notice("Baselines export not read.", ui.md_text(export_error), "error")] if export_error else []
    for baseline_id, error in sorted(st.session_state.get("_export_read_errors", {}).items()):
        sentence = f"Baseline {ui.md_text(baseline_id)} of the export not read."
        found.append(ui.Notice(sentence, ui.md_text(error), "error"))
    return found


def _resolution_warnings(updates: list[Snapshot], kinds: dict[str, str]) -> list[ui.Notice]:
    """Say which of ``updates`` are measured against a baseline their file does not name, or wait for one."""
    chosen = [snapshot for snapshot in updates if kinds[snapshot.source] == KIND_CHOSEN]
    probable = [snapshot for snapshot in updates if kinds[snapshot.source] == KIND_PROBABLE]
    loaded = _loaded_updates_used(probable)
    probable = [snapshot for snapshot in probable if snapshot.source not in loaded]
    said = (
        (
            chosen,
            "on a baseline chosen by hand, not the one named in P6.",
            "; you picked one of its candidates in the Baseline window.",
        ),
        (
            probable,
            "compared to an uncertain baseline: see the Baseline window.",
            "; the closest version is used. Which one: under the title of each page.",
        ),
        (
            _undecided(updates, kinds),
            "without a baseline: pick one in the Baseline window.",
            ", and the versions around it hold different ones: xerscope does not guess.",
        ),
    )
    found = [
        ui.Notice(
            f"{counted(len(updates), 'update')} {sentence}",
            f"{_which_updates(updates)}: the baseline {_files_name(updates)} is not in the export{why}",
        )
        for updates, sentence, why in said
        if updates
    ]
    return found + _loaded_update_warnings([snapshot for snapshot in updates if snapshot.source in loaded], loaded)


def _loaded_updates_used(updates: list[Snapshot]) -> dict[str, str]:
    """Return, for each of ``updates`` measured against a loaded update, that update's file (file -> file)."""
    found = ((snapshot.source, baseline_for(snapshot, link=False)) for snapshot in updates)
    return {
        source: baseline.snapshot.source
        for source, baseline in found
        if baseline is not None and baseline.found_by == LOADED_UPDATE
    }


def _loaded_update_warnings(updates: list[Snapshot], loaded: dict[str, str]) -> list[ui.Notice]:
    """Say that ``updates`` are measured against a loaded update, the project their file names as baseline."""
    if not updates:
        return []
    files = sorted({loaded[snapshot.source] for snapshot in updates})
    named = ", ".join(map(ui.md_text, files))
    return [
        ui.Notice(
            f"{counted(len(updates), 'update')} compared to an uncertain baseline, a loaded update.",
            f"{_which_updates(updates)}: the project named as baseline is loaded as an update ({named}), which is "
            "used in the state it was exported in.",
        )
    ]


def _undecided(updates: list[Snapshot], kinds: dict[str, str]) -> list[Snapshot]:
    """Return those of ``updates`` whose candidate baselines differ, none being chosen yet."""
    waiting = _undecided_files()
    return [snapshot for snapshot in updates if kinds[snapshot.source] == KIND_NONE and snapshot.source in waiting]


def _undecided_files() -> set[str]:
    """Return the files of the updates the resolution leaves undecided, looked up once per data set and baseline.

    The sidebar asks on every run, and each look-up lists the folder.
    """
    cache = session_cache("_undecided_files", data_identity())
    if "files" not in cache:
        cache["files"] = {snapshot.source for snapshot in st.session_state["store"] if is_undecided(snapshot)}
    return cache["files"]


def _earlier_updates_warnings(store: SnapshotStore) -> list[ui.Notice]:
    """Say, outside the per-file mode, what the earlier updates rest on (``_resolution_warnings``).

    The latest is measured on what was picked for it, "None" included: a choice, not an undecided update.
    """
    earlier = [snapshot for snapshot in store if snapshot.source != store.latest.source]
    return _resolution_warnings(earlier, _kinds(store))


def _file_baseline_warnings(store: SnapshotStore) -> list[ui.Notice]:
    """Say, in the per-file mode, what the export gave (``_resolution_warnings``).

    The updates with no baseline in their file, in two notices: those the fallback serves, those left with none
    (a separate file or a loaded update serves the latest alone, ADR-0039). Then a series that mixes sources.
    """
    kinds = _kinds(store)
    found = _resolution_warnings(list(store), kinds)
    undecided = _undecided(list(store), kinds)
    for kind in (KIND_FALLBACK, KIND_NONE):
        snapshots = [update for update in store if kinds[update.source] == kind and update not in undecided]
        if snapshots:
            found.append(_unusable_baseline_warning(snapshots, kind))
    groups: dict[str, list[Snapshot]] = {}
    for snapshot in store:
        groups.setdefault(KIND_TEXT[kinds[snapshot.source]], []).append(snapshot)
    if len(groups) > 1:
        parts = [f"{len(snapshots)} on {kind} ({_dates_or_file(snapshots)})" for kind, snapshots in groups.items()]
        found.append(ui.Notice("Updates compared to different baselines: trends mix plans.", "; ".join(parts) + "."))
    return found


def _unusable_baseline_warning(snapshots: list[Snapshot], kind: str) -> ui.Notice:
    """Say what applies to ``snapshots``, whose files give no baseline: the fallback (``kind``) or nothing.

    With why each reason a pointer is not used, and the updates it concerns.
    """
    reasons: dict[str, list[Snapshot]] = {}
    for snapshot in snapshots:
        if snapshot.file_baseline.note:
            reasons.setdefault(snapshot.file_baseline.text, []).append(snapshot)
    lines = [f"{_which_updates(snapshots)}: no P6 Project Baseline in the file that can be read."]
    lines += [f"{_which_updates(named)}: {ui.md_text(reason)}. Not used." for reason, named in reasons.items()]
    instead = "baseline checks not computed"
    if kind == KIND_FALLBACK:
        instead = "another one is used"
        lines.append(f"Used instead: {ui.md_text(st.session_state['bl_fallback'])}.")
    subject = counted(len(snapshots), "update")
    return ui.Notice(f"{subject} with no baseline in the file: {instead}.", "  \n".join(lines))


def _updates_without_a_baseline(store: SnapshotStore) -> list[Snapshot]:
    """Return the updates ``_absent_baseline_help`` looks at.

    Those measured against none, or against the fallback; all of them on planned dates, which are no
    baseline. A probable baseline is one (said by ``_resolution_warnings``): counting it as missing told a
    user with 6 exact and 14 probable baselines that 14 were missing. The undecided updates are left out: they
    have their own warning, and the window offers their candidates. Outside the per-file mode the latest has
    neither (``_earlier_updates_warnings``): it is counted as any other.
    """
    if st.session_state.get("baseline") == BL_PLANNED:
        return list(store)
    without = [
        snapshot for snapshot in store if kind_of(baseline_for(snapshot, link=False)) in (KIND_FALLBACK, KIND_NONE)
    ]
    waiting = _undecided_files()
    if st.session_state.get("baseline") != BL_EACH:
        waiting = waiting - {store.latest.source}
    return [snapshot for snapshot in without if snapshot.source not in waiting]


def _absent_baseline(proj_id: str, snapshots: list[Snapshot], codes: dict[str, str]) -> str:
    """Return the baseline ``proj_id`` by its code of ``codes``, and how many updates name it, with their dates."""
    name = ui.md_text(codes.get(proj_id, "a project no loaded file holds (its code is unknown)"))
    without_flag = sum(uses_project_baseline(snapshot) is None for snapshot in snapshots)
    flag = f", {counted(without_flag, 'update')} without use_project_baseline_flag" if without_flag else ""
    return f"{name}, named by {counted(len(snapshots), 'update')} ({_date_span(snapshots)}{flag})"


def _absent_baseline_help(store: SnapshotStore) -> list[ui.Notice]:
    """Say which updates name a P6 Project Baseline (sum_base_proj_id) their file does not hold.

    The updates whose earned value uses it (use_project_baseline_flag not N): the baseline named by its
    code when any loaded file holds that project, why it is needed, and what to load. Counts and dates
    only, no file name (a long series of long names made the line unreadable). No P6 steps: restoring or
    converting a baseline changes the project. Which file names which: Debug, block 5.
    """
    absent = absent_project_baselines(_updates_without_a_baseline(store))
    if not absent:
        return []
    codes = project_codes(store)
    updates = sum(len(snapshots) for snapshots in absent.values())

    shown = sorted(absent.items(), key=lambda item: -len(item[1]))[:ABSENT_BASELINES_SHOWN]
    named = "; ".join(_absent_baseline(proj_id, snapshots, codes) for proj_id, snapshots in shown)
    if len(absent) > ABSENT_BASELINES_SHOWN:
        named += f"; {len(absent) - ABSENT_BASELINES_SHOWN} more"
    return [
        ui.Notice(
            f"No baseline in {counted(updates, 'update')} of {len(store)}: add the P6 XML export of the baselines.",
            "P6 writes no baseline in an XER: export them (Export > Primavera P6 XML, Baselines to Export) and put the "
            "file next to the updates. Without them: no planned value, BEI, Late Activities and Missed tasks. "
            f"Missing: {named}. Which file names which: the Baseline window.",
        )
    ]


def _primary_baseline_notice(store: SnapshotStore) -> list[ui.Notice]:
    """Say that updates measure earned value against each user's primary baseline in P6.

    P6 Project Details > Settings, "Baseline for earned value calculation": the project baseline or your
    primary baseline (Oracle P6 Professional help). A primary baseline is a user's choice the file does not
    carry, so xerscope reads the project baseline and says so rather than guess. The flag read
    (use_project_baseline_flag = N for the primary baseline) is unverified (``uses_project_baseline``).
    """
    primary = sum(uses_project_baseline(snapshot) is False for snapshot in store)
    if not primary:
        return []
    verb = "uses" if primary == 1 else "use"
    subject = counted(primary, "update")
    return [
        ui.Notice(
            f"{subject} {verb} a user's primary baseline in P6: xerscope reads the project baseline.",
            "Each user picks a primary baseline in P6 and the file does not carry it: earned value can differ from "
            "what that user reads.",
        )
    ]


def _other_baseline_warning(store: SnapshotStore, choice: str, baseline) -> list[ui.Notice]:
    """Say what differs with a separate baseline file or a loaded update in force.

    For the latest update, picked or as the fallback, when its project is not the Project Baseline that update
    names.
    """
    if choice not in (BL_EACH, BL_PLANNED, BL_NONE):  # the separate file or a loaded update
        separate, updates, kind = baseline, [store.latest], choice
    elif choice == BL_EACH and st.session_state.get("bl_fallback") not in (None, BL_PLANNED, BL_NONE):
        separate = st.session_state.get("fallback")
        # the other updates found their own baseline
        updates = [snapshot for snapshot in store if kind_of(baseline_for(snapshot, link=False)) == KIND_FALLBACK]
        kind = st.session_state.get("bl_fallback", "")
    else:
        return []
    if not isinstance(separate, Baseline):
        return []
    others = _other_plans(other_project_baselines(separate.snapshot, updates), separate.snapshot.project_id)
    if not others:
        return []
    codes = project_codes([*store, separate.snapshot])
    loaded = separate.snapshot
    named = "; ".join(
        f"{ui.md_text(codes.get(proj_id, 'a project no loaded file holds'))} ({counted(len(snapshots), 'update')})"
        for proj_id, snapshots in sorted(others.items(), key=lambda item: -len(item[1]))
    )
    what = "separate baseline file" if kind == BL_FILE else "baseline (a loaded update)"
    return [
        ui.Notice(
            "The baseline picked is not the one the updates name: figures will differ from P6's.",
            f"The {what} is {ui.md_text(loaded.project_code)}, status date {ui.fmt_date(loaded.data_date)}, but the "
            f"updates name another P6 Project Baseline: {named}. Planned value, BEI and late tasks follow the one "
            "picked. Ask for the export of the project they name. (Compared by P6's internal project id, which holds "
            "within one P6 database only.)",
        )
    ]


def _other_plans(others: dict[str, list[Snapshot]], picked_id: str) -> dict[str, list[Snapshot]]:
    """Return ``others`` without the baselines that the export in use holds as copies of the picked one.

    P6 gives each copy of a baseline its own id; no figure moves from one copy to another.
    """
    export = export_contents()
    if export is None or picked_id not in export.baseline_ids:
        return others
    return {
        proj_id: snapshots
        for proj_id, snapshots in others.items()
        if proj_id not in export.baseline_ids or not export.same_content(proj_id, picked_id)
    }


def _unopened_server_file() -> list[ui.Notice]:
    """Say that the file XERSCOPE_BASELINE names cannot be opened; nothing otherwise."""
    error = server_file_error()
    sentence = "The baseline file XERSCOPE_BASELINE names cannot be opened."
    return [ui.Notice(sentence, ui.md_text(error), "error")] if error else []


ABSENT_BASELINES_SHOWN = 3  # baselines named in the sidebar line; the rest counted


MATCH_WARN_BELOW = 0.9  # share of the update's activities the baseline must find


def _drop_the_choice(default: str | None) -> None:
    """Put ``default`` in place of a choice no longer offered; without one the window asks again, the pages wait."""
    had_a_choice = st.session_state.get("bl_choice") is not None
    st.session_state["bl_choice"] = default
    if had_a_choice and default is None:
        st.session_state.update({BASELINE_ASKED: False, BASELINE_SET: False})


def _only_export(exports: list[str], env_path: str) -> str:
    """Return the folder's only P6 XML export; "" with none, several, or a file the server names (XERSCOPE_BASELINE).

    An XER of the baselines subfolder is a baseline the user picks, not an export to look in.
    """
    xml = [name for name in exports if is_xml_name(name)]
    return xml[0] if len(xml) == 1 and not env_path else ""


def apply_baseline_choice(store: SnapshotStore) -> None:
    """Apply the window's baseline choice: the sidebar line names it, the warnings follow it."""
    sidebar = st.sidebar
    line = sidebar.container()
    ui.notices(_unopened_server_file(), sidebar)  # before the choice: the window offers the file
    env_path = os.environ.get("XERSCOPE_BASELINE", "")
    # the window's values, checked against this store: a choice that names a file no longer loaded
    # goes back to the default
    exports = folder_baseline_names()
    if st.session_state.get("bl_folder_file") not in ["", *exports]:  # never picked, or no longer in the folder
        st.session_state["bl_folder_file"] = _only_export(exports, env_path)
    options, default = baseline_options(store, env_path, exports)
    if st.session_state.get("bl_choice") not in options:
        _drop_the_choice(default)
    if st.session_state.get("ev_basis") not in EV_BASES:
        st.session_state["ev_basis"] = DEFAULT_EV_BASIS
    if st.session_state.get("bl_fallback") not in fallback_choices(store, exports):
        st.session_state["bl_fallback"] = BL_NONE
    if not isinstance(st.session_state.get("guid_link"), bool):
        st.session_state["guid_link"] = False
    choice, basis = st.session_state["bl_choice"], st.session_state["ev_basis"]
    st.session_state["baseline_digest"] = None  # set again when the choice is a baseline file
    st.session_state["fallback"] = None
    st.session_state[BASELINE_FILES] = baseline_files_tag(st.session_state)
    _baseline_line(line, choice, options)
    if not st.session_state.get(BASELINE_SET):
        st.session_state["baseline"] = None  # no file read for it, no warning: the pages wait (require_store)
        return
    baseline: Baseline | None | str = baseline_from_choice(sidebar, store, choice, basis, env_path, exports)
    st.session_state["baseline"] = baseline
    if baseline == BL_EACH:
        apply_fallback_choice(sidebar, store, basis, exports)
    files = [*separate_items(st.session_state), *(st.session_state.get("items") or [])]
    keep_baselines(store, partial(baseline_for, link=False), files)
    messages = _export_errors(store, choice)
    if isinstance(baseline, Baseline):
        messages += _describe_baseline(sidebar, store, baseline)
    if baseline == BL_EACH:
        messages += _file_baseline_warnings(store)
    elif baseline != BL_PLANNED:
        messages += _earlier_updates_warnings(store)
    messages += _absent_baseline_help(store)
    messages += _primary_baseline_notice(store)
    messages += _other_baseline_warning(store, choice, baseline)
    messages += _renumbered_notice(sidebar, store)
    ui.notices(messages, sidebar)


def _baseline_line(line, choice: str | None, options: list[str]) -> None:
    """Show the sidebar's Baseline line: the choice in force; it opens the window on its Baseline section.

    Its help names the fallback only when ``options`` (the baselines offered) hold the per-file mode it belongs to.
    """
    fallback = " and the fallback" if BL_EACH in options else ""
    line.button(
        f"Baseline · {ui.label_text(baseline_short_name(choice))}",
        key="baseline_button",
        help=f"Open to change the baseline{',' if fallback else ' and'} the earned value basis{fallback}.",
        type="tertiary",
        width="stretch",
        shortcut="B",
        on_click=open_window,
        args=("baseline",),
    )


def _renumbered_notice(sidebar, store: SnapshotStore) -> list[ui.Notice]:
    """Say which tasks of the updates carry a baseline task's GUID under a new Activity ID.

    A warning while they count as deleted and new, a caption once the option links them, nothing when
    there are none. A baseline read from a P6 XML export gets no line: the XML reader writes its GUID
    blank (``xer/pmxml/``, the XML and the XER encode it differently), so no task can be told renumbered
    against it, and nothing is said rather than a renumbering invented.
    """
    found = _renumbered_counts(store)
    if not found:
        return []
    tasks = counted(sum(found.values()), "task")
    files = ui.md_text(", ".join(f"{name} ({count})" for name, count in found.items()))
    if st.session_state.get("guid_link"):
        sidebar.caption(f"{tasks} renumbered since the baseline, matched by GUID.", help=f"Per update: {files}.")
        return []
    return [
        ui.Notice(
            f"{tasks} renumbered since the baseline: tick Link renumbered tasks by GUID in the Baseline window.",
            f"Same task in P6, another Task ID. Until linked, each counts as deleted and new: {files}.",
        )
    ]


def _renumbered_counts(store: SnapshotStore) -> dict[str, int]:
    """Return the renumbered tasks per update (file -> count), counted once per data set and baseline.

    The sidebar draws the notice on every rerun of every page, and the GUID match reads every update. Held as
    the baselines are (``session_cache``): the baseline modules do not read the pages' memo.
    """
    cache = session_cache("_renumbered", data_identity())
    if "counts" not in cache:
        cache["counts"] = _renumbered_per_update(store)
    return cache["counts"]


def _renumbered_per_update(store: SnapshotStore) -> dict[str, int]:
    """Return the tasks of each update that carry a baseline task's GUID under another Activity ID (file -> count)."""
    found = {}
    for snapshot in store:
        baseline = baseline_for(snapshot, link=False)
        if baseline is None or baseline.snapshot is snapshot:
            continue
        count = len(renumbered_by_guid(baseline.snapshot, snapshot))
        if count:
            found[snapshot.source] = count
    return found
