"""Hours and costs on the activities: labour and nonlabour units, expenses, and whether there is any.

Example: TASK leaves the labour units of an activity blank, and two labour assignments budget 30 h and 10 h:
``labor_budget_hr`` 40, read from TASKRSRC.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ...load_warnings import VALUES, LoadWarning
from ..inputs import BuildInputs, type_numbers

# Labour hours and nonlabour units per activity (Budgeted / Actual / Remaining, as P6 names them)
LABOR_COLS = [
    "labor_budget_hr",
    "labor_actual_hr",
    "labor_remaining_hr",
    "nonlabor_budget_qty",
    "nonlabor_actual_qty",
    "nonlabor_remaining_qty",
]
# The quantities and costs of an assignment and the costs of an expense: DCMA-10 asks for one that is not 0
AMOUNT_COLS = {
    "TASKRSRC": [
        "target_qty",
        "act_reg_qty",
        "act_ot_qty",
        "remain_qty",
        "target_cost",
        "act_reg_cost",
        "act_ot_cost",
        "remain_cost",
    ],
    "PROJCOST": ["target_cost", "act_cost", "remain_cost"],
}


@dataclass(frozen=True)
class _UnitTotal:
    """One column of ``LABOR_COLS``: the TASK total it is read from, else the assignments it sums."""

    column: str
    task_column: str
    assignment_column: str
    resource_types: tuple[str, ...]


_LABOUR = ("RT_Labor", "role", "")  # roles count as labour, as in P6
_NONLABOUR = ("RT_Equip",)
_UNIT_TOTALS = (
    _UnitTotal("labor_budget_hr", "target_work_qty", "target_qty", _LABOUR),
    _UnitTotal("labor_actual_hr", "act_work_qty", "act_qty", _LABOUR),
    _UnitTotal("labor_remaining_hr", "remain_work_qty", "remain_qty", _LABOUR),
    _UnitTotal("nonlabor_budget_qty", "target_equip_qty", "target_qty", _NONLABOUR),
    _UnitTotal("nonlabor_actual_qty", "act_equip_qty", "act_qty", _NONLABOUR),
    _UnitTotal("nonlabor_remaining_qty", "remain_equip_qty", "remain_qty", _NONLABOUR),
)


def add_labor_units(tasks: pd.DataFrame, assignments: pd.DataFrame) -> str:
    """Add the ``LABOR_COLS`` to ``tasks`` in place and say where they came from.

    P6 keeps the activity totals on TASK (Budgeted / Actual / Remaining Labor Units; nonlabor in
    *_equip_qty). Older or partial exports leave some blank: a blank value takes the sum of the
    activity's assignments of that quantity by resource type, zero without any.
    Returns "TASK", "TASKRSRC", "TASK+TASKRSRC" or "none".
    """
    used: set[str] = set()
    for total in _UNIT_TOTALS:
        of_its_types = assignments[assignments["rsrc_type"].isin(total.resource_types)]
        summed = tasks["task_id"].map(of_its_types.groupby("task_id")[total.assignment_column].sum())
        written = tasks[total.task_column]
        if written.notna().any():
            used.add("TASK")
        if (written.isna() & summed.notna()).any():
            used.add("TASKRSRC")
        tasks[total.column] = written.fillna(summed).fillna(0.0)
    return "+".join(sorted(used)) or "none"


def project_expenses(inputs: BuildInputs, tasks: pd.DataFrame) -> pd.DataFrame:
    """Return the PROJCOST rows of the project (``Snapshot.expenses``), all of them without a proj_id."""
    expenses = inputs.raw.table("PROJCOST")
    if expenses.empty or "task_id" not in expenses.columns:
        return pd.DataFrame(columns=["task_id"])
    if "proj_id" not in expenses.columns:
        return expenses
    expenses = expenses[expenses["proj_id"] == inputs.project_id].copy()
    _warn_of_orphan_expenses(expenses, tasks, inputs)
    return expenses


def _warn_of_orphan_expenses(expenses: pd.DataFrame, tasks: pd.DataFrame, inputs: BuildInputs) -> None:
    """Warn of the expenses of the project on a task it does not hold.

    P6 keeps PROJCOST with its task; such a row would drop out of every cost total without a word. The
    rows left out for a repeated Activity ID are already reported.
    """
    on_no_activity = ~expenses["task_id"].isin(tasks["task_id"])
    orphan = on_no_activity & ~expenses["task_id"].astype(str).isin(inputs.left_out_task_ids)
    if orphan.any():
        message = (
            f"{int(orphan.sum())} PROJCOST row(s) of the project on a task it does not hold; their cost is left out"
        )
        inputs.warnings.append(LoadWarning(VALUES, message, inputs.source))


def has_hours_or_cost(
    tasks: pd.DataFrame, assignments: pd.DataFrame, expenses: pd.DataFrame, inputs: BuildInputs
) -> pd.Series:
    """Return True where an activity has hours or dollars assigned (DCMA-EA PAM 200.1 §4.10).

    An assignment or an expense carries units or a cost, or a task with such a row holds labour or
    nonlabor units of its own. ``tasks`` needs ``has_resource``, ``has_expense`` and ``LABOR_COLS``.
    """
    # A warning names a task by its Activity ID, which a PROJCOST row does not carry; the rows of no
    # activity of the project are left out
    code_of_task = tasks.set_index("task_id")["task_code"]
    expenses = expenses.assign(task_code=expenses["task_id"].map(code_of_task)).dropna(subset="task_code")
    with_amount = pd.concat(
        [
            _task_ids_with_amount(assignments, "TASKRSRC", inputs),
            _task_ids_with_amount(expenses, "PROJCOST", inputs),
        ]
    )
    has_own_units = (tasks[LABOR_COLS] != 0).any(axis=1)
    return tasks["task_id"].isin(with_amount) | (has_own_units & (tasks["has_resource"] | tasks["has_expense"]))


def _task_ids_with_amount(rows: pd.DataFrame, table: str, inputs: BuildInputs) -> pd.Series:
    """Return the task_id of the ``rows`` of ``table`` with a quantity or a cost that is not 0.

    A table holding none of ``AMOUNT_COLS`` says nothing of amounts: each of its rows counts, and the table
    is named in the option ``tables_without_amounts``. A wrong cell is warned of and counts for nothing.
    """
    columns = [column for column in AMOUNT_COLS[table] if column in inputs.raw.table(table).columns]
    if not columns:
        if not rows.empty:
            inputs.tables_without_amounts.append(table)
        return rows["task_id"]
    amounts = rows.filter(["task_id", "task_code", *columns])
    not_yet_typed = [column for column in columns if not pd.api.types.is_numeric_dtype(amounts[column])]
    type_numbers(amounts, not_yet_typed, table, inputs)
    return amounts.loc[(amounts[columns].fillna(0) != 0).any(axis=1), "task_id"]
