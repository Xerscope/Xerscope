"""What every page draws around its content: header, context banner, baseline warnings, pickers."""

from __future__ import annotations

import os
from uuid import uuid4

import pandas as pd
import streamlit as st

from xerscope.analysis import Baseline, Standard, discover_standards
from xerscope.analysis.quality.task_selection import TaskSelection
from xerscope.analysis.schedule.baseline import DEFAULT_EV_BASIS, KIND_CHOSEN, KIND_IN_FILE, KIND_PROBABLE, last_updated
from xerscope.analysis.schedule.wbs import ROOT
from xerscope.app.base import ui
from xerscope.app.base.session import (
    BASELINE_SET,
    BL_EACH,
    BL_FILE,
    COMPARE_BL,
    COMPARE_FIRST,
    COMPARE_NONE,
    COMPARE_PREV,
    EV_BASIS_LABEL,
    GANTT_ORIGIN,
    PAGE_SHOWN,
    SNAP_CHOICE,
    TRACE_ASKED,
    counted,
    data_locked,
)
from xerscope.app.baseline.baseline_export import is_undecided
from xerscope.app.baseline.baseline_warnings import MATCH_WARN_BELOW
from xerscope.app.baseline.baseline_window import banner_kind
from xerscope.app.baseline.baselines import baseline_for, baseline_for_checks, kind_of
from xerscope.app.baseline.window_draft import open_window
from xerscope.app.files.loading import (
    LoadJob,
    files_and_projects_label,
)
from xerscope.app.page.downloads import (
    costs_shown,
)
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot

# The rule a page reads its baseline by, as the banner names it, and why (its help). Every page reads the
# update shown against its own baseline: the one its file holds, else the one the Baseline window gives it.
RULE_WINDOW = "the window's choice"
RULE_CHECKS = "assigned in this update"
BASELINE_RULES = {
    RULE_WINDOW: "the page reads the baseline the Baseline window gives this update.",
    RULE_CHECKS: (
        "the page reads the baseline assigned in this update, as P6 Check Schedule and the DCMA 14-Point "
        "Assessment define their items, and as P6 computes its Planned Value."
    ),
}


def checks_rule(baseline: Baseline | None) -> str:
    """Return the rule a page reads ``baseline`` by (``baseline_for_checks``, ``baseline_for``).

    The one assigned in the update when its file holds it, else the window's choice.
    """
    return RULE_CHECKS if kind_of(baseline) == KIND_IN_FILE else RULE_WINDOW


def context_banner(store: SnapshotStore, snapshot: Snapshot, baseline: Baseline | None, rule: str) -> None:
    """Show one line under a page title.

    What the page is computed from (projects read, data date of the update shown, ``baseline``, the one
    the page reads, with ``rule``, the ``BASELINE_RULES`` key that picked it, EV basis, costs, files); the
    baseline's source in full and why the rule applies in the help. Pressing it opens the Files and
    baseline window.
    """
    codes = list(dict.fromkeys(update.project_code for update in store))
    projects = " + ".join(ui.md_text(code) for code in codes[:3]) + (f" +{len(codes) - 3}" if len(codes) > 3 else "")
    kind = banner_kind(baseline)
    basis = EV_BASIS_LABEL[st.session_state.get("ev_basis", DEFAULT_EV_BASIS)]
    costs = "on" if costs_shown() else "off"
    label = (
        f"{projects} · status date {ui.fmt_date(snapshot.data_date)} · BL {ui.md_text(kind)} ({ui.md_text(rule)}) · "
        f"EV {basis.lower().replace(' · ', ', ')} · costs {costs} · {files_and_projects_label(store)}"
    )
    used = ui.md_text(baseline.source or baseline.label) if baseline is not None else ui.md_text(kind)
    details = [
        f"Project(s) read: {', '.join(ui.md_text(code) for code in codes)}",
        f"Status date of the update shown: {ui.fmt_date(snapshot.data_date)} ({ui.md_text(snapshot.source)})",
        f"Baseline used for {ui.stamp(snapshot.data_date)}: {used}",
        f"Baseline rule: {rule} — {BASELINE_RULES[rule]}",
        f"Earned value basis: {basis}",
        f"Costs: {costs} (sidebar)",
        "Open to change the files, the project read from each file and the baseline.",
    ]
    st.button(
        label,
        key="context_banner",
        help="  \n".join(details),
        type="tertiary",
        width="stretch",
        on_click=open_window,
        args=("files",),
    )
    if baseline is not None and baseline.kind in (KIND_PROBABLE, KIND_CHOSEN):
        ui.notices([_uncertain_baseline(baseline.kind, used)])


def _uncertain_baseline(kind: str, used: str) -> ui.Notice:
    """Say that an update is measured against a baseline its file does not name; ``used``: which one, and why."""
    if kind == KIND_CHOSEN:
        return ui.Notice("Baseline chosen by hand: not the one this update names.", f"Baseline used: {used}.", "info")
    return ui.Notice("Uncertain baseline: check it in the Baseline window.", f"Baseline used: {used}.")


def page_header(
    title: str,
    store: SnapshotStore,
    snapshot: Snapshot | None = None,
    lead: str = "",
    baseline: Baseline | None = None,
    rule: str = RULE_WINDOW,
) -> None:
    """Show the page title, the context banner for ``snapshot`` (default: the latest update), then an optional lead.

    ``baseline`` and ``rule``: what the page reads and the ``BASELINE_RULES`` key that picked it; a page
    that passes none reads the window's choice.
    """
    shown = snapshot or store.latest
    if baseline is None:
        baseline = baseline_for(shown)
    st.title(title)
    context_banner(store, shown, baseline, rule)
    if lead:
        st.caption(lead)


def _what_to_do(snapshot: Snapshot) -> str:
    """Return what measures an update of the per-file mode that has no baseline, for the page's note."""
    if is_undecided(snapshot):
        return "pick one of its candidates in the Baseline window"
    if st.session_state.get("bl_fallback") == BL_FILE:
        return "add the P6 XML export of the baselines"
    return "pick what replaces it in the Baseline window"


def _why_no_baseline(snapshot: Snapshot, name: str) -> list[ui.Notice]:
    """Return why an update has no baseline, and what gives it one; nothing when "None" is the choice for all."""
    choice = st.session_state.get("baseline")
    if choice == BL_EACH:
        why = f"{name}: {ui.md_text(snapshot.file_baseline.text)}."
        if not is_undecided(snapshot):
            why += " The window asks: 'When a file has no baseline'."
        return [ui.Notice(f"This update has no baseline: {_what_to_do(snapshot)}.", why, "info")]
    if not isinstance(choice, Baseline):
        return []
    named = snapshot.file_baseline
    why = (
        f"{name}: the baseline picked in the window applies to the latest update only. An earlier one is read "
        "against the baseline picked when it was the latest, else the one its file names."
    )
    sentence = "This update names no baseline in P6, and none was picked for it."
    if named.proj_id in set(snapshot.file_projects["proj_id"]):
        sentence = "The baseline this update names in P6 cannot be used."
        why += f" Not used: {ui.md_text(named.note)}."
    elif named.proj_id:
        sentence = "This update's own baseline is missing: add the P6 XML export of the baselines."
    return [ui.Notice(sentence, why, "info")]


def baseline_warnings(snapshot: Snapshot, baseline: Baseline | None) -> None:
    """Show, under a page header, what is wrong with the baseline an update is measured against."""
    name = ui.md_text(snapshot.source)
    if baseline is None:
        ui.notices(_why_no_baseline(snapshot, name))
        return
    ui.notices(baseline_mismatches(snapshot, baseline))


def matched_tasks(snapshot: Snapshot, baseline: Baseline) -> tuple[int, int]:
    """Return the tasks of the update the baseline finds, and the tasks of the update."""
    total = len(set(snapshot.activities["task_code"]))
    return total - len(baseline.unbaselined(snapshot)), total


def partial_share(snapshot: Snapshot, baseline: Baseline) -> str:
    """Return the share of the update's tasks the baseline finds as "25 %" below ``MATCH_WARN_BELOW``, else ""."""
    matched, total = matched_tasks(snapshot, baseline)
    if not total or matched / total >= MATCH_WARN_BELOW:
        return ""
    return f"{100 * matched / total:.0f} %"


def baseline_mismatches(snapshot: Snapshot, baseline: Baseline) -> list[ui.Notice]:
    """Return what makes the figures read on ``baseline`` wrong for the update: its date, the tasks it misses."""
    name = ui.md_text(snapshot.source)
    messages = _date_warnings(name, snapshot, baseline)
    share = partial_share(snapshot, baseline)
    if share:
        matched, total = matched_tasks(snapshot, baseline)
        messages.append(
            ui.Notice(
                f"Only {share} of tasks are in the baseline: late tasks, BEI and EV are partial.",
                f"{name}: the baseline finds {matched} of {total} tasks of the update. The others "
                f"count as not baselined. Said below "
                f"{MATCH_WARN_BELOW:.0%}.",
            )
        )
    return messages


def _date_warnings(name: str, snapshot: Snapshot, baseline: Baseline) -> list[ui.Notice]:
    """Say when the baseline is dated after the update: its status date, or P6's last Update Baseline."""
    if snapshot.data_date is None:
        return []
    found = []
    update_date = ui.fmt_date(snapshot.data_date)
    baseline_date = baseline.snapshot.data_date
    if baseline_date is not None and baseline_date > snapshot.data_date:
        found.append(
            ui.Notice(
                "Baseline dated after this update: figures not comparable.",
                f"{name}: the baseline's status date ({ui.fmt_date(baseline_date)}) is after the update's "
                f"({update_date}): that plan did not exist yet.",
            )
        )
    updated = last_updated(baseline)
    if updated is not None and updated > snapshot.data_date:
        found.append(
            ui.Notice(
                "Baseline modified in P6 after this update: its figures may have moved.",
                f"{name}: the baseline was updated in P6 on {ui.fmt_date(updated)}, after the update's status date "
                f"({update_date}). It may not be the plan this update was measured against.",
            )
        )
    return found


def standards() -> dict[str, Standard]:
    """Return the built-in standards, files in XERSCOPE_STANDARDS and any uploaded this session."""
    extra_folder = os.environ.get("XERSCOPE_STANDARDS", "")
    found, errors = discover_standards(*([extra_folder] if extra_folder else []))
    found.update(st.session_state.get("uploaded_standards", {}))
    st.session_state["standard_errors"] = errors
    return found


def _page_title() -> str:
    """Return the title of the page being drawn (st.navigation's), "" when Streamlit's registry does not give it.

    An internal API, so a change of Streamlit only drops the title of the empty state.
    """
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        ctx = get_script_run_ctx()
        return ctx.pages_manager.get_pages()[ctx.page_script_hash]["page_name"]
    except (ImportError, AttributeError, KeyError):
        return ""


FIRST_SCREEN = (
    "Load your weekly XER exports from the sidebar's Files line (upload or folder path).\n\n"
    "No files yet? Generate a demo set with `uv run xerscope sample --out data/sample`, "
    "then upload the .xer files of `data/sample` there."
)
# the Files window of a locked server draws no upload and no folder field
FIRST_SCREEN_LOCKED = "Load the weekly XER exports of the server's data folder from the sidebar's Files line."


def _first_screen() -> str:
    """Return what the pages say while nothing is read."""
    return FIRST_SCREEN_LOCKED if data_locked() else FIRST_SCREEN


def require_store() -> SnapshotStore:
    """Return the series read, or show the empty state.

    The page's title, so the viewer knows where they are, and what to do, then the page stops.
    """
    store = st.session_state.get("store")
    job: LoadJob | None = st.session_state.get("_load_job")
    if store is None and job is not None:
        sentence = f"Reading {counted(len(job.items), 'update')}… Progress in the sidebar."
        ui.notices([ui.Notice(sentence, "The page draws once every file is read.", "info")])
        st.stop()
    if store is not None and not st.session_state.get(BASELINE_SET):
        title = _page_title()
        if title:
            st.title(title)
        sentence = f"{files_and_projects_label(store)} read. Choose the baseline, then Done."
        why = "The sidebar's Baseline line opens the window again. The pages are computed once, against that baseline."
        ui.notices([ui.Notice(sentence, why, "info")])
        st.stop()
    if store is None:
        title = _page_title()
        if title:
            st.title(title)
        ui.show_read_errors(st)
        st.info(_first_screen())
        st.stop()
    return store


def _follow_snapshot(key: str) -> None:
    st.session_state[SNAP_CHOICE] = st.session_state[key]


def snapshot_picker(store: SnapshotStore, label: str = "Snapshot", key: str = "snap") -> Snapshot:
    """Return the update a page works on.

    One choice for the whole session (``SNAP_CHOICE``): picked on Schedule health, the Gantt opens on the
    same update; the latest update until one is picked.
    """
    labels = store.labels
    wanted = st.session_state.get(SNAP_CHOICE)
    st.session_state[key] = wanted if wanted in labels else labels[-1]
    choice = st.selectbox(
        label,
        labels,
        key=key,
        on_change=_follow_snapshot,
        args=(key,),
        help="The weekly update the page works on; one choice for the session, every page opens on it. "
        "Use it to read an earlier week; the latest update is picked until you choose.",
    )
    return store.by_label(choice)


def go_to(page: str, **state) -> None:
    """Open another page with ``state`` written to the session first.

    The page's widgets read it (``views/gantt.py``, ``gantt_task=...``). Pages are named by their path
    under app/.
    """
    st.session_state.update(state)
    st.switch_page(f"views/{page}.py")


def keep_picks(*keys: str) -> None:
    """Name the widgets of the page shown to set again when the Gantt leads back to it.

    Streamlit forgets the widgets of a page left.
    """
    st.session_state[PAGE_SHOWN]["keys"] = keys


def _leave_for_gantt(snapshot: Snapshot | None, **state) -> None:
    """Open the Gantt, on ``snapshot``'s update when given, with the page left and its picks to come back to."""
    if snapshot is not None:
        state[SNAP_CHOICE] = snapshot.label
    left = st.session_state[PAGE_SHOWN]
    picks = {key: st.session_state[key] for key in left["keys"] if key in st.session_state}
    go_to("gantt", **state, **{GANTT_ORIGIN: {"page": left["page"], "title": left["title"], "picks": picks}})


def open_in_gantt(task_code: str, snapshot: Snapshot | None = None) -> None:
    """Open the Gantt on ``task_code`` (its card and history under the chart), the whole project in view, no filter.

    Passed to ``ui.table(open_task=...)``.
    """
    _leave_for_gantt(snapshot, gantt_task=task_code, gantt_node=ROOT, gantt_focus=None)


def open_in_trace_logic(task_code: str, snapshot: Snapshot | None = None) -> None:
    """Open the Gantt on ``task_code``, as ``open_in_gantt``, with Trace Logic open on it over the page.

    The request has a number of its own: the component opens once for it (viz/logic_graph.js).
    """
    st.session_state[TRACE_ASKED] = (task_code, uuid4().hex)
    open_in_gantt(task_code, snapshot)


def show_in_gantt(selection: TaskSelection, snapshot: Snapshot | None = None) -> None:
    """Open the Gantt on the tasks of ``selection`` alone, its sequence highlighted."""
    _leave_for_gantt(snapshot, gantt_task=None, gantt_node=ROOT, gantt_focus=selection)


def compare_picker(store: SnapshotStore, current: Snapshot, key: str = "cmp") -> tuple[pd.DataFrame | None, str]:
    """Return the activities (task_code, start, finish, …) to outline the current bars against."""
    options = [COMPARE_PREV, COMPARE_BL, COMPARE_FIRST, COMPARE_NONE] + [
        label for label in store.labels if label != current.label
    ]
    choice = st.selectbox(
        "Compare with",
        options,
        key=key,
        help="The dates to outline behind each Gantt bar: previous update, baseline, first update, another "
        "update or none. Use it to read slippage as the bar leaving its outline.",
    )
    if choice == COMPARE_NONE:
        return None, ""
    if choice == COMPARE_PREV:
        previous = store.previous(current)
        return (previous.activities if previous is not None else None), "previous update"
    if choice == COMPARE_BL:
        baseline = baseline_for_checks(current)  # the Gantt's baseline: the one assigned in the update
        if baseline is None:
            return None, ""
        activities = baseline.frame.rename(columns={"bl_start": "start", "bl_finish": "finish"}).reset_index()
        return activities, "baseline"
    if choice == COMPARE_FIRST:
        return (store.first.activities if store.first is not current else None), "first snapshot"
    chosen = store.by_label(choice)
    return chosen.activities, ui.stamp(chosen.data_date)
