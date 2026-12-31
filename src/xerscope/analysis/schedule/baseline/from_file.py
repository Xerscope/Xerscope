"""The P6 Project Baseline held by the update's own file, and how a baseline is named and dated."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pandas as pd

from ....xer import Snapshot, XerError, load_snapshot
from .activity_rows import DEFAULT_EV_BASIS
from .plan import Baseline


def baseline_in_file(
    snapshot: Snapshot, data: bytes, ev_basis: str = DEFAULT_EV_BASIS, parse: Callable[..., Snapshot] = load_snapshot
) -> Baseline | None:
    """Return the P6 Project Baseline (sum_base_proj_id) that the file of ``snapshot`` holds, else None.

    None when the file names none that can be used or that project cannot be read. ``data``: the file's
    bytes. ``parse``: called as ``load_snapshot(data, name=, project_id=)``, for a caller that caches the
    parsed files.
    """
    pointer = snapshot.file_baseline
    if not pointer.usable:
        return None
    try:
        held = parse(data, name=snapshot.source, project_id=pointer.proj_id)
    except XerError:
        return None
    updated = pointer.updated[:10] or "not recorded"
    name = baseline_name(held, pointer.code)
    if name:
        label = f"{name} ({pointer.code}, P6 Project Baseline in {snapshot.source})"
        source = f"P6 Project Baseline in the file ({name}, {pointer.code}, last update {updated})"
    else:
        label = f"{pointer.code} (P6 Project Baseline in {snapshot.source})"
        source = f"P6 Project Baseline in the file ({pointer.code}, last update {updated})"
    return replace(Baseline.from_snapshot(held, ev_basis), label=label, source=source)


def baseline_name(held: Snapshot, code: str) -> str:
    """Return the baseline's name as P6's Maintain Baselines shows it; "" when the file has none but its ID.

    P6 names a baseline after the project it copies ("<project name> - B1"), and the name can be changed.
    In the file it is the project node of the baseline project (PROJWBS.wbs_name where "Project Node" is
    Y), which ``Snapshot.project_name`` reads, falling back on the Project ID when the file has no such node.
    """
    if held.project_name and held.project_name != code:
        return held.project_name
    return ""


def named_with_id(held: Snapshot) -> str:
    """Return the baseline project as Maintain Baselines names it: "name (Project ID)", or its Project ID alone."""
    code = held.project_code
    name = baseline_name(held, code)
    return f"{name} ({code})" if name else code


def measured_against(baseline: Baseline) -> str:
    """Return the short name of what a result is measured against: "name (Project ID) · kind", or "planned dates".

    The kind (``KIND_*``) is set by the app; a baseline built outside it (the command line) has none.
    """
    if baseline.is_planned:
        return "planned dates"
    named = named_with_id(baseline.snapshot)
    return f"{named} · {baseline.kind}" if baseline.kind else named


def last_updated(baseline: Baseline) -> pd.Timestamp | None:
    """Return when P6's Update Baseline last changed the baseline project; None when the file does not say.

    A baseline updated after an update's status date may no longer be the plan that update was measured
    against. Field and source: docs/formulas.md, "3. Earned value".
    """
    projects = baseline.snapshot.file_projects.set_index("proj_id")
    if baseline.snapshot.project_id not in projects.index:
        return None
    stored = str(projects.loc[baseline.snapshot.project_id, "last_baseline_update_date"]).strip()
    when = pd.to_datetime(stored, format="%Y-%m-%d %H:%M", errors="coerce") if stored else pd.NaT
    return None if pd.isna(when) else when
