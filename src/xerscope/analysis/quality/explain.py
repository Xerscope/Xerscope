"""Plain-language account of how a check result was computed.

The app shows it next to every check so a reviewer can redo the arithmetic and see
which activities were counted:

    e = explain(result)
    e.formula     # "18 late / 19 checked = 94.7 %"
    e.verdict     # "94.7 % misses the target ≤ 5 %"
    e.population  # ["Excludes: completed activities, milestones, level of effort", ...]
    e.parameters  # [("exclude", "complete, milestones, loe", "standard"), ...]

Nothing here recomputes a result: it only reads the CheckResult and the metric's
parameters, so the explanation can never disagree with the number.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from ...xer import Snapshot
from ...xer.model import CONSTRAINT
from ..schedule.populations import EXCLUSIONS
from .checks import CheckResult, fmt_value
from .rules import EXEMPT, RULES, Rule
from .standards import number_text

LINKS_TEXT = {
    "all": "all relationships",
    "not_both_complete": "relationships where predecessor and successor are not both complete",
    "succ_incomplete": "relationships into an incomplete successor",
}
# what ``op`` / ``value`` compare, per rule (default "value")
MEASURE_TEXT = {"lag": "lag", "float": "total float", "duration": "{field} duration"}
OP_TEXT = {"<=": "≤", ">=": "≥", "==": "=", "<": "<", ">": ">"}


@dataclass
class Explanation:
    measured: str
    formula: str
    verdict: str
    method: str
    population: list[str] = field(default_factory=list)
    parameters: list[tuple[str, str, str]] = field(default_factory=list)  # (name, value, origin)
    flagged_label: str = "Flagged items"
    subject: str = "activities"  # what the check counts
    listed: str = "activities"  # what one row of the flagged list is
    baseline: str = ""  # the baseline the result was computed on, when the check depends on one


_SINGULAR = {
    "activities": "activity",
    "relationships": "relationship",
    "assignments": "assignment",
    "pairs": "pair",
}


def noun(subject: str, n: int) -> str:
    """'activities' / 'relationships' / 'assignments' / 'pairs', singular when n == 1."""
    return subject if n != 1 else _SINGULAR.get(subject, subject)


def _target(metric) -> str:
    if metric.comparator is None or metric.threshold is None:
        return ""
    if metric.unit == "pass/fail":
        return "pass"
    return f"{OP_TEXT[metric.comparator]} {number_text(metric.threshold)}{' %' if metric.unit == '%' else ''}"


def _show(value) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(map(str, value)) if value else "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _exclude_line(links: bool, exclude: list[str]) -> str:
    excluded_text = ", ".join(EXCLUSIONS[key].text for key in exclude)
    return f"Relationships whose successor is excluded: {excluded_text}." if links else f"Excludes: {excluded_text}."


def _scope_lines(rule: Rule, params: dict) -> list[str]:
    out = []
    if params.get("exclude"):
        out.append(_exclude_line(rule.links, params["exclude"]))
    if params.get("pred_exempt"):
        exempt = ", ".join(EXEMPT.get(key, key) for key in params["pred_exempt"])
        out.append(f"No predecessor required for: {exempt}.")
    if params.get("succ_exempt"):
        exempt = ", ".join(EXEMPT.get(key, key) for key in params["succ_exempt"])
        out.append(f"No successor required for: {exempt}.")
    if "links" in params:
        out.append("Relationships counted: " + LINKS_TEXT.get(params["links"], params["links"]) + ".")
    if params.get("exclude_loe"):
        out.append("Relationships to or from level-of-effort tasks are left out.")
    if params.get("types"):
        out.append("Constraint types: " + ", ".join(CONSTRAINT.get(code, code) for code in params["types"]) + ".")
    return out


def _flag_line(rule: Rule, params: dict) -> list[str]:
    """'Flagged when <what> <op> <value> <unit>.' for the rules that compare a value."""
    if "op" not in params or "value" not in params:
        return []
    what = MEASURE_TEXT.get(rule.name, "value").format(**params)
    unit = params.get("unit", "")
    if params["op"] == "between":
        low, high = number_text(params["value"]), number_text(params["value_max"])
        band = f"Flagged when {what} is from {low} to {high} {unit}".rstrip()
        return [band + " (both included)."]
    comparison = OP_TEXT.get(params["op"], params["op"])
    if unit == "project_pct":
        return [f"Flagged when {what} {comparison} {number_text(params['value'])} % of the project's working hours."]
    return [f"Flagged when {what} {comparison} {number_text(params['value'])} {unit}".rstrip() + "."]


def _no_resource_notes(params: dict) -> list[str]:
    notes = []
    if params.get("kind") == "labour_units":
        notes.append("Loaded means budgeted labour units above zero, not any assignment.")
    if not params.get("expenses_count", True):
        notes.append("An expense does not count as a resource.")
    return notes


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


def _constraints_notes(params: dict) -> list[str]:
    if params.get("ignore_start_when_started", True):
        return []
    return ["A start constraint counts on a started task too."]


def _dangling_start_notes(params: dict) -> list[str]:
    return [] if params.get("ignore_in_progress", True) else ["'Ignore in-progress activities' is off."]


def _dangling_finish_notes(params: dict) -> list[str]:
    options = {"ignore_soft_constraints": "soft", "ignore_hard_constraints": "hard"}
    return [f"'Ignore activities with {kind} constraints' is on." for key, kind in options.items() if params.get(key)]


def _relationship_type_notes(params: dict) -> list[str]:
    counted = f"relationships of type {params.get('type', 'FS')}"
    if params.get("zero_lag"):
        counted += " with a zero lag"
    shown = "those counted" if params.get("listed") == "of_type" else "the others"
    return [f"Counts {counted}; the list shows {shown}."]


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


def _limit_note(measure: str, key: str, unit: str) -> Callable[[dict], list[str]]:
    """'Flagged when <measure> > <limit> <unit>.' for the built-in checks with an x threshold."""
    return lambda params: [f"Flagged when {measure} > {number_text(params[key])} {unit}."]


def _slip_notes(params: dict) -> list[str]:
    return [f"The first open critical task is delayed by {number_text(params['slip_days'])} working days."]


def _status_period_notes(params: dict) -> list[str]:
    return [f"Compared with the latest update at least {number_text(params['status_period_days'])} days older."]


def _changed_date_notes(reported: str) -> Callable[[dict], list[str]]:
    """The update compared with, then the tasks checked: those ``reported`` ("started", "finished") in it."""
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


def _date_grain_notes(params: dict) -> list[str]:
    grain = params.get("date_grain", "timestamp")
    if grain == "day":
        how = "by calendar day, as DCMA-EA PAM 200.1 reads them"
    else:
        how = "as stored, time included (P6's reading)"
    return [f"Dates are compared with the status date {how}."]


# rule name -> sentences that depend on the rule's parameters
NOTES: dict[str, Callable[[dict], list[str]]] = {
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


def _parameter_lines(rule: Rule, params: dict) -> list[str]:
    """The sentences written from the parameters: what is left out, what is flagged, the rule's notes."""
    notes = NOTES.get(rule.name)
    return [*_scope_lines(rule, params), *_flag_line(rule, params), *(notes(params) if notes else [])]


def _population(rule: Rule, params: dict) -> list[str]:
    """The docstring's population lines, then the sentences written from the parameters."""
    return [*rule.population, *_parameter_lines(rule, params)]


def _counting_words(rule: Rule, links: bool) -> tuple[str, str]:
    """The words of the numerator and of the denominator; relationships are named when checked."""
    checked = "relationships checked" if links and rule.denominator_word == "checked" else rule.denominator_word
    return rule.numerator_word, checked


def _target_line(metric) -> str:
    """What passes, in the words of the formula ('Passes when flagged / checked is < 5 %.')."""
    counted, checked = _counting_words(RULES[metric.rule], RULES[metric.rule].links)
    if not _target(metric):
        return "No target: the result is reported for review."
    if metric.unit == "pass/fail":
        return "Passes when the test passes."
    result = f"the number {counted}" if metric.unit == "count" else f"{counted} / {checked}"
    return f"Passes when {result} is {_target(metric)}."


def settings_lines(metric) -> list[str]:
    """What the settings of a metric ask, before any result: the sentences written from its
    parameters, then the result that passes."""
    rule = RULES[metric.rule]
    return [*_parameter_lines(rule, {**rule.params, **metric.params}), _target_line(metric)]


def _formula(result: CheckResult, subject: str, words: tuple[str, str]) -> str:
    metric = result.metric
    num_word, den_word = words
    numerator, denominator, value = result.numerator, result.denominator, result.value
    if result.status in ("n/a", "error"):
        return result.note or "not computed"
    if metric.unit == "%" and numerator is not None and denominator:
        return f"{numerator} {num_word} / {denominator} {den_word} = {fmt_value(value, '%', metric)}"
    if metric.unit == "ratio" and numerator is not None and denominator:
        return f"{numerator} {num_word} / {denominator} {den_word} = {fmt_value(value, 'ratio', metric)}"
    if metric.unit == "count":
        found = numerator if numerator is not None else 0
        return f"{found} {noun(subject, found)} {num_word}"
    return result.note or fmt_value(value, metric.unit, metric)


def _verdict(result: CheckResult) -> str:
    metric = result.metric
    target = _target(metric)
    shown = fmt_value(result.value, metric.unit, metric)
    if metric.unit == "pass/fail" and result.status in ("pass", "fail"):
        return "Passed." if result.status == "pass" else "Failed."
    if result.status == "pass":
        return f"{shown} meets the target {target}."
    if result.status == "fail":
        return f"{shown} misses the target {target}."
    if result.status == "info":
        return "Reported for review: " + (result.note or "this standard sets no pass/fail target") + "."
    if result.status == "n/a":
        return "Not applicable: " + (result.note or "nothing to check") + "."
    return "The rule raised an error: " + result.note


def _listed_noun(columns: pd.Index) -> str:
    """What one row of a flagged list is, read on its columns: an assignment (INT-03), a relationship, a
    task and predecessor pair (P6-15), else an activity."""
    for column, rows in (("taskrsrc_id", "assignments"), ("pred_code", "relationships"), ("predecessor", "pairs")):
        if column in columns:
            return rows
    return "activities"


def _flagged_label(rule: Rule, params: dict) -> str:
    """The rule's label; for a relationship type, written from the settings: they choose which links are listed."""
    if rule.name != "relationship_type":
        return rule.title or "Flagged items"
    wanted = f"of type {params['type']}" + (" with a zero lag" if params["zero_lag"] else "")
    return f"Relationships {wanted}" if params["listed"] == "of_type" else f"Relationships not {wanted}"


def explain(result: CheckResult) -> Explanation:
    metric = result.metric
    rule = RULES[metric.rule]
    effective = {**rule.params, **metric.params}
    parameters = [
        (name, _show(value), "standard" if name in metric.params else "default") for name, value in effective.items()
    ]
    links = rule.links or "pred_code" in result.flagged.columns
    subject = "relationships" if links else "activities"
    num_word, den_word = _counting_words(rule, links)

    return Explanation(
        measured=metric.description,
        formula=_formula(result, subject, (num_word, den_word)),
        verdict=_verdict(result),
        method=rule.doc,
        population=_population(rule, effective),
        parameters=parameters,
        flagged_label=_flagged_label(rule, effective),
        subject=subject,
        listed=_listed_noun(result.flagged.columns),
        baseline=result.baseline,
    )


def critical_definition(snapshot: Snapshot, default_days: float) -> str:
    """What ``is_critical`` counts in this update (xer/model/content/activities.py): the project's critical path
    type (PROJECT.critical_path_type), longest path or total float <= threshold
    (PROJECT.critical_drtn_hr_cnt, else ``default_days``, the Settings the file was read with)."""
    options = snapshot.options
    if options.get("critical_path_type") == "CT_DrivPath":
        rule = "on the longest path (P6 Longest Path flag)"
    elif options.get("critical_float_hr") is not None:
        rule = f"total float ≤ {options['critical_float_hr']:g} h"
    else:
        rule = f"total float ≤ {default_days:g} d"
    return f"Open tasks (LOE and milestones included) {rule}"
