"""The sentences particular to one rule, written from its parameters.

Example: ``dcma_14_bei`` with ``date_grain = "day"`` adds "Dates are compared with the status date by calendar
day, as DCMA-EA PAM 200.1 reads them." ``NOTES``, at the end, says which function writes the notes of each rule.
"""

from __future__ import annotations

from collections.abc import Callable

from ..standards import number_text

Notes = Callable[[dict], list[str]]  # the parameters of a check -> its sentences


def rule_notes(rule_name: str, params: dict) -> list[str]:
    """Return the sentences of one rule, none for a rule that has nothing of its own to say."""
    notes = NOTES.get(rule_name)
    return notes(params) if notes else []


# --- durations, float, lags: the built-in checks with a limit ---------------------------------


def _limit_note(measure: str, key: str, unit: str) -> Notes:
    """Return the writer of 'Flagged when <measure> > <limit> <unit>.', for the checks with an x threshold."""
    return lambda params: [f"Flagged when {measure} > {number_text(params[key])} {unit}."]


# --- logic and constraints ---------------------------------------------------------------------


def _relationship_type_notes(params: dict) -> list[str]:
    counted = f"relationships of type {params.get('type', 'FS')}"
    if params.get("zero_lag"):
        counted += " with a zero lag"
    shown = "those counted" if params.get("listed") == "of_type" else "the others"
    return [f"Counts {counted}; the list shows {shown}."]


def _missing_logic_notes(params: dict) -> list[str]:
    notes = []
    if not params.get("external_passes", True):
        notes.append("A link to another project does not count as a predecessor or a successor.")
    if params.get("dangling"):
        notes.append(
            "A start no FS or SS predecessor drives, and a finish that drives no FS or FF successor, count too."
        )
    return notes


def _dangling_notes(params: dict) -> list[str]:
    if params.get("end") == "start":
        return ["Dangling start: predecessors, none of them FS or SS. Started tasks are left out."]
    return ["Dangling finish: successors, none of them FS or FF."]


def _dangling_start_notes(params: dict) -> list[str]:
    return [] if params.get("ignore_in_progress", True) else ["'Ignore in-progress activities' is off."]


def _dangling_finish_notes(params: dict) -> list[str]:
    options = {"ignore_soft_constraints": "soft", "ignore_hard_constraints": "hard"}
    return [f"'Ignore activities with {kind} constraints' is on." for key, kind in options.items() if params.get(key)]


def _constraints_notes(params: dict) -> list[str]:
    if params.get("ignore_start_when_started", True):
        return []
    return ["A start constraint counts on a started task too."]


def _no_resource_notes(params: dict) -> list[str]:
    notes = []
    if params.get("kind") == "labour_units":
        notes.append("Loaded means budgeted labour units above zero, not any assignment.")
    if not params.get("expenses_count", True):
        notes.append("An expense does not count as a resource.")
    return notes


# --- dates against the status date --------------------------------------------------------------


def _date_grain_notes(params: dict) -> list[str]:
    grain = params.get("date_grain", "timestamp")
    if grain == "day":
        how = "by calendar day, as DCMA-EA PAM 200.1 reads them"
    else:
        how = "as stored, time included (P6's reading)"
    return [f"Dates are compared with the status date {how}."]


def _invalid_dates_notes(params: dict) -> list[str]:
    notes = []
    if params.get("kind", "both") != "both":
        notes.append(f"Only {params['kind']} dates are read.")
    if params.get("denominator") == "started":
        notes.append("Checked = the tasks of the population with an actual start.")
    if params.get("kind") != "actual":
        notes += _forecast_date_notes(params)
    return notes


def _forecast_date_notes(params: dict) -> list[str]:
    notes = []
    if params.get("include_data_date"):
        notes.append("A forecast date on the status date is flagged too.")
    if params.get("in_progress") == "start":
        notes.append("An in-progress task is flagged when its remaining early start is before the status date.")
    return notes


# --- against the baseline ----------------------------------------------------------------------


def _late_vs_baseline_notes(params: dict) -> list[str]:
    notes = ["Variance is working time on the task's calendar, as P6's Finish Variance: negative = late."]
    if params.get("tolerance_hours"):
        allowed = number_text(params["tolerance_hours"])
        notes.append(f"A finish late by {allowed} working hours or less is not counted.")
    if params.get("no_baseline") == "planned":
        notes.append("A task with no baseline finish is late when its finish is later than its planned finish.")
    return notes


def _bei_notes(params: dict) -> list[str]:
    if params.get("due_from") == "baseline":
        due_text = (
            "Due = baseline tasks finishing on or before the status date, counted in the "
            "baseline: a task added since is never due, one deleted since still is."
        )
    else:
        missing = "counted as due" if params.get("missing_baseline", "due") == "due" else "left out, completed or not"
        due_text = f"Tasks without a baseline finish are {missing}."
    return [due_text + " Completed = the completed tasks of the population, early ones included."]


# --- against an earlier update, and the critical path test -------------------------------------


def _slip_notes(params: dict) -> list[str]:
    return [f"The first open critical task is delayed by {number_text(params['slip_days'])} working days."]


def _status_period_notes(params: dict) -> list[str]:
    return [f"Compared with the latest update at least {number_text(params['status_period_days'])} days older."]


def _changed_date_notes(reported: str) -> Notes:
    """Return the writer of: the update compared with, then the tasks checked, those ``reported`` in it."""
    checked = (
        f"Checked = the tasks {reported} in that earlier update: a task {reported} since is excluded, one deleted "
        "since is still checked. Those not counted are listed with the status and dates they had there."
    )
    return lambda params: [*_status_period_notes(params), checked]


def _riding_notes(params: dict) -> list[str]:
    return [
        *_status_period_notes(params),
        f"Rides when the start is within {number_text(params['riding_window_wd'])} working days of the status date"
        " in both updates, or, for work started on or before the earlier status date, the remaining duration moved"
        f" by at most {number_text(params['remaining_tolerance_wd'])} working days; a forecast before its status"
        " date is not counted.",
    ]


# rule name -> sentences that depend on the rule's parameters
NOTES: dict[str, Notes] = {
    "dcma_09_invalid_dates": _date_grain_notes,
    "dcma_11_missed_tasks": _date_grain_notes,
    "dcma_14_bei": _date_grain_notes,
    "p6_04_large_durations": _limit_note("remaining duration", "limit_hours", "hours"),
    "p6_05_long_lags": _limit_note("lag", "limit_hours", "hours"),
    "p6_06_large_float": _limit_note("total float", "limit_hours", "hours"),
    "dcma_06_high_float": _limit_note("total float", "limit_days", "days"),
    "dcma_08_high_duration": _limit_note("baseline duration", "limit_days", "days"),
    "decm_06a211a_high_float": _limit_note("total float", "limit_days", "days"),
    "dcma_12_critical_path_test": _slip_notes,
    "decm_06a401a_critical_path_test": _slip_notes,
    "decm_06a504a_actual_starts_changed": _changed_date_notes("started"),
    "decm_06a504b_actual_finishes_changed": _changed_date_notes("finished"),
    "decm_06a506c_riding_status_date": _riding_notes,
    "relationship_type": _relationship_type_notes,
    "missing_logic": _missing_logic_notes,
    "dangling": _dangling_notes,
    "constraints": _constraints_notes,
    "p6_16_dangling_start": _dangling_start_notes,
    "p6_17_dangling_finish": _dangling_finish_notes,
    "no_resource": _no_resource_notes,
    "on_data_date": _date_grain_notes,
    "invalid_dates": _invalid_dates_notes,
    "late_vs_baseline": _late_vs_baseline_notes,
    "bei": _bei_notes,
}
