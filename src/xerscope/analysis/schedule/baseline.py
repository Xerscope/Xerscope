"""Baseline: the reference plan every weekly snapshot is measured against.

Normally a designated XER (the contract baseline, exported from P6), matched to each
snapshot by Activity ID. ``Baseline.planned`` instead uses the planned dates stored in
the snapshot itself (target_*), for files that carry no separate baseline.

Two sets of baseline dates, as in P6:

- ``bl_start`` / ``bl_finish``: P6's "BL Project Start / Finish", what variances and the schedule
  checks compare against: the planned dates of the baseline's activities with "Budgeted values with
  planned dates", their current Start / Finish with the two "current dates" options (``EV_BASES``);
- ``bl_cost``: the budgeted cost of the activity (P6 "Budget At Completion" cost fields, Pro 26
  glossary): Σ ``TASKRSRC.target_cost`` of its assignments, every resource type, plus
  Σ ``PROJCOST.target_cost`` of its expenses. ``Baseline.assignment_costs`` keeps the assignments
  one by one with their dates, for the per-assignment planned value cost;
- ``ev_start`` / ``ev_finish`` / ``ev_labor_hr``: what earned value spreads, set by P6's
  Admin Preferences > Earned Value > "When calculating earned value from a baseline use"
  (``EV_BASES``; P6 Professional 24 help, "Earned Value tab - Admin Preferences dialog box", the same text
  in the version 26 help, G57535-07). Default: budgeted values with planned dates, P6's out-of-the-box setting.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Collection
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

from ...xer import Snapshot, XerError, load_snapshot
from ...xer.model import to_number

EV_COLS = ["ev_start", "ev_finish", "ev_labor_hr"]  # what earned value spreads; no schedule check reads them
ASSIGNMENT_COST_COLS = ["task_code", "cost", "start", "finish", "clndr_id", "curve", "labor", "labor_hr"]
EV_BASES = {
    "budgeted_planned": "Budgeted values with planned dates",
    "budgeted_current": "Budgeted values with current dates",
    "at_completion_current": "At Completion values with current dates",
}
DEFAULT_EV_BASIS = "budgeted_planned"
# What makes two baselines one plan (``is_same_plan``). The name, the calendar's id and the duration of a task may
# differ between two copies of a plan without a date, an hour or a cost of it moving.
PLAN_DATES = ["bl_start", "bl_finish", "ev_start", "ev_finish"]
PLAN_AMOUNTS = ["bl_labor_hr", "ev_labor_hr", "bl_cost"]
# How the baseline of an update relates to it (``Baseline.kind``), as the app chose it. Shown with every
# result; "none" stands for no baseline. Only "in file" and "exact" are what P6 measured against.
KIND_IN_FILE = "in file"  # the P6 Project Baseline held by the update's own file
KIND_EXACT = "exact"  # the baseline the update names, read from the P6 XML export
KIND_PROBABLE = "probable"  # a copy of the same generation, or the loaded update the pointer names
KIND_CHOSEN = "chosen"  # one of the candidates of an undecided update, chosen in the window
KIND_FALLBACK = "fallback"  # the window's "When a file has no baseline"
KIND_PLANNED = "planned"  # the planned dates (target_*) of the update itself
KIND_PICKED = "picked"  # picked in the window for the latest update: a separate file or a loaded update
KIND_NONE = "none"
KIND_TEXT = {  # how the app and the reports name each kind
    KIND_IN_FILE: "the baseline of its file",
    KIND_EXACT: "the baseline it names, from the export",
    KIND_PROBABLE: "an uncertain baseline",
    KIND_CHOSEN: "a baseline chosen in the window",
    KIND_FALLBACK: "the fallback",
    KIND_PLANNED: "its planned dates",
    KIND_PICKED: "the baseline picked for it",
    KIND_NONE: "no baseline",
}


def _baseline_dates(activities: pd.DataFrame, ev_basis: str) -> tuple[pd.Series, pd.Series]:
    """Start and finish of each activity of a separate baseline, as P6 shows them in "BL Project Start /
    Finish": its planned dates (target_*) on the planned basis, else its current Start / Finish. An
    activity without planned dates keeps its current dates. Sources: Nasui and Winter, "When is a
    Baseline Not a Baseline?" (2020); P. Harris, "Oracle Primavera P6 Planned Date Issues" (2022); Oracle
    P6 EPPM help 88388 "Updating Baselines" (docs/standards.md, P6 Check Schedule)."""
    if ev_basis not in EV_BASES:
        raise ValueError(f"ev_basis must be one of {sorted(EV_BASES)}")
    if ev_basis != "budgeted_planned":
        return activities["start"], activities["finish"]
    start = activities["target_start_date"].combine_first(activities["start"])
    finish = activities["target_end_date"].combine_first(activities["finish"])
    return start, finish


def _frame(activities: pd.DataFrame, start: pd.Series, finish: pd.Series, ev_basis: str) -> pd.DataFrame:
    """``start`` / ``finish``: the baseline dates (bl_*). The EV dates are the planned dates (target_*) on
    the planned basis, else the activity's current Start / Finish (``activities`` ``start`` / ``finish``:
    actual, else remaining, else early)."""
    if ev_basis not in EV_BASES:
        raise ValueError(f"ev_basis must be one of {sorted(EV_BASES)}")
    planned = ev_basis == "budgeted_planned"
    # an activity without planned dates (some exporters) falls back to its baseline dates
    ev_start = activities["target_start_date"].combine_first(start) if planned else activities["start"]
    ev_finish = activities["target_end_date"].combine_first(finish) if planned else activities["finish"]
    at_completion = activities["labor_actual_hr"].fillna(0.0) + activities["labor_remaining_hr"].fillna(0.0)
    frame = pd.DataFrame(
        {
            "bl_start": start.values,
            "bl_finish": finish.values,
            "bl_labor_hr": activities["labor_budget_hr"].values,
            "bl_duration_hr": activities["target_drtn_hr_cnt"].values,
            "bl_clndr_id": activities["clndr_id"].values,
            "bl_hours_per_day": activities["hours_per_day"].values,  # of that calendar, in the baseline file
            "bl_name": activities["task_name"].values,
            "ev_start": ev_start.values,
            "ev_finish": ev_finish.values,
            "ev_labor_hr": (
                at_completion if ev_basis == "at_completion_current" else activities["labor_budget_hr"]
            ).values,
        },
        index=pd.Index(activities["task_code"], name="task_code"),
    )
    return frame[~frame.index.duplicated()]


def _with_costs(snapshot: Snapshot, frame: pd.DataFrame, current_dates: bool) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``frame`` with ``bl_cost``, and the assignments of its activities with their cost and dates.

    Assignment dates follow the activity dates of the EV basis: planned dates (target_*) on
    the planned basis, else actual, then remaining, then target; a blank date takes the activity's.
    The calendar is the resource's, else the activity's. ``curve``: the assignment names a
    resource curve (``curv_id``), which is not modelled. ``labor`` / ``labor_hr``: the assignment is
    labour (labour resource or role, as ``xer.model._labor_hours``) and its ``target_qty``.
    """
    assignments = snapshot.assignments
    assignments = assignments[assignments["task_code"].isin(frame.index)]
    if assignments.empty:
        costs = pd.DataFrame(columns=ASSIGNMENT_COST_COLS)
    else:
        start, finish = assignments["target_start_date"], assignments["target_end_date"]
        if current_dates:
            start = assignments["act_start_date"].combine_first(assignments["restart_date"]).combine_first(start)
            finish = assignments["act_end_date"].combine_first(assignments["reend_date"]).combine_first(finish)
        own_calendar = assignments["rsrc_clndr_id"].where(assignments["rsrc_clndr_id"] != "")
        costs = pd.DataFrame(
            {
                "task_code": assignments["task_code"].values,
                "cost": assignments["target_cost"].fillna(0.0).values,
                "start": start.combine_first(assignments["task_code"].map(frame["ev_start"])).values,
                "finish": finish.combine_first(assignments["task_code"].map(frame["ev_finish"])).values,
                "clndr_id": own_calendar.combine_first(assignments["task_code"].map(frame["bl_clndr_id"])).values,
                "curve": (assignments["curv_id"].fillna("").astype(str).str.strip() != "").values,
                "labor": assignments["rsrc_type"].isin(("RT_Labor", "role", "")).values,
                "labor_hr": assignments["target_qty"].fillna(0.0).values,
            }
        )
    total = costs.groupby("task_code")["cost"].sum()
    expenses = snapshot.expenses
    if "target_cost" in expenses.columns:
        codes = expenses["task_id"].map(snapshot.tasks.drop_duplicates("task_id").set_index("task_id")["task_code"])
        total = total.add(to_number(expenses["target_cost"]).groupby(codes.values).sum(), fill_value=0.0)
    frame = frame.assign(bl_cost=total.reindex(frame.index).fillna(0.0))
    return frame, costs


@dataclass
class Baseline:
    frame: pd.DataFrame  # index task_code, columns bl_* and ev_* (above)
    label: str
    snapshot: Snapshot  # source file, for its calendars (PV spreading)
    ev_basis: str = DEFAULT_EV_BASIS
    is_planned: bool = False  # the planned dates (target_*) of the snapshot itself, no baseline file
    source: str = ""  # where it comes from, when the app chose it for an update (shown with every result)
    kind: str = ""  # how it relates to the update (KIND_*), set by the app; "" when built outside it
    found_by: str = ""  # what found it: a baseline_resolution constant, or the window's choice
    assignment_costs: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=ASSIGNMENT_COST_COLS))

    @classmethod
    def from_snapshot(cls, baseline_snapshot: Snapshot, ev_basis: str = DEFAULT_EV_BASIS) -> Baseline:
        activities = baseline_snapshot.activities
        start, finish = _baseline_dates(activities, ev_basis)
        frame = _frame(activities, start, finish, ev_basis)
        frame, costs = _with_costs(baseline_snapshot, frame, current_dates=ev_basis != "budgeted_planned")
        return cls(frame, f"BL {baseline_snapshot.label}", baseline_snapshot, ev_basis, assignment_costs=costs)

    @classmethod
    def planned(cls, snapshot: Snapshot, ev_basis: str = DEFAULT_EV_BASIS) -> Baseline:
        activities = snapshot.activities
        frame = _frame(activities, activities["target_start_date"], activities["target_end_date"], ev_basis)
        frame, costs = _with_costs(snapshot, frame, current_dates=ev_basis != "budgeted_planned")
        return cls(
            frame, f"planned dates (target_*) of {snapshot.label}", snapshot, ev_basis, is_planned=True,
            assignment_costs=costs,
        )  # fmt: skip

    @property
    def bac_hours(self) -> float:
        """Budget at completion, labour hours, on the EV basis."""
        return float(self.frame["ev_labor_hr"].sum())

    def unbaselined(self, snapshot: Snapshot) -> list[str]:
        """Activity IDs of ``snapshot`` this baseline does not hold, sorted: matched by Activity ID as
        P6 matches an activity to its baseline (``relinked`` first when renumbered tasks are linked by
        GUID). They earn nothing (``ev_point``) and have no baseline date. DECM 06A501a counts more:
        also the tasks the baseline holds without a start or finish."""
        return sorted(set(snapshot.activities["task_code"]).difference(self.frame.index))


def baseline_in_file(
    snapshot: Snapshot, data: bytes, ev_basis: str = DEFAULT_EV_BASIS, parse: Callable[..., Snapshot] = load_snapshot
) -> Baseline | None:
    """The P6 Project Baseline the file of ``snapshot`` holds (``Snapshot.file_baseline``, sum_base_proj_id)
    as a Baseline; None when the file names none that can be used or that project cannot be read.
    ``data``: the file's bytes. ``parse``: called as ``load_snapshot(data, name=, project_id=)``, for a
    caller that caches the parsed files."""
    pointer = snapshot.file_baseline
    if not pointer.usable:
        return None
    try:
        held = parse(data, name=snapshot.source, project_id=pointer.proj_id)
    except XerError:
        return None
    updated = pointer.updated[:10] or "not recorded"
    name = baseline_name(held, pointer.code)
    label = f"{pointer.code} (P6 Project Baseline in {snapshot.source})"
    source = f"P6 Project Baseline in the file ({pointer.code}, last update {updated})"
    if name:
        label = f"{name} ({pointer.code}, P6 Project Baseline in {snapshot.source})"
        source = f"P6 Project Baseline in the file ({name}, {pointer.code}, last update {updated})"
    return replace(Baseline.from_snapshot(held, ev_basis), label=label, source=source)


def baseline_name(held: Snapshot, code: str) -> str:
    """The baseline's name as P6's Maintain Baselines shows it, or "" when the file holds none apart from its ID.

    P6 names a baseline after the project it copies ("<project name> - B1"), and the name can be changed;
    in the file it is the project node of the baseline project (PROJWBS.wbs_name where "Project Node" is Y),
    which ``Snapshot.project_name`` reads, falling back on the Project ID when the file has no such node.
    """
    if held.project_name and held.project_name != code:
        return held.project_name
    return ""


def named_with_id(held: Snapshot) -> str:
    """The baseline project ``held`` as Maintain Baselines names it: "name (Project ID)", or its Project ID alone."""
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
    """When P6's Update Baseline last changed the baseline project, None when the file does not say.

    PROJECT.last_baseline_update_date of the baseline's own project ("Last Update Date", XER data map v23),
    written by the XML reader from BaselineProject.LastBaselineUpdateDate. A baseline updated after an
    update's status date may no longer be the plan that update was measured against (Oracle P6 help,
    Update a baseline: "the module stores the date on which the baseline was last updated").
    """
    projects = baseline.snapshot.file_projects.set_index("proj_id")
    if baseline.snapshot.project_id not in projects.index:
        return None
    stored = str(projects.loc[baseline.snapshot.project_id, "last_baseline_update_date"]).strip()
    when = pd.to_datetime(stored, format="%Y-%m-%d %H:%M", errors="coerce") if stored else pd.NaT
    return None if pd.isna(when) else when


def uses_project_baseline(snapshot: Snapshot) -> bool | None:
    """PROJECT.use_project_baseline_flag of the analysed project: True (Y), False (N), None when
    blank or absent. Read as the Project Details > Settings choice of the baseline earned value uses:
    the project baseline (Y) or each user's primary baseline (N); this reading is unverified."""
    projects = snapshot.file_projects.set_index("proj_id")
    if snapshot.project_id not in projects.index:
        return None
    flag = str(projects.loc[snapshot.project_id, "use_project_baseline_flag"]).strip().upper()
    return {"Y": True, "N": False}.get(flag)


def project_codes(snapshots) -> dict[str, str]:
    """proj_id -> proj_short_name over the PROJECT rows of every file given: a baseline one file
    names but does not hold may be held, with its code, by another file of the series."""
    codes: dict[str, str] = {}
    for snapshot in snapshots:
        for proj_id, code in zip(
            snapshot.file_projects["proj_id"], snapshot.file_projects["proj_short_name"], strict=True
        ):
            if code and str(code).strip():
                codes.setdefault(str(proj_id), str(code))
    return codes


def absent_project_baselines(snapshots) -> dict[str, list[Snapshot]]:
    """Project Baseline proj_id -> the updates that name it (sum_base_proj_id) without holding it in
    their own file, leaving out the updates whose earned value does not use it (flag N)."""
    absent: dict[str, list[Snapshot]] = {}
    for snapshot in snapshots:
        pointer = snapshot.file_baseline.proj_id
        if not pointer or uses_project_baseline(snapshot) is False:
            continue
        if pointer not in set(snapshot.file_projects["proj_id"]):
            absent.setdefault(pointer, []).append(snapshot)
    return absent


def other_project_baselines(baseline: Snapshot, snapshots) -> dict[str, list[Snapshot]]:
    """Project Baseline proj_id -> the updates that name a project other than ``baseline``'s, the
    project read from a separate baseline file; updates whose earned value does not use the project
    baseline (flag N), or that name none, are left out. proj_ids compare within one P6 database only."""
    others: dict[str, list[Snapshot]] = {}
    for snapshot in snapshots:
        pointer = snapshot.file_baseline.proj_id
        if pointer and pointer != baseline.project_id and uses_project_baseline(snapshot) is not False:
            others.setdefault(pointer, []).append(snapshot)
    return others


# Left out of ``content_digest``: the ids a P6 database gives anew to each copy of a project. An
# activity is known by its Activity ID (task_code), its place in the WBS by the codes below the project.
COPY_COLUMNS = ["task_id", "proj_id", "wbs_id", "taskrsrc_id"]
FIELD_SEPARATOR = "\x1f"  # between the fields of a row in the text digested: the ASCII unit separator


def content_digest(snapshot: Snapshot) -> str:
    """sha256 of what the analyses read from a baseline project: its status date, every field of its
    activities and of their assignments, its expenses, and the working time of each calendar they name
    in place of the calendar's id. Two copies of one baseline, which P6 stores under different ids,
    have the same digest; any other difference in those tables gives another one."""

    def working_time(clndr_id: str) -> str:
        calendar = snapshot.calendar(clndr_id)
        return repr((calendar.name, calendar.hours_per_day, calendar.week, sorted(calendar.exceptions.items())))

    def text_of(table: pd.DataFrame, calendar_column: str) -> str:
        """The rows of ``table`` as text, in an order that does not depend on the copy read."""
        rows = table.drop(columns=[column for column in COPY_COLUMNS if column in table.columns]).map(str)
        if calendar_column in rows.columns:
            named = rows[calendar_column] != ""
            rows.loc[named, calendar_column] = rows.loc[named, calendar_column].map(working_time)
        rows = rows.sort_values(list(rows.columns))
        lines = [FIELD_SEPARATOR.join(row) for row in rows.itertuples(index=False, name=None)]
        return "\n".join([FIELD_SEPARATOR.join(rows.columns), *lines])

    task_codes = snapshot.tasks.drop_duplicates("task_id").set_index("task_id")["task_code"]
    expenses = snapshot.expenses.assign(task_code=snapshot.expenses["task_id"].map(task_codes))
    parts = [
        str(snapshot.data_date),
        text_of(snapshot.activities, "clndr_id"),
        text_of(snapshot.assignments, "rsrc_clndr_id"),
        text_of(expenses.drop(columns=[column for column in ("cost_item_id",) if column in expenses.columns]), ""),
    ]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


RENUMBERED_COLUMNS = ["old_code", "new_code"]


def renumbered(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """Tasks of ``new`` that carry the GUID (``TASK.guid``) of a task of ``old`` under another Activity
    ID, the old ID no longer in ``new`` and the new one not in ``old``. P6 links an activity to its
    baseline by Activity ID and renumbers the baseline with it when "Renumber Selected Activities in
    Baselines" is ticked (P6 Professional 24/25, Renumber Activity IDs); unticked, the renumbered
    activities are "disconnected from the baselines and are treated as new activities". A GUID that is
    blank, or held by several tasks of one file, is left out."""

    def by_guid(snapshot: Snapshot) -> pd.DataFrame:
        tasks = snapshot.activities
        if "guid" not in tasks:
            return pd.DataFrame(columns=["task_code", "guid"])
        tasks = tasks.loc[tasks["guid"].fillna("").astype(str).str.strip() != "", ["task_code", "guid"]]
        return tasks[~tasks["guid"].duplicated(keep=False)]

    pairs = by_guid(old).merge(by_guid(new), on="guid", suffixes=("_old", "_new"))
    pairs = pairs[
        (pairs["task_code_old"] != pairs["task_code_new"])
        & ~pairs["task_code_old"].isin(new.activities["task_code"])
        & ~pairs["task_code_new"].isin(old.activities["task_code"])
    ]
    pairs = pairs.rename(columns={"task_code_old": "old_code", "task_code_new": "new_code"})
    return pairs[RENUMBERED_COLUMNS].sort_values("old_code").reset_index(drop=True)


def is_same_plan(one: Baseline | None, other: Baseline | None) -> bool:
    """Tell whether two baselines ask for the same thing: the same tasks, dates, hours and costs.

    Whatever the P6 id of each: the weekly copy of a project carries its baseline under another one. Hours and
    costs are compared as numbers, to the hundredth: 40 and 40.0 are one budget. A task moved to another calendar
    between the same dates is not seen.
    """
    if one is None or other is None:
        return False
    first, second = one.frame.sort_index(), other.frame.sort_index()
    if not first[PLAN_DATES].equals(second[PLAN_DATES]):  # the tasks too: they are the index
        return False
    amounts, other_amounts = (frame[PLAN_AMOUNTS].to_numpy(dtype=float) for frame in (first, second))
    return np.allclose(amounts, other_amounts, rtol=0, atol=0.005, equal_nan=True)


def restricted(baseline: Baseline, task_codes: Collection[str]) -> Baseline:
    """``baseline`` with only the tasks ``task_codes`` names: its frame, their assignment costs and the
    tasks of its own file, which the checks that count the baseline's tasks read (BEI of P6
    Professional). What a part of the project (the tasks of an activity code) is measured against."""
    costs, tasks = baseline.assignment_costs, baseline.snapshot.tasks
    return replace(
        baseline,
        frame=baseline.frame[baseline.frame.index.isin(task_codes)],
        assignment_costs=costs[costs["task_code"].isin(task_codes)],
        snapshot=replace(baseline.snapshot, tasks=tasks[tasks["task_code"].isin(task_codes)]),
    )


def held_by_both(
    first: Baseline, first_codes: Collection[str], second: Baseline, second_codes: Collection[str]
) -> tuple[Baseline, Baseline]:
    """Two readings of one baseline (``relinked``, same rows), each with only the tasks ``first_codes`` holds under
    its ID in ``first`` and ``second_codes`` under its ID in ``second``: what both ends of a week are measured on."""
    is_held = first.frame.index.isin(first_codes) & second.frame.index.isin(second_codes)
    return restricted(first, first.frame.index[is_held]), restricted(second, second.frame.index[is_held])


def relinked(baseline: Baseline, snapshot: Snapshot) -> Baseline:
    """``baseline`` with each task ``snapshot`` renumbered (``renumbered``) under its new Activity ID, as
    P6 has it when the renumbering was carried to the baseline: its frame, its assignment costs and the
    tasks of its own file, which the checks that count the baseline's tasks read (P6-13, the BEI due in
    the baseline); ``baseline`` itself when none is."""
    pairs = renumbered(baseline.snapshot, snapshot)
    if pairs.empty:
        return baseline
    mapping = dict(zip(pairs["old_code"], pairs["new_code"], strict=True))
    costs, tasks = baseline.assignment_costs, baseline.snapshot.tasks
    return replace(
        baseline,
        frame=baseline.frame.rename(index=mapping),
        assignment_costs=costs.assign(task_code=costs["task_code"].replace(mapping)),
        snapshot=replace(baseline.snapshot, tasks=tasks.assign(task_code=tasks["task_code"].replace(mapping))),
    )
