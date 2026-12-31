"""Which updates of a series name which Project Baseline (``PROJECT.sum_base_proj_id``)."""

from __future__ import annotations

from ....xer import Snapshot


def uses_project_baseline(snapshot: Snapshot) -> bool | None:
    """Return PROJECT.use_project_baseline_flag of the analysed project: True (Y), False (N), None without.

    Read as the Project Details > Settings choice of the baseline earned value uses: the project
    baseline (Y) or each user's primary baseline (N). This reading is unverified.
    """
    projects = snapshot.file_projects.set_index("proj_id")
    if snapshot.project_id not in projects.index:
        return None
    flag = str(projects.loc[snapshot.project_id, "use_project_baseline_flag"]).strip().upper()
    return {"Y": True, "N": False}.get(flag)


def project_codes(snapshots) -> dict[str, str]:
    """Return proj_id -> proj_short_name over the PROJECT rows of every file given.

    A baseline one file names but does not hold may be held, with its code, by another file of the series.
    """
    codes: dict[str, str] = {}
    for snapshot in snapshots:
        for proj_id, code in _coded_projects(snapshot):
            codes.setdefault(proj_id, code)
    return codes


def absent_project_baselines(snapshots) -> dict[str, list[Snapshot]]:
    """Return Project Baseline proj_id -> the updates that name it without holding it in their own file.

    Updates whose earned value does not use the project baseline (flag N) are left out.
    """
    absent: dict[str, list[Snapshot]] = {}
    for snapshot in snapshots:
        pointer = snapshot.file_baseline.proj_id
        if not pointer or not _can_use_project_baseline(snapshot):
            continue
        if pointer not in set(snapshot.file_projects["proj_id"]):
            absent.setdefault(pointer, []).append(snapshot)
    return absent


def other_project_baselines(baseline: Snapshot, snapshots) -> dict[str, list[Snapshot]]:
    """Return Project Baseline proj_id -> the updates that name a project other than ``baseline``'s.

    ``baseline`` is the project read from a separate baseline file. Updates that name none, or whose
    earned value does not use the project baseline (flag N), are left out. proj_ids compare within one
    P6 database only.
    """
    others: dict[str, list[Snapshot]] = {}
    for snapshot in snapshots:
        pointer = snapshot.file_baseline.proj_id
        if pointer and pointer != baseline.project_id and _can_use_project_baseline(snapshot):
            others.setdefault(pointer, []).append(snapshot)
    return others


def _can_use_project_baseline(snapshot: Snapshot) -> bool:
    """Tell whether earned value may use the project baseline: the flag is Y, or the file does not say."""
    return uses_project_baseline(snapshot) is not False


def _coded_projects(snapshot: Snapshot) -> list[tuple[str, str]]:
    """Return (proj_id, proj_short_name) of each project of the file that has a code."""
    projects = snapshot.file_projects
    pairs = zip(projects["proj_id"], projects["proj_short_name"], strict=True)
    return [(str(proj_id), str(code)) for proj_id, code in pairs if code and str(code).strip()]
