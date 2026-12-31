"""MPXJ's PrimaveraScheduler as a second CPM engine, and the comparison of both with P6.

What P6's held-out corpus settled against MPXJ is in ``P6_SETTLED``; what no P6 output
settles yet is in ``UNRESOLVED``. xerscope follows P6; MPXJ is a hint.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..xer import build_snapshot, read_xer
from .mpxj_reader import mpxj_call, read_project, start_jvm

# --- second CPM engine: MPXJ's PrimaveraScheduler ----------------------------------------------
#
# MPXJ (16.x) ships a CPM scheduler for P6 projects, written independently of xerscope and
# tuned by its authors against P6 output. It honours a subset of P6's scheduling options;
# a file using another one cannot be compared, and ``mpxj_unsupported`` says why. Known
# self-contradictions of MPXJ are detected by ``mpxj_inconsistent`` so a disagreement is never
# silently blamed on either engine.

CPM_FIELDS = ("es", "ef", "ls", "lf", "tf_hr", "ff_hr")

# Where xerscope and MPXJ were seen to differ (thousands of random networks, see
# tests/test_crosscheck_mpxj.py) and no P6 output is at hand to say which is right. Each
# needs a P6 recalculation of a file that contains it; until then neither engine is
# trusted there, and a comparison that meets one of them is reported, not failed.
UNRESOLVED = {
    "sf_progressed": "SF into progressed work, or from a finished activity: MPXJ's case table differs by "
    "status in ways not derived from a rule",
    "lag_between_finished": "a lag still running on a link between two finished activities under Retained Logic: "
    "xerscope passes none of it back to the late dates; MPXJ takes it back. P6 output rules out the full lag only "
    "(docs/cpm.md)",
    "rsrc_calendar": "resource-dependent activity whose resources work another calendar: MPXJ starts it "
    "on the activity calendar; xerscope takes the bound on the activity calendar, then places each assignment "
    "from there on its resource's calendar (corpus H8-03 A1240)",
    "assignment_lag": "assignment lag on a resource-dependent activity: MPXJ leaves it out of the activity dates",
    # Driving relationships (tests/test_driving.py). P6 does not export its Driving flag and the
    # corpus files leave TASKPRED.aref blank: P6 Professional's Relationships tab settles it, the
    # Driving column of the predecessors of corpus H1-01 A1130.
    "expected_finish_on_remaining_start": "work with an assignment, an expected finish on the opening its "
    "remaining work starts at: MPXJ applies it; xerscope ignores it, on a written account of P6 23.12.1 "
    "measurements whose rows are not published (docs/cpm.md)",
    "driving_held_by_data_date": "a successor whose date no link reaches (the data date or its progress "
    "sets it): MPXJ marks its latest predecessor driving, xerscope none",
}


# Where the two engines differ and P6's output settled it against MPXJ (the P6 23.12 held-out
# corpus, tests/test_p6_heldout.py). xerscope follows P6; a comparison that meets one of these
# reports the difference as MPXJ's. MPXJ stays a hint everywhere else.
P6_SETTLED = {
    "sf_from_started": "SF from a started predecessor into unstarted work: MPXJ binds nothing past the data "
    "date; P6 applies the link from the predecessor's remaining early start (corpus H1-08 A1240)",
    "lag_to_finished_successor": "lag on a link into a finished successor under Retained Logic: MPXJ drops an FS lag "
    "in the backward pass; P6 passes the full FS / FF lag back, the unexpired SS / SF lag, and between two "
    "finished activities not the full lag (corpus H1-08 A1020, A1050; a lag still running there is UNRESOLVED)",
    "driving_alap": "a link into an As Late As Possible activity: MPXJ never marks it driving; P6's own "
    "relationship date (TASKPRED.aref) reaches the successor's early start on all 7 such links of Hotel, as "
    "xerscope reads it (tests/test_driving.py)",
    "expected_finish_edge": "an expected finish before the early start or on work with an FF / SF predecessor: "
    "MPXJ ignores it; P6 sets the remaining duration to zero on work without assignment, or lets a later "
    "FF / SF bound win (corpus H1-02 A1170, H4-10 A1040). On assigned work a date before the remaining "
    "start is ignored by both (docs/cpm.md)",
    # The four below were seen on the network of tests/scale_network.py; each rule is P6's, from
    # docs/cpm.md (Snapping, forward and backward pass tables, rules taken from the corpus).
    "period_edge": "a date on a period edge: a late start from a start bound in non-working time is written at "
    "the previous period end (Fri 17:00), an early finish pushed into non-working time at the next working time; "
    "MPXJ writes the other edge, the same working minute of the activity (corpus H3-02 A1240; Hotel HCSWB3Z2190)",
    "second_constraint": "a constraint in the second slot, Finish On or Before excepted (MPXJ applies that one): "
    "P6 schedules it in both passes, finish on or after the date forward, on or before it backward (Oracle help, "
    "Types of constraints: Finish On 'can delay an activity's early finish or move forward an activity's late "
    "finish'), a mandatory one as a Start On / Finish On; MPXJ ignores it (corpus; P6 probes xf-mandatory Q7-Q10)",
    "constraint_under_way": "work under way: no mandatory date bounds its late dates, and a Start On or Before, "
    "Mandatory Start or Mandatory Finish in either slot drops both constraints from the backward pass; MPXJ "
    "applies them (corpus H3-02 A1050, H28-03, H28-04)",
    "mandatory_before_data_date": "a Mandatory Start or Finish that would put unstarted work before the data date: "
    "P6 never puts early dates there; MPXJ starts the work at the date (corpus)",
    # Shapes the corpus scores as xerscope computes them on every activity that carries one.
    "ff_sf_lag_from_finished": "FF / SF lag from a finished activity: MPXJ counts the lag from the data date "
    "(twice, for FF); P6 lets it expire from the actual dates, as for FS (corpus H1-02 A1030)",
    "finished_into_started": "an FF / SS / SF link from a finished activity into started work: MPXJ dates that "
    "work otherwise than P6 (corpus H13-03 A1070)",
    "lead_from_progressed": "a lead (negative lag) from finished work, or an FS / FF lead from started work: P6's "
    "backward pass drops it, MPXJ differs by status (SS / SF leads from started work, lag from the Early Start, "
    "agree: a lead lays nothing; corpus H1-08 A1190, A1200)",
    "free_float_lead": "free float of an activity with a lead to a successor: P6 measures it to the successor "
    "bound, MPXJ does not (corpus H1-10 A1110)",
    "free_float_mandatory": "free float of an activity with a mandatory constraint: P6 gives unstarted work under "
    "a primary Mandatory Start / Finish 0, MPXJ does not (corpus H19-02 A1170)",
    "edge_on_another_calendar": "an activity linked to one whose date is written on a period edge (period_edge), "
    "on a calendar that works between that edge and the other one (a 10 h day past an 8 h day's 17:00, 7 days "
    "over a weekend): P6 keeps the written instant, MPXJ takes the other edge (corpus H2-11 A1070)",
}
SECOND_SLOT_AGREED = {"", "CS_MEOB"}  # no second constraint, or one MPXJ applies as P6 does
DROPPED_UNDER_WAY = {"CS_MSOB", "CS_MANDSTART", "CS_MANDFIN"}
# the dates of a successor that bound its predecessors through each link type, and the reverse
LATE_BOUND_TYPES = {"ls": ("FS", "SS"), "lf": ("FF", "SF")}
EARLY_BOUND_TYPES = {"es": ("SS", "SF"), "ef": ("FS", "FF")}


def _progressed_link_patterns(links: pd.DataFrame, predecessor_status, successor_status) -> set[str]:
    """Return the keys of P6_SETTLED that a link from finished or started work shows."""
    is_from_finished = predecessor_status == "TK_Complete"
    is_from_started = (predecessor_status == "TK_Active") & links["type"].isin(["FS", "FF"])
    shown_by = {
        "ff_sf_lag_from_finished": links["type"].isin(["FF", "SF"]) & (links["lag_hr"] != 0) & is_from_finished,
        "lead_from_progressed": (links["lag_hr"] < 0) & (is_from_finished | is_from_started),
        "finished_into_started": (links["type"] != "FS") & is_from_finished & (successor_status == "TK_Active"),
    }
    return {key for key, is_shown in shown_by.items() if is_shown.any()}


def settled_patterns(snapshot) -> set[str]:
    """Keys of P6_SETTLED present in ``snapshot``: MPXJ is known to differ from P6 there."""
    tasks = snapshot.by_code
    task_status = tasks["status_code"]
    links = snapshot.relationships
    predecessor_status = links["pred_code"].map(task_status)
    successor_status = links["succ_code"].map(task_status)
    patterns = _progressed_link_patterns(links, predecessor_status, successor_status)
    if ((links["type"] == "SF") & (predecessor_status == "TK_Active") & (successor_status == "TK_NotStart")).any():
        patterns.add("sf_from_started")
    is_retained_logic = snapshot.options.get("progressed", "retained_logic") == "retained_logic"
    if (
        is_retained_logic
        and ((successor_status == "TK_Complete") & (predecessor_status != "TK_Complete") & (links["lag_hr"] != 0)).any()
    ):
        patterns.add("lag_to_finished_successor")
    uses_expected_end = (snapshot.options.get("sched") or {}).get("sched_use_expect_end_flag", "Y") != "N"
    if uses_expected_end and "expect_end_date" in tasks:
        expected_end = tasks["expect_end_date"]
        has_expected_end = (
            expected_end.notna() & (tasks["task_type"] == "TT_Task") & (tasks["status_code"] != "TK_Complete")
        )
        is_ff_sf_successor = tasks.index.isin(links.loc[links["type"].isin(["FF", "SF"]), "succ_code"])
        ends_before_data_date = (expected_end < snapshot.data_date) if snapshot.data_date is not None else False
        if (has_expected_end & (is_ff_sf_successor | ends_before_data_date)).any():
            patterns.add("expected_finish_edge")
    return patterns


def settled_activities(snapshot) -> dict[str, set[str]]:
    """Return the open activities carrying a P6_SETTLED constraint rule, by key.

    Keys: second_constraint, constraint_under_way, mandatory_before_data_date. A difference starts
    there and reaches the successors' early dates and the predecessors' late dates; nothing else is named.
    """
    tasks = snapshot.by_code
    open_tasks = tasks[~tasks["is_complete"]]
    first, second = (open_tasks[column].fillna("").astype(str) for column in ("cstr_type", "cstr_type2"))
    is_under_way = open_tasks["status_code"] == "TK_Active"
    drops = first.isin(DROPPED_UNDER_WAY) | second.isin(DROPPED_UNDER_WAY)
    return {
        "second_constraint": set(open_tasks.index[~second.isin(SECOND_SLOT_AGREED)]),
        "constraint_under_way": set(open_tasks.index[is_under_way & drops]),
        "mandatory_before_data_date": _mandatory_before_data_date(snapshot, open_tasks),
    }


def _mandatory_before_data_date(snapshot, open_tasks: pd.DataFrame) -> set[str]:
    """Return the unstarted tasks a mandatory date would place before the data date.

    A Mandatory Start before the data date, or a Mandatory Finish leaving less working time after the
    data date than the remaining duration.
    """
    if snapshot.data_date is None:
        return set()
    unstarted = open_tasks[(open_tasks["status_code"] == "TK_NotStart") & open_tasks["cstr_date"].notna()]
    found = set(
        unstarted.index[(unstarted["cstr_type"] == "CS_MANDSTART") & (unstarted["cstr_date"] < snapshot.data_date)]
    )
    for code in unstarted.index[unstarted["cstr_type"] == "CS_MANDFIN"]:
        calendar = snapshot.calendar(unstarted.at[code, "clndr_id"])
        room_hr = calendar.work_hours(snapshot.data_date, unstarted.at[code, "cstr_date"])
        if room_hr < float(unstarted.at[code, "remain_drtn_hr_cnt"] or 0):
            found.add(code)
    return found


def edges_written_apart(comparison: pd.DataFrame) -> pd.DataFrame:
    """Return the dates both engines place on the same working minute at different instants.

    P6_SETTLED period_edge: no difference for the activity itself, only for a linked one.
    """
    is_date = comparison["field"].isin(["es", "ef", "ls", "lf"])
    return comparison[is_date & comparison["xs_mpxj_work"] & ~comparison["xs_mpxj"]]


def edge_on_another_calendar(snapshot, comparison: pd.DataFrame) -> set[str]:
    """Return the activities P6_SETTLED edge_on_another_calendar names.

    An activity with a differing value, bound by a linked activity's date written apart
    (``edges_written_apart``: the predecessor of a late date, the successor of an early one), whose own
    calendar works between the two instants.
    """
    differing = set(comparison.loc[~comparison["xs_mpxj_work"], "task_code"])
    found = set()
    for row in edges_written_apart(comparison).itertuples():
        earlier, later = sorted([pd.Timestamp(row.xerscope), pd.Timestamp(row.mpxj)])
        bound = _bound_by(snapshot.relationships, row.task_code, row.field) & differing
        found |= {code for code in bound if _own_calendar(snapshot, code).work_hours(earlier, later) > 0}
    return found


def _own_calendar(snapshot, task_code: str):
    """Return the calendar assigned to the activity."""
    return snapshot.calendar(snapshot.by_code.at[task_code, "clndr_id"])


def expected_finish_on_remaining_start(snapshot) -> set[str]:
    """Return the activities UNRESOLVED expected_finish_on_remaining_start names.

    Open work with an assignment that xerscope schedules as task dependent (a resource-dependent type
    without a driving assignment included), not As Late As Possible by its primary constraint (both
    engines then ignore the date), the option "Use Expected Finish Dates" on, and an expected finish at
    or after the recalculated remaining start with no working time between them.
    """
    from ..analysis.schedule.cpm import schedule

    uses_expected_end = (snapshot.options.get("sched") or {}).get("sched_use_expect_end_flag", "Y") != "N"
    tasks = snapshot.by_code
    if not uses_expected_end or "expect_end_date" not in tasks or snapshot.assignments.empty:
        return set()
    is_assigned = tasks.index.isin(snapshot.assignments["task_code"])
    is_open_task = tasks["task_type"].isin(["TT_Task", "TT_Rsrc"]) & (tasks["status_code"] != "TK_Complete")
    candidates = tasks[is_assigned & is_open_task & tasks["expect_end_date"].notna()]
    candidates = candidates[candidates["cstr_type"] != "CS_ALAP"]
    if candidates.empty:
        return set()
    recalculated = schedule(snapshot).frame
    found = set()
    for code, expected_end in candidates["expect_end_date"].items():
        calendar = snapshot.calendar(candidates.at[code, "clndr_id"])
        start = recalculated.at[code, "remaining_start"]
        if recalculated.at[code, "resource_dependent"]:
            continue
        if expected_end >= start and calendar.work_hours(start, expected_end) == 0:
            found.add(code)
    return found


def _bound_by(links: pd.DataFrame, code: str, field: str) -> set[str]:
    """Return what ``code``'s date ``field`` bounds: predecessors for a late date, successors for an early one."""
    if field in LATE_BOUND_TYPES:
        bound = (links["succ_code"] == code) & links["type"].isin(LATE_BOUND_TYPES[field])
        return set(links.loc[bound, "pred_code"])
    bound = (links["pred_code"] == code) & links["type"].isin(EARLY_BOUND_TYPES[field])
    return set(links.loc[bound, "succ_code"])


def unresolved_patterns(snapshot) -> set[str]:
    """Keys of UNRESOLVED present in ``snapshot`` (network-wide: a difference propagates)."""
    tasks = snapshot.by_code
    task_status = tasks["status_code"]
    links = snapshot.relationships
    predecessor_status = links["pred_code"].map(task_status)
    successor_status = links["succ_code"].map(task_status)
    patterns = set()
    if ((links["type"] == "SF") & ((successor_status != "TK_NotStart") | (predecessor_status == "TK_Complete"))).any():
        patterns.add("sf_progressed")
    assignments = snapshot.assignments
    if not assignments.empty:
        is_resource_dependent = assignments["task_code"].map(tasks["task_type"]).eq("TT_Rsrc")
        resource_dependent = assignments[is_resource_dependent & assignments["driving"].astype(bool)]
        activity_calendar_id = resource_dependent["task_code"].map(tasks["clndr_id"]).astype(str)
        resource_calendar_id = resource_dependent["rsrc_clndr_id"].astype(str)
        if ((resource_calendar_id != "") & (resource_calendar_id != activity_calendar_id)).any():
            patterns.add("rsrc_calendar")
        if (resource_dependent["relag_drtn_hr_cnt"].fillna(0) != 0).any():
            patterns.add("assignment_lag")
    if _has_lag_running_between_finished(snapshot):
        patterns.add("lag_between_finished")
    if expected_finish_on_remaining_start(snapshot):
        patterns.add("expected_finish_on_remaining_start")
    return patterns


def _has_lag_running_between_finished(snapshot) -> bool:
    """Whether a lag between two finished activities still runs at the data date, under Retained Logic.

    This is UNRESOLVED lag_between_finished.
    """
    from ..analysis.schedule.cpm import Options, Recalculation

    links = snapshot.relationships
    finished = set(snapshot.by_code.index[snapshot.by_code["status_code"] == "TK_Complete"])
    is_candidate = links["pred_code"].isin(finished) & links["succ_code"].isin(finished) & (links["lag_hr"] > 0)
    if snapshot.options.get("progressed", "retained_logic") != "retained_logic" or not is_candidate.any():
        return False
    cpm_run = Recalculation(snapshot, {}, Options.from_snapshot(snapshot))
    return any(
        cpm_run.lag_to_take_back(predecessor, link_type, lag_minutes, cpm_run.lag_axis(predecessor, successor)) > 0
        for successor in links.loc[is_candidate, "succ_code"].unique()
        for predecessor, link_type, lag_minutes in cpm_run.preds[successor]
        if predecessor in finished
    )


def excused_row(snapshot, task_code: str, field: str) -> str | None:
    """P6_SETTLED key for a single free float that differs for a known reason, else None."""
    if field != "ff_hr":
        return None
    links = snapshot.relationships
    if ((links["pred_code"] == task_code) & (links["lag_hr"] < 0)).any():
        return "free_float_lead"
    activities = snapshot.activities.set_index("task_code")
    if task_code in activities.index and {
        activities.at[task_code, "cstr_type"],
        activities.at[task_code, "cstr_type2"],
    } & {"CS_MANDSTART", "CS_MANDFIN"}:
        return "free_float_mandatory"
    return None


def mpxj_inconsistent(snapshot, comparison: pd.DataFrame) -> set[str]:
    """Unstarted tasks where MPXJ's dates contradict themselves or the logic.

    Seen in MPXJ 16.10 / master 8c4f646 with constraints: the early finish is not
    recomputed when a Start On / Start On or After / Mandatory Start replaces the start
    (finish before start), the late start is not recomputed under a Start On or Before /
    Mandatory Finish (late start after late finish), and a Start On or After on the same
    day as the logic start moves the start before what the logic allows. Checked here:
    early and late spans equal the remaining duration; FS / SS successors start, FF / SF
    successors finish, no earlier than the relationship allows.
    """
    from ..analysis.schedule.cpm import Options, Recalculation

    cpm_run = Recalculation(snapshot, {}, Options.from_snapshot(snapshot))
    tasks = snapshot.by_code
    mpxj_by_task = comparison.pivot_table(index="task_code", columns="field", values="mpxj", aggfunc="first")
    unstarted_codes = [
        code
        for code in mpxj_by_task.index
        if tasks.at[code, "task_type"] == "TT_Task" and tasks.at[code, "status_code"] == "TK_NotStart"
    ]
    wrong_span_codes = _tasks_with_wrong_span(cpm_run, tasks, mpxj_by_task, unstarted_codes)
    links = _links_between_unstarted(cpm_run, mpxj_by_task, unstarted_codes)
    return wrong_span_codes | _successors_of_violated_links(cpm_run, mpxj_by_task, links)


def _tasks_with_wrong_span(cpm_run, tasks, mpxj_by_task, unstarted_codes) -> set[str]:
    """Tasks whose MPXJ early or late span, in working minutes, is not the remaining duration.

    An activity with an expected finish that applies is left out: that date sets its span.
    """
    wrong_span_codes: set[str] = set()
    for code in unstarted_codes:
        if cpm_run.has_expected_finish(code):
            continue
        axis = cpm_run.cal_ax[code]
        # whole minutes, as TimeAxis.at rounds them: 8.2 h * 60 is 491.99999999999994, not 492
        remaining_minutes = round(float(tasks.at[code, "remain_drtn_hr_cnt"] or 0) * 60)
        early_start, early_finish, late_start, late_finish = (
            pd.Timestamp(mpxj_by_task.at[code, field]) for field in ("es", "ef", "ls", "lf")
        )
        if (
            axis.work(early_finish) - axis.work(early_start) != remaining_minutes
            or axis.work(late_finish) - axis.work(late_start) != remaining_minutes
        ):
            wrong_span_codes.add(code)
    return wrong_span_codes


def _links_between_unstarted(cpm_run, mpxj_by_task, unstarted_codes) -> list[tuple]:
    """(predecessor, successor, link type, lag in minutes) of the links joining two compared unstarted tasks."""
    links = []
    for successor in unstarted_codes:
        links += [
            (predecessor, successor, link_type, lag_minutes)
            for predecessor, link_type, lag_minutes in cpm_run.preds[successor]
            if predecessor in mpxj_by_task.index and predecessor in unstarted_codes
        ]
    return links


def _successors_of_violated_links(cpm_run, mpxj_by_task, links) -> set[str]:
    """Successors whose MPXJ date is earlier than the link and its lag allow.

    A mandatory date places its activity whatever the logic (docs/cpm.md): such a successor is held to
    the data date only, before which no unstarted work can start.
    """
    return {link[1] for link in links if _is_violated(cpm_run, mpxj_by_task, *link)}


def _is_violated(cpm_run, mpxj_by_task, predecessor, successor, link_type, lag_minutes) -> bool:
    """Tell whether MPXJ's date of the successor is earlier than this one link allows."""
    if cpm_run.is_unstarted_under_mandatory(successor):
        return pd.Timestamp(mpxj_by_task.at[successor, "es"]) < cpm_run.data_date
    lag_axis = cpm_run.lag_axis(predecessor, successor)
    from_date = pd.Timestamp(mpxj_by_task.at[predecessor, "ef" if link_type in ("FS", "FF") else "es"])
    to_date = pd.Timestamp(mpxj_by_task.at[successor, "es" if link_type in ("FS", "SS") else "ef"])
    return lag_axis.work(to_date) < lag_axis.work(from_date) + round(lag_minutes)


def mpxj_scheduler_source() -> str:
    """Where the PrimaveraScheduler class was loaded from (the released jar or a newer build)."""
    start_jvm()
    from org.mpxj.cpm import PrimaveraScheduler

    return str(PrimaveraScheduler.class_.getProtectionDomain().getCodeSource().getLocation())


def mpxj_unsupported(snapshot) -> list[str]:
    """Scheduling options of ``snapshot`` that MPXJ's PrimaveraScheduler does not model."""
    options = snapshot.options
    sched_options = options.get("sched", {}) or {}
    reasons = []
    if options.get("progressed") != "retained_logic":
        reasons.append(f"progressed activities scheduled with {options.get('progressed')} (MPXJ: retained logic only)")
    if sched_options.get("sched_lag_early_start_flag", "Y") not in ("Y", ""):
        reasons.append("SS lag from actual start (MPXJ: early start only)")
    if sched_options.get("sched_open_critical_flag", "N") == "Y":
        reasons.append("open ends critical")
    if not sched_options.get("sched_calendar_on_relationship_lag"):
        reasons.append("no lag calendar stated (P6 uses the successor's, MPXJ the predecessor's)")
    if (sched_options.get("sched_outer_depend_type") or "SD_Both") != "SD_Both":
        reasons.append("relationships to other projects ignored")
    assignments, activities = snapshot.assignments, snapshot.activities
    resource_dependent_codes = set(
        activities.loc[(activities["task_type"] == "TT_Rsrc") & ~activities["is_complete"], "task_code"]
    )
    if (
        not assignments.empty
        and (~assignments["driving"].astype(bool) & assignments["task_code"].isin(resource_dependent_codes)).any()
    ):
        reasons.append("resource-dependent activity with a non-driving assignment (MPXJ lets every assignment drive)")
    return reasons


def mpxj_schedule(path: str | Path, project_code: str | None = None) -> pd.DataFrame:
    """Recalculate ``path`` with MPXJ's PrimaveraScheduler: one row per activity or WBS node.

    The index is task_code, the WBS code for a WBS node.

    Columns ``es`` (remaining early start for started work, as P6 stores it), ``ef``,
    ``ls``, ``lf``, ``tf_hr``, ``ff_hr``. Input normalisation, neutral on a real P6 export:
    the at-completion duration is set to actual + remaining (MPXJ otherwise derives it
    from the stored dates), and the non-standard TT_StartMile is read as a start milestone.
    """
    mpxj_project = _scheduled_project(path, project_code)
    rows = _schedule_rows(mpxj_project, mpxj_project.getProjectProperties())
    return pd.DataFrame.from_dict(rows, orient="index").rename_axis("task_code")


def _scheduled_project(path: str | Path, project_code: str | None):
    """Return the MPXJ project of ``path``, normalised (see ``mpxj_schedule``) and scheduled."""
    reader = start_jvm()  # first: the org.mpxj imports below need the JVM running
    from org.mpxj.cpm import PrimaveraScheduler

    path = Path(path)
    if project_code is None:
        project_code = build_snapshot(read_xer(path)).project_code
    mpxj_project = read_project(reader, path, project_code)
    mpxj_properties = mpxj_project.getProjectProperties()
    with mpxj_call(path):
        _normalise_tasks(mpxj_project, mpxj_properties)
        PrimaveraScheduler().schedule(mpxj_project, mpxj_properties.getStartDate())
    return mpxj_project


MPXJ_LINK_TYPES = {"FINISH_START": "FS", "START_START": "SS", "FINISH_FINISH": "FF", "START_FINISH": "SF"}


def mpxj_driving_links(path: str | Path, project_code: str | None = None) -> pd.DataFrame:
    """Return every relationship between two activities of ``path``, MPXJ's driving flag on each.

    MPXJ's Relation.getDriving, set by its PrimaveraScheduler on the forward pass.
    """
    rows = []
    for mpxj_task in _scheduled_project(path, project_code).getTasks():
        for relation in mpxj_task.getPredecessors():
            predecessor, successor = relation.getPredecessorTask(), relation.getSuccessorTask()
            if predecessor.getActivityID() is None or successor.getActivityID() is None:
                continue
            link_type = str(relation.getType())
            rows.append(
                {
                    "pred_code": str(predecessor.getActivityID()),
                    "succ_code": str(successor.getActivityID()),
                    "type": MPXJ_LINK_TYPES.get(link_type, link_type),
                    "driving": bool(relation.getDriving()),
                }
            )
    return pd.DataFrame(rows, columns=["pred_code", "succ_code", "type", "driving"])


def _normalise_tasks(mpxj_project, mpxj_properties) -> None:
    """Prepare every activity of ``mpxj_project`` for scheduling, in place."""
    mpxj_status_date = mpxj_properties.getStatusDate()
    for mpxj_task in mpxj_project.getTasks():
        if mpxj_task.getActivityID() is None:
            continue
        _set_start_milestone_type(mpxj_task)
        _set_actual_duration(mpxj_task, mpxj_status_date)
        _set_total_duration(mpxj_task, mpxj_properties)


def _set_start_milestone_type(mpxj_task) -> None:
    """Read an activity with no activity type (the non-standard TT_StartMile) as a start milestone.

    A WBS node has no activity type either and keeps none: MPXJ reads it as a summary task.
    """
    from org.mpxj import ActivityType

    if mpxj_task.getActivityType() is None and not mpxj_task.getSummary():
        mpxj_task.setActivityType(ActivityType.START_MILESTONE)


def _set_actual_duration(mpxj_task, mpxj_status_date) -> None:
    """Set P6's actual duration on started, unfinished, not suspended work: working time from actual start to data date.

    MPXJ's own reader computes it first, then derives it again from the stored dates.
    """
    from org.mpxj import TimeUnit

    mpxj_actual_start = mpxj_task.getActualStart()
    if (
        mpxj_actual_start is not None
        and mpxj_task.getActualFinish() is None
        and mpxj_status_date is not None
        and mpxj_task.getSuspendDate() is None
    ):
        work_end = mpxj_status_date if mpxj_status_date.isAfter(mpxj_actual_start) else mpxj_actual_start
        mpxj_task.setActualDuration(
            mpxj_task.getEffectiveCalendar().getWork(mpxj_actual_start, work_end, TimeUnit.HOURS)
        )


def _set_total_duration(mpxj_task, mpxj_properties) -> None:
    """Set the at-completion duration to actual + remaining, when a remaining duration exists."""
    from org.mpxj import Duration, TimeUnit

    if mpxj_task.getRemainingDuration() is not None:
        actual_hr = _duration_hr(mpxj_task.getActualDuration(), mpxj_properties)
        remaining_hr = _duration_hr(mpxj_task.getRemainingDuration(), mpxj_properties)
        mpxj_task.setDuration(Duration.getInstance(actual_hr + remaining_hr, TimeUnit.HOURS))


def _duration_hr(mpxj_duration, mpxj_properties) -> float:
    """``mpxj_duration`` in hours, converted with the project's calendar settings; 0 when absent."""
    from org.mpxj import TimeUnit

    return (
        0.0
        if mpxj_duration is None
        else float(mpxj_duration.convertUnits(TimeUnit.HOURS, mpxj_properties).getDuration())
    )


def _schedule_rows(mpxj_project, mpxj_properties) -> dict[str, dict]:
    """Scheduled dates and floats by activity id; activities of type WBS Summary are left out.

    A WBS node has a row too, under its WBS code: MPXJ gives it that code as activity id.
    """
    rows = {}
    for mpxj_task in mpxj_project.getTasks():
        if mpxj_task.getActivityID() is None or str(mpxj_task.getActivityType()) == "WBS_SUMMARY":
            continue
        rows[str(mpxj_task.getActivityID())] = _schedule_row(mpxj_task, mpxj_properties)
    return rows


def _schedule_row(mpxj_task, mpxj_properties) -> dict:
    """Return the CPM_FIELDS of one scheduled task, and whether it is complete."""
    total_slack, free_slack = mpxj_task.getTotalSlack(), mpxj_task.getFreeSlack()
    return {
        "es": _timestamp(mpxj_task.getEarlyStart()),
        "ef": _timestamp(mpxj_task.getEarlyFinish()),
        "ls": _timestamp(mpxj_task.getLateStart()),
        "lf": _timestamp(mpxj_task.getLateFinish()),
        "tf_hr": None if total_slack is None else round(_duration_hr(total_slack, mpxj_properties), 2),
        "ff_hr": None if free_slack is None else round(_duration_hr(free_slack, mpxj_properties), 2),
        "complete": mpxj_task.getActualFinish() is not None,
    }


def _timestamp(mpxj_datetime) -> pd.Timestamp | None:
    return None if mpxj_datetime is None else pd.Timestamp(str(mpxj_datetime))


def cpm_crosscheck(path: str | Path, project_code: str | None = None) -> pd.DataFrame:
    """Three-way comparison per open activity and field: P6 (stored), xerscope, MPXJ.

    ``p6`` is what the file stores: the truth when P6 scheduled the file, otherwise
    placeholders (synthetic files), so judge ``xs_mpxj`` there. Dates agree only on the
    same clock time; float on the same number of hours. ``attrs["not_placed"]`` lists the open
    activities MPXJ's result lacks: they have no row.
    """
    from ..analysis.schedule.cpm import CalendarAxes, axis_date_range, schedule

    path = Path(path)
    snapshot = build_snapshot(read_xer(path), project_code)
    axes = CalendarAxes(snapshot, *axis_date_range(snapshot))
    xerscope_schedule = schedule(snapshot).frame
    mpxj_results = mpxj_schedule(path, snapshot.project_code)
    tasks = snapshot.by_code
    stored_columns = {
        "es": "early_start_date",
        "ef": "early_end_date",
        "ls": "late_start_date",
        "lf": "late_end_date",
        "tf_hr": "total_float_hr_cnt",
        "ff_hr": "free_float_hr_cnt",
    }
    is_left_aside = tasks.loc[xerscope_schedule.index, ["is_complete", "is_loe"]].any(axis=1)
    open_codes = xerscope_schedule.index[~is_left_aside.to_numpy()]
    not_placed = [task_code for task_code in open_codes if task_code not in mpxj_results.index]
    rows = []
    for task_code in open_codes.difference(not_placed, sort=False):
        axis = axes.of(tasks.at[task_code, "clndr_id"])
        for field in CPM_FIELDS:
            xerscope_value = xerscope_schedule.at[task_code, "remaining_start" if field == "es" else field]
            mpxj_value = mpxj_results.at[task_code, field]
            p6_value = tasks.at[task_code, stored_columns[field]]
            rows.append(
                {
                    "task_code": task_code,
                    "status": tasks.at[task_code, "status"],
                    "field": field,
                    "p6": p6_value,
                    "xerscope": xerscope_value,
                    "mpxj": mpxj_value,
                    # MPXJ leaves some values empty (no total float on an ALAP activity)
                    "comparable": mpxj_value is not None and not pd.isna(mpxj_value),
                    "xs_mpxj": same_value(xerscope_value, mpxj_value),
                    # same instant of work written differently (Friday 17:00 / Monday 08:00)
                    "xs_mpxj_work": same_value(xerscope_value, mpxj_value)
                    or _is_same_work(axis, xerscope_value, mpxj_value),
                    "xs_p6": same_value(xerscope_value, p6_value),
                    "mpxj_p6": same_value(mpxj_value, p6_value),
                }
            )
    comparison = pd.DataFrame(
        rows,
        columns=[
            "task_code",
            "status",
            "field",
            "p6",
            "xerscope",
            "mpxj",
            "comparable",
            "xs_mpxj",
            "xs_mpxj_work",
            "xs_p6",
            "mpxj_p6",
        ],  # fmt: skip
    )
    # typed even with no row: a column of objects does not select rows
    comparison = comparison.astype(dict.fromkeys(["comparable", "xs_mpxj", "xs_mpxj_work", "xs_p6", "mpxj_p6"], bool))
    comparison.attrs["not_placed"] = not_placed
    return comparison


def _is_same_work(axis, value, other) -> bool:
    """Return whether both are timestamps on the same instant of working time of ``axis``."""
    if not isinstance(value, pd.Timestamp) or not isinstance(other, pd.Timestamp) or pd.isna(value) or pd.isna(other):
        return False
    return axis.work(value) == axis.work(other)


def same_value(value, other) -> bool:
    """Return whether both are present and equal: timestamps to the instant, numbers within 0.01.

    The tolerance is the two decimals to which float hours are kept.
    """
    if value is None or other is None or pd.isna(value) or pd.isna(other):
        return False
    if isinstance(value, pd.Timestamp) or isinstance(other, pd.Timestamp):
        return pd.Timestamp(value) == pd.Timestamp(other)
    return abs(float(value) - float(other)) < 0.01


# --- driving relationships ---------------------------------------------------------------------


def driving_crosscheck(path: str | Path, project_code: str | None = None) -> pd.DataFrame:
    """Compare xerscope's and MPXJ's driving flag on each link between two unfinished activities.

    A finished activity drives nothing (Oracle P6 help, Activity Network); MPXJ reads links of
    finished work on their actual dates, so they are left out. Where the flags differ, ``reason``
    says why: ``mpxj_dates`` when MPXJ placed the predecessor or the
    successor elsewhere (a date difference, judged by ``cpm_crosscheck``), else a ``P6_SETTLED`` or ``UNRESOLVED``
    key, else None: a difference no known case explains.
    """
    from ..analysis.schedule.cpm import CalendarAxes, axis_date_range, schedule

    path = Path(path)
    snapshot = build_snapshot(read_xer(path), project_code)
    recalculated = schedule(snapshot)
    keys = ["pred_code", "succ_code", "type"]
    both = recalculated.links.merge(
        mpxj_driving_links(path, snapshot.project_code), on=keys, suffixes=("_xerscope", "_mpxj")
    ).rename(columns={"driving_xerscope": "xerscope", "driving_mpxj": "mpxj"})
    finished = set(snapshot.activities.loc[snapshot.activities["is_complete"], "task_code"])
    both = both[~both["pred_code"].isin(finished) & ~both["succ_code"].isin(finished)].reset_index(drop=True)
    moved = _codes_mpxj_places_elsewhere(
        snapshot,
        recalculated.frame,
        mpxj_schedule(path, snapshot.project_code),
        CalendarAxes(snapshot, *axis_date_range(snapshot)),
    )
    driven = set(recalculated.links.loc[recalculated.links["driving"], "succ_code"])
    as_late_as_possible = _as_late_as_possible(snapshot)
    reasons = []
    for row in both.itertuples():
        reasons.append(_driving_reason(row, moved, driven, as_late_as_possible))
    return both.assign(reason=reasons)


def _driving_reason(row, moved: set[str], driven: set[str], as_late_as_possible: set[str]) -> str | None:
    """Return why the two engines' driving flags differ on ``row``.

    "" when they agree, None when no known case explains it.
    """
    if row.xerscope == row.mpxj:
        return ""
    if row.pred_code in moved or row.succ_code in moved:
        return "mpxj_dates"
    if row.succ_code in as_late_as_possible:
        return "driving_alap"
    if row.mpxj and row.succ_code not in driven:
        return "driving_held_by_data_date"
    return None


def _codes_mpxj_places_elsewhere(snapshot, frame: pd.DataFrame, mpxj_results: pd.DataFrame, axes) -> set[str]:
    """Activities whose remaining start or early finish MPXJ puts on another instant of working time."""
    tasks = snapshot.by_code
    moved = set()
    for task_code in frame.index:
        axis = axes.of(tasks.at[task_code, "clndr_id"])
        if task_code not in mpxj_results.index or _is_placed_elsewhere(
            axis, frame.loc[task_code], mpxj_results.loc[task_code]
        ):
            moved.add(task_code)
    return moved


def _is_placed_elsewhere(axis, mine: pd.Series, theirs: pd.Series) -> bool:
    """Return whether MPXJ's start or early finish of one activity is another instant of work than xerscope's."""
    start = mine["es"] if pd.isna(mine["remaining_start"]) else mine["remaining_start"]
    for own, other in ((start, theirs["es"]), (mine["ef"], theirs["ef"])):
        if not (same_value(own, other) or _is_same_work(axis, own, other)):
            return True
    return False


def _as_late_as_possible(snapshot) -> set[str]:
    tasks = snapshot.activities
    alap = (tasks["cstr_type"] == "CS_ALAP") | (tasks["cstr_type2"] == "CS_ALAP")
    return set(tasks.loc[alap, "task_code"])
