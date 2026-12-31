"""The changelog of two updates: everything that is compared, in one list."""

from __future__ import annotations

import pandas as pd

from ....xer import Snapshot
from .calendar_ids import with_earlier_calendar_ids
from .dates import constraint_rows, date_input_rows, date_move_rows, float_rows
from .links import link_rows
from .project import calendar_definition_rows, option_rows, project_input_rows, project_rows
from .resources import assignment_input_rows, assignment_rows, budget_rows
from .rows import CATEGORIES, rows_table
from .tasks import description_rows, scope_rows, wbs_code_rows
from .work import duration_rows, progress_rows


def changelog(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """Return every change from ``old`` to ``new``, one row each, by category, change and Activity ID.

    What concerns one activity is compared on the activities both updates hold; the others are in Scope.
    """
    new = with_earlier_calendar_ids(old, new)  # calendars are matched by name, not by P6's internal id
    earlier, later = old.by_code, new.by_code  # every activity of each update
    # previous and current: the activities both hold, row for row in the same order
    common = sorted(set(earlier.index) & set(later.index))
    previous, current = earlier.loc[common], later.loc[common]
    changes = [
        *project_rows(old, new),
        *scope_rows(earlier, later),
        *description_rows(old, new, previous, current),
        *wbs_code_rows(old, new),
        *duration_rows(previous, current),
        *progress_rows(previous, current),
        *date_move_rows(new, previous, current),
        *float_rows(previous, current),
        *constraint_rows(previous, current),
        *budget_rows(previous, current),
        *assignment_rows(old, new, current),
        # what the recalculation reads and no row above holds
        *date_input_rows(previous, current),
        *assignment_input_rows(old, new, current),
        *project_input_rows(old, new),
        *link_rows(old, new),
        *calendar_definition_rows(old, new),
        *option_rows(old, new),
    ]
    log = rows_table(changes, earlier, later)
    log["category"] = pd.Categorical(log["category"], CATEGORIES, ordered=True)
    return log.sort_values(["category", "change", "task_code"], kind="stable").reset_index(drop=True)


def constraint_changes(old: Snapshot, new: Snapshot, task_codes: list[str]) -> pd.DataFrame:
    """Return the Constraints rows of ``changelog`` for the activities ``task_codes`` of both updates.

    Primary and secondary constraints added, removed or changed, without comparing anything else.
    """
    common = [code for code in task_codes if code in old.by_code.index and code in new.by_code.index]
    previous, current = old.by_code.loc[common], new.by_code.loc[common]
    return rows_table(constraint_rows(previous, current), previous, current)
