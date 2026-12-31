"""The words xerscope and P6 write in a table, which an anonymised download keeps (``anonymize.py``).

A closed list, read by value: a cell is kept when the whole of it is a word, a date or a number that its column
may hold; any other cell is emptied. No column is trusted for its name alone.

The changelog mixes both in one column: ``before`` holds a date in one row and a calendar name in the next. There the
row's category and field say what the values are (``CHANGELOG``): a quantity, a date or a word where xerscope compares
one, nothing where it compares names. So a task renamed "Complete", "12" or "2026-05-01" is emptied like any other
name, and a calendar named "status date" does not pass for the field of that name.

``tests/test_own_words.py`` holds the list to what the analyses and the pages write.
"""

from __future__ import annotations

import re

import pandas as pd

from .xer.model import (
    CONSTRAINT,
    PCT_COMPLETE_TYPE,
    REL_TYPE,
    RSRC_TYPE,
    SCHEDULE_OPTIONS,
    STATUS,
    TASK_TYPE,
    ScheduleOption,
)


def _one_of(*words: str) -> str:
    return "(?:" + "|".join(map(re.escape, words)) + ")"


NOTHING = ""  # the values are names of the schedule
DATE = "[0-9]{4}-[0-9]{2}-[0-9]{2}(?: [0-9]{2}:[0-9]{2}(?::[0-9]{2})?)?"
NUMBER = r"-?[0-9][0-9,]*(?:\.[0-9]+)?"
# The values of an assignment row: a number or yes / no, several when a resource is assigned twice.
_ASSIGNED = rf"(?:yes|no|{NUMBER})"
ASSIGNMENT_VALUES = f"{_ASSIGNED}(?:, {_ASSIGNED})*"
_LINK = rf"{_one_of(*REL_TYPE.values())}(?:[+-][0-9.]+(?:e[+-]?[0-9]+)?d)?"
LINKS = f"{_LINK}(?:, {_LINK})*"  # "FS, SS+2d"
CONSTRAINT_AND_DATE = f"{_one_of(*CONSTRAINT)}(?: {DATE})?"
_UNSATISFIED = f"{_one_of(*CONSTRAINT.values())} {DATE}: early (?:start|finish) (?:{DATE}|NaT)"
_PATH_SOURCE = _one_of("P6 longest path", "recalculated", "none")


def _option_values(option: ScheduleOption) -> str:
    """Return what the changelog may write of ``option``; a code P6's help does not name is the file's, not kept."""
    by_key = {"critical_float_hr": NUMBER, "must_finish_by": DATE}
    return by_key.get(option.keys[-1]) or _one_of(*option.values.values())


# Changelog: category -> field -> what ``before`` and ``after`` may hold in that row.
CHANGELOG = {
    "Project": {"status date": DATE, "forecast finish": DATE, "activities": NUMBER, "relationships": NUMBER},
    "Scope": {"activity": NOTHING},
    "Tasks": {
        "task_name": NOTHING,
        "wbs_code": NOTHING,
        "type": _one_of(*TASK_TYPE.values()),
        "clndr_id": NOTHING,
    },
    "Durations": {"original duration": NUMBER, "remaining duration": NUMBER, "expected finish": DATE},
    "Relationships": {},
    "Progress": {
        "status": _one_of(*STATUS.values()),
        "actual start": DATE,
        "actual finish": DATE,
        "% complete": NUMBER,
        "suspend date": DATE,
        "resume date": DATE,
        "external early start": DATE,
        "external late finish": DATE,
    },
    "Dates": {"start": DATE, "finish": DATE},
    "Float": {"total float": NUMBER, "critical": _one_of("yes", "no")},
    "Constraints": {"primary constraint": CONSTRAINT_AND_DATE, "secondary constraint": CONSTRAINT_AND_DATE},
    "Resources": {"budget labour h": NUMBER},
    "Calendars": {"project calendar": NOTHING},
    "Options": {option.name: _option_values(option) for option in SCHEDULE_OPTIONS} | {"planned start": DATE},
}
# The field names two tasks or a resource and is emptied: what the values of such a row may hold.
CHANGELOG_OTHER_FIELD = {"Relationships": LINKS, "Resources": ASSIGNMENT_VALUES}
# The changes of such a row whose values are names all the same.
NAME_CHANGES = ("resource calendar changed",)
CHANGELOG_CELLS = ("field", "before", "after")

GANTT_CATEGORIES = ("Critical", "Near critical", "Normal", "Complete")
CHANGES = (
    "status date", "forecast finish", "activities", "relationships",
    "added", "deleted",
    "renamed", "moved to another WBS", "WBS code changed", "type changed", "calendar changed",
    "original duration changed", "remaining duration increased", "remaining duration cut",
    "lag changed",
    "started", "finished", "status reverted", "% complete",
    "actual start changed (retroactive)", "actual finish changed (retroactive)",
    "actual start removed", "actual finish removed",
    "start moved", "finish moved",
    "total float changed", "became critical", "no longer critical",
    "primary constraint added", "primary constraint removed", "primary constraint changed",
    "secondary constraint added", "secondary constraint removed", "secondary constraint changed",
    "budgeted labour hours changed", "resource assigned", "resource removed", "budgeted units changed",
    "working time changed", "scheduling option changed",
    "expected finish changed", "suspend date changed", "resume date changed",
    "external early start changed", "external late finish changed",
    "remaining units per hour changed", "assignment lag changed", "assignment drives dates changed",
    "resource calendar changed", "remaining units changed", "project calendar changed", "project planned start changed",
)  # fmt: skip
STEPS = (
    "as scheduled (earlier update)", "progress", "scope", "durations", "logic", "constraints",
    "calendars and options",
)  # fmt: skip
FINISH_CASES = ("last task", "constraint of the last task", "must finish by", "mandatory finish")
EV_TECHNIQUES = ("activity", "0/100", "50/50", "custom", "wbs_milestones", "unknown")
EV_COMPUTE_TYPES = ("EC_Cmp_pct", "EC_0_100", "EC_50_50", "EC_User_pct", "EC_WBS_pct")  # PROJWBS.ev_compute_type
CHECK_STATUSES = ("pass", "fail", "info", "n/a", "error")

# Columns of the other tables that hold nothing but these words.
OWN_COLUMNS = {
    "category": _one_of(*CHANGELOG, *GANTT_CATEGORIES),
    "change": _one_of(*CHANGES),
    "unit": _one_of("wd", "pts", "h", "units"),
    "step": _one_of(*STEPS),
    "path_source": f"{_PATH_SOURCE}(?: / {_PATH_SOURCE})?",
    "finish_case": _one_of(*FINISH_CASES),
    "ev_technique": _one_of(*EV_TECHNIQUES),
    "unsatisfied": f"{_UNSATISFIED}(?:; {_UNSATISFIED})*",
    "constraint2": _one_of(*CONSTRAINT.values()),
    "cstr_type": _one_of(*CONSTRAINT),
    "task_type": _one_of(*TASK_TYPE),
    "complete_pct_type": _one_of(*PCT_COMPLETE_TYPE),
    "rsrc_type": _one_of(*RSRC_TYPE),
    "ev_compute_type": _one_of(*EV_COMPUTE_TYPES),
}
# The column names of one word that xerscope gives its tables: a header is the same whatever the files are called, so
# the leak check does not take one for a file named after it ("new.xer"). Cells and any other header are searched.
OWN_HEADERS = frozenset(
    {
     "activities", "added", "after", "alert", "anomaly", "before", "category", "change", "changes", "check",
     "columns", "commitment", "complete", "constraint", "count", "cpi", "created", "critical", "deleted",
     "delta", "drives", "due", "entered", "field", "finish", "fixed", "flagged", "formula", "group",
     "horizon", "id", "kept", "kinds", "left", "level", "link", "lot", "match", "matched", "message", "new",
     "note", "now", "number", "outlook", "overdue", "previous", "primary", "productivity", "reason",
     "relationships", "removed", "result", "room", "row", "rows", "secondary", "source", "spi", "stability",
     "standard", "start", "status", "stayed", "step", "subject", "table", "target", "total", "type", "wwp",
    }
)  # fmt: skip
_STATUS = (*STATUS, *STATUS.values())
# Columns naming a P6 enumeration, by P6's code or name: the model writes a code it does not know as the file does, so
# the file can put any text there.
P6_NAMES = {
    "status": _one_of(*_STATUS, *CHECK_STATUSES),
    "status_now": _one_of(*_STATUS, "deleted"),
    "pred_status": _one_of(*_STATUS),
    "succ_status": _one_of(*_STATUS),
    "type": _one_of(*TASK_TYPE, *TASK_TYPE.values(), *REL_TYPE, *REL_TYPE.values()),
    "pred_type": _one_of(*REL_TYPE, *REL_TYPE.values()),
    "constraint": _one_of(*CONSTRAINT, *CONSTRAINT.values()),
}


def _kept(value: object, pattern: str) -> object:
    """``value`` when the whole of it is what ``pattern`` allows, or when it is missing; "" otherwise."""
    if isinstance(value, str):
        return value if re.fullmatch(pattern, value) else ""
    return value if pd.isna(value) else ""


def _changelog_cell(column: str, category: str, change: str, field: str, value: object) -> object:
    allowed = CHANGELOG.get(category, {})
    if column == "field":
        return field if field in allowed else ""
    other = NOTHING if change in NAME_CHANGES else CHANGELOG_OTHER_FIELD.get(category, NOTHING)
    return _kept(value, allowed.get(field, other))


def own_cells(column: str, frame: pd.DataFrame) -> list | None:
    """Return the cells of ``column``, any text but xerscope's own words emptied; None for a column out of the list."""
    if column in CHANGELOG_CELLS and {"category", "field"} <= set(frame.columns):
        changes = frame["change"] if "change" in frame.columns else [""] * len(frame)
        rows = zip(frame["category"], changes, frame["field"], frame[column], strict=True)
        return [_changelog_cell(column, *row) for row in rows]
    return [_kept(value, OWN_COLUMNS[column]) for value in frame[column]] if column in OWN_COLUMNS else None


def p6_names(column: str, values: pd.Series) -> list | None:
    """Return ``values`` with any text P6 does not name emptied; None for a column that names no P6 enumeration."""
    return [_kept(value, P6_NAMES[column]) for value in values] if column in P6_NAMES else None
