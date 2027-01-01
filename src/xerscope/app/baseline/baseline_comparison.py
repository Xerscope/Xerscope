"""The baselines side by side in the Baseline window: what each makes of the latest update, before one is chosen."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import partial

import streamlit as st

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.ev_since_baseline import compared_baselines, comparison_reading
from xerscope.analysis.schedule.baseline import relinked
from xerscope.app.base import ui
from xerscope.app.base.session import BASELINE_SCOPE, cached_pmxml_index, content_sha256, parsed_snapshot, session_cache
from xerscope.app.baseline.baseline_file import drafted_baseline_file
from xerscope.app.baseline.baselines import baseline_held_by_file, data_identity
from xerscope.app.baseline.kept_baselines import kept_by_update
from xerscope.app.baseline.window_draft import WindowDraft
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot, XerError, is_pmxml

PlansRead = Iterator[tuple[str, tuple, Callable[[], Snapshot]]]  # each plan: its name, what tells it apart, its reading


def comparison_fields(draft: WindowDraft, store: SnapshotStore, folder_files: list[str]) -> None:
    """Show the latest update measured on each baseline at hand; on demand, as each one is then read."""
    is_compared = st.toggle(
        "Compare the baselines before choosing",
        key=ui.fresh_key(BASELINE_SCOPE, "bl_compare"),
        help="Measures the latest update against each earlier update, the baseline its own file holds and the separate "
        "file picked here (each baseline of a P6 XML export), on the earned value basis picked here. It chooses "
        "nothing. An export of several baselines takes longer.",
    )
    if not is_compared:
        return
    baselines = _baselines_at_hand(draft, store, folder_files)
    if not baselines:
        st.caption("Nothing to compare: no earlier update, no baseline in the file, no separate baseline file picked.")
        return
    if draft.baseline["guid_link"]:
        baselines = {name: relinked(baseline, store.latest) for name, baseline in baselines.items()}
    table = compared_baselines(store.latest, baselines)
    named = store.latest.file_baseline.proj_id
    is_named = [bool(named) and baselines[name].snapshot.project_id == named for name in table["baseline"]]
    table.insert(1, "named_in_p6", ["latest update" if yes else "" for yes in is_named])
    reading = comparison_reading(table, store.latest.data_date)
    if reading:
        st.info(ui.md_text(reading), icon=":material/compare_arrows:")
    ui.table(table, key="bl_compared", reading="bl_compared")


def _baselines_at_hand(draft: WindowDraft, store: SnapshotStore, folder_files: list[str]) -> dict[str, Baseline]:
    """Return each baseline at hand by name, on the EV basis drafted; one that cannot be read is told and left out.

    Built once per files loaded and basis: the window runs again at each click.
    """
    basis = draft.baseline["ev_basis"]
    cache = session_cache("_compared_baselines", (*data_identity(baseline=False), basis))
    baselines = {}
    at_hand = [*_plans_loaded(store), *_plans_of_the_file(draft, folder_files)]
    for name, key, read in (*_plans_kept({key for _, key, _ in at_hand}), *at_hand):
        baseline = cache.get(key) or _baseline_read(name, read, basis)
        if baseline is not None:
            baselines[name] = cache[key] = baseline
    return baselines


def _baseline_read(name: str, read: Callable[[], Snapshot], basis: str) -> Baseline | None:
    """Return the plan ``read`` gives as a baseline; None, said under ``name``, when it cannot be read."""
    try:
        return Baseline.from_snapshot(read(), basis)
    except XerError as error:
        st.caption(f"{ui.md_text(name)} is not compared: {ui.md_text(str(error))}")
        return None


def _plans_loaded(store: SnapshotStore) -> PlansRead:
    """Give each update before the latest, under the name the window offers it by, then the latest's own baseline."""
    for label in store.labels[:-1]:
        yield label, ("update", label), partial(store.by_label, label)
    held = baseline_held_by_file(store.latest)
    if held is not None:
        plan = held.snapshot
        yield f"{plan.project_code} ({plan.project_id}) · in the latest file", ("in file",), lambda: plan


def _plans_kept(known: set[tuple]) -> PlansRead:
    """Give the baselines the earlier updates keep, the likeliest for the next one, but those ``known`` holds.

    Under the file and the status date of the last update measured on it.
    """
    last_used = {held.tag()[:3]: (update, held) for update, held in kept_by_update(st.session_state)}
    updates = {update.source for update in st.session_state["store"]}
    for (file, content, project_id), (update, held) in last_used.items():
        is_known = (file, content, project_id) in known or (file, content, None) in known or file in updates
        if not is_known:
            plan = held.baseline.snapshot
            name = f"{plan.project_code} ({project_id}) · used for {ui.fmt_date(update.data_date)}"
            yield name, ("kept", file, content, project_id), partial(_already_read, plan)


def _already_read(plan: Snapshot) -> Snapshot:
    return plan


def _plans_of_the_file(draft: WindowDraft, folder_files: list[str]) -> PlansRead:
    """Give the plans of the separate baseline file drafted: each baseline of a P6 XML export, the project of an XER.

    Without one drafted, those of the only export of the folder; several exports there wait for one to be picked.
    """
    source = drafted_baseline_file(draft.baseline["bl_folder_file"], draft.upload, folder_files)
    exports = [name for name in folder_files if name]
    if source is None and len(exports) > 1:
        st.caption(f"{len(exports)} baseline files in the folder: pick one below to compare its baselines.")
    if source is None and len(exports) == 1:
        source = drafted_baseline_file(exports[0], None, folder_files)
    if source is None:
        return
    file, content = source[0], content_sha256(source[1])
    if not is_pmxml(source[1]):
        project_id = draft.baseline.get("bl_file_project")
        yield f"{file} (separate file)", (file, content, project_id), lambda: _plan_of_an_xer(source, project_id)
        return
    try:
        listed = cached_pmxml_index(*source).baselines
    except XerError as error:
        st.caption(f"{ui.md_text(file)} is not compared: {ui.md_text(str(error))}")
        return
    for held in listed:
        yield (
            f"{held.code} ({held.object_id}) · {held.name}",
            (file, content, held.object_id),
            partial(parsed_snapshot, *source, project_id=held.object_id),
        )


def _plan_of_an_xer(source: tuple, project_id: str | None) -> Snapshot:
    """Return the project ``project_id`` of a separate XER; the file's default when it does not hold that one."""
    name, contents = source
    snapshot = parsed_snapshot(name, contents)
    held = set(snapshot.file_projects["proj_id"].astype(str))
    return parsed_snapshot(name, contents, project_id=project_id) if project_id in held else snapshot
