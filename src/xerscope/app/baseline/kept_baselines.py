"""The baseline each update is measured against, kept with its contents once chosen.

The updates are a chain: each is true from its status date to the next one's, and so is the baseline it was measured
against. The one of an update, picked in the window or found in the export, stays its own once a newer update is read,
whatever becomes of the file it came from; the newer update is asked its own. An update keeps one of each sort, the one
picked and the one found: the mode that reads one does not lose the other. Kept for the session.
"""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from dataclasses import dataclass, replace

import streamlit as st

from xerscope.analysis.schedule.baseline import (
    KIND_CHOSEN,
    KIND_EXACT,
    KIND_FALLBACK,
    KIND_PICKED,
    KIND_PROBABLE,
    Baseline,
)
from xerscope.app.base.session import BL_PLANNED, cached_pmxml_index, content_sha256
from xerscope.store import SnapshotStore
from xerscope.xer import RawXer, Snapshot, is_pmxml, read_pmxml_baseline
from xerscope.xer.pmxml import DiskFile

KEPT_BASELINES = "bl_kept"  # (update_key, is_picked) -> KeptBaseline
KEPT_FOR = "bl_kept_for"  # the updates and the choice the baselines were last kept for
CHOICE_KEYS = ("bl_choice", "bl_folder_file", "bl_file_project", "bl_fallback", "bl_undecided")
# the one a file holds itself is read again with it; planned dates are the update's own
KINDS_KEPT = (KIND_PICKED, KIND_FALLBACK, KIND_EXACT, KIND_PROBABLE, KIND_CHOSEN)
UpdateKey = tuple[str, str]


@dataclass(frozen=True)
class KeptBaseline:
    """The baseline of an update, with what it was read from.

    ``contents``: an XER, or the tables of the one baseline read from a P6 XML export. ``file_digest``: of the file
    when it was chosen; the file of a folder can change after.
    """

    baseline: Baseline
    file_name: str
    contents: bytes | RawXer
    file_digest: str

    def tag(self) -> tuple[str, str, str, str]:
        """Return what tells this baseline from another: its file, the contents, the project read, how it was found."""
        return self.file_name, self.file_digest, str(self.baseline.snapshot.project_id), self.baseline.kind


def update_key(snapshot: Snapshot) -> UpdateKey:
    """Return what tells an update from another: its project's code and its status date, one update per date.

    Exported again, corrected or under another name, it is the same update: it keeps its baseline. P6's project id
    is not read, as each weekly copy of a project has its own.
    """
    return snapshot.project_code, str(snapshot.data_date or snapshot.source)


def keep_baselines(store: SnapshotStore, baseline_of: Callable[[Snapshot], Baseline | None], files: list) -> None:
    """Keep the baseline each update of ``store`` is measured against, once per choice made in the window.

    Kept as soon as it is chosen, contents included: the export of next week takes the name of this week's, and a
    week already closed is not written again. An earlier update keeps those it has. The latest is chosen for: those
    kept for it before are forgotten, unless their file merely left the folder: that is no choice of the user.
    ``files``: the (name, contents) at hand, the separate baseline file and the updates.
    """
    state = st.session_state
    choice = tuple(repr(state.get(key)) for key in CHOICE_KEYS)
    chosen_for = (tuple(update_key(snapshot) for snapshot in store), choice)
    if state.get(KEPT_FOR) == chosen_for:
        return
    kept = state.setdefault(KEPT_BASELINES, {})
    for is_picked in (True, False):
        key = update_key(store.latest), is_picked
        held = kept.get(key)
        if held is not None and (KEPT_FOR not in state or held.file_name in dict(files)):
            del kept[key]
    for snapshot in store:
        baseline = baseline_of(snapshot)
        if baseline is not None and baseline.kind in KINDS_KEPT and baseline.found_by != BL_PLANNED:
            _keep(kept, update_key(snapshot), baseline, files)
    state[KEPT_FOR] = chosen_for


def _keep(kept: dict[tuple[UpdateKey, bool], KeptBaseline], key: UpdateKey, baseline: Baseline, files: list) -> None:
    """Keep ``baseline`` for the update ``key`` in place of the one of its sort (picked, found), unless it is that."""
    is_picked = baseline.kind in (KIND_PICKED, KIND_FALLBACK)
    held = kept.get((key, is_picked))
    if held is not None and held.baseline.snapshot is baseline.snapshot:
        return
    contents = dict(reversed(files)).get(baseline.snapshot.source)
    if contents is None:
        return
    if is_picked:
        source = f"{baseline.label}, picked when this update was the latest"
        baseline = replace(baseline, kind=KIND_PICKED, source=source)
    name, digest = baseline.snapshot.source, content_sha256(contents)
    kept[key, is_picked] = KeptBaseline(baseline, name, _own_contents(name, contents, baseline), digest)


def _own_contents(name: str, contents: bytes | DiskFile, baseline: Baseline) -> bytes | RawXer:
    """Return the file of ``baseline``, free of the disk: an XER whole; of a P6 XML export, that baseline's tables."""
    if is_pmxml(contents):
        return read_pmxml_baseline(contents, name, baseline.snapshot.project_id, cached_pmxml_index(name, contents))
    return contents[:]


def choose_again() -> None:
    """Have the next run keep the baselines as if they were chosen for the first time: Done was pressed."""
    st.session_state.pop(KEPT_FOR, None)


def keep_only_loaded(store: SnapshotStore | None) -> None:
    """Forget the baselines kept for updates ``store`` no longer holds, contents included; all of them without one.

    As the files parsed (``loading``): what the reader takes out of the series leaves the session's memory.
    """
    kept = st.session_state.get(KEPT_BASELINES, {})
    loaded = {update_key(snapshot) for snapshot in store or ()}
    for key in [key for key in kept if key[0] not in loaded]:
        del kept[key]


def forget_chosen(sources: set[str]) -> None:
    """Forget the candidate kept for each update file of ``sources``: the window now holds another choice for it."""
    kept = st.session_state.get(KEPT_BASELINES, {})
    for snapshot in st.session_state.get("store") or ():
        key = update_key(snapshot), False  # the one found
        held = kept.get(key)
        if snapshot.source in sources and held is not None and held.baseline.kind == KIND_CHOSEN:
            del kept[key]


def kept_baseline(snapshot: Snapshot, ev_basis: str, is_picked: bool) -> Baseline | None:
    """Return the baseline kept for ``snapshot``, the one picked or the one found, on ``ev_basis``; None when none."""
    held = st.session_state.get(KEPT_BASELINES, {}).get((update_key(snapshot), is_picked))
    if held is None:
        return None
    baseline = held.baseline
    if baseline.ev_basis == ev_basis:
        return baseline
    rebuilt = Baseline.from_snapshot(baseline.snapshot, ev_basis)
    return replace(rebuilt, kind=baseline.kind, found_by=baseline.found_by, source=baseline.source)


def kept_in_use(session: MutableMapping) -> list[KeptBaseline]:
    """Return the baselines kept for the updates loaded before the latest, in their order."""
    return [kept for _, kept in kept_by_update(session)]


def kept_by_update(session: MutableMapping) -> list[tuple[Snapshot, KeptBaseline]]:
    """Return each update loaded before the latest with each baseline kept for it."""
    kept = session.get(KEPT_BASELINES) or {}
    store = session.get("store")
    if not kept or store is None:
        return []
    earlier = [store[index] for index in range(len(store) - 1)]
    keys = [(snapshot, (update_key(snapshot), is_picked)) for snapshot in earlier for is_picked in (True, False)]
    return [(snapshot, kept[key]) for snapshot, key in keys if key in kept]
