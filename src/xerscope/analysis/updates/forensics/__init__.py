"""What moved the project finish between two updates of a schedule, and which kind of change moved it.

The earlier update takes the changes of the later one kind by kind: the progress of the week first, then each kind
of replanning. The plan is recalculated after each kind, and the move of its finish is that kind's share.

Worked example (days are working days, Monday to Friday; a negative shift is days lost). Three activities of
5 days in a chain, A then B then C. The earlier update, status date Monday 2 March 2026, finishes Friday 20.
A week later A still has 2 days left and B was cut from 5 to 3 days: the finish is still Friday 20.

=====================  ==========================================================  ============
Plan                   What it holds                                               Finish
=====================  ==========================================================  ============
as scheduled           the earlier update                                          Friday 20
progress               the same plan, with A's progress, at status date Monday 9   Tuesday 24
durations              the same, with B cut to 3 days                              Friday 20
=====================  ==========================================================  ============

Progress lost 2 days (the slip of the week), the replanning of the durations won them back, and the other kinds
(scope, logic, constraints, calendars and options) moved nothing. -2 + 2 = 0 is the move between the two updates:
the finish shown has not moved, though the week was lost.

Read in this order:

1. ``reading.half_step``: one week, read step by step.
2. ``steps``: the six kinds of change, one function each, and ``progressed``, the plan with the progress alone.
3. ``derivation``: how a step copies values from the later update onto the plan before it.
4. ``horizon``: whether the replanning falls in the weeks ahead or further out.
5. ``finish_holder``: what holds the project finish, and the float of the longest path.
6. ``series``: one row per week over all the updates.

The method is the half-step of AACE RP 29R-03 (MIP 3.4, 3.4.K.4): the earlier update with the progress data of the
later one is the "half-step schedule". Splitting the replanning by kind is added by xerscope. The baseline is not
read. The rules, their sources and what was measured: docs/formulas.md, "Half-step reading of a week".

The reading moves one number, the recalculated finish, so it is worth what the recalculation is worth on the file:
``engine_gap_wd`` compares the recalculated finish of each update with the one P6 stored in it, and a reading with
a gap is flagged (``is_finish_reproduced``), its shifts possibly the engine's and not the schedule's.

Shifts are working days of the later update's project calendar, days lost negative, as the changelog and the finish
variances read them.
"""

from .finish_holder import (
    LAST_ACTIVITY,
    LAST_TASK_CONSTRAINT,
    MANDATORY_FINISH,
    MUST_FINISH_BY,
    finish_case,
    longest_path_float_d,
)
from .horizon import BEYOND_LOOKAHEAD, HORIZON_COLUMNS, WITHIN_LOOKAHEAD, revisions_by_horizon
from .reading import AS_SCHEDULED, STEP_COLUMNS, HalfStep, engine_gap_wd, finish_move_wd, half_step
from .series import SERIES_COLUMNS, half_step_series
from .steps import (
    CALENDAR_COLUMNS,
    CONSTRAINT_COLUMNS,
    DURATION_COLUMNS,
    PROGRESS_COLUMNS,
    STEP_NAMES,
    STEPS,
    TYPE_COLUMNS,
    Step,
    progressed,
)

__all__ = [
    "AS_SCHEDULED",
    "BEYOND_LOOKAHEAD",
    "CALENDAR_COLUMNS",
    "CONSTRAINT_COLUMNS",
    "DURATION_COLUMNS",
    "HORIZON_COLUMNS",
    "LAST_ACTIVITY",
    "LAST_TASK_CONSTRAINT",
    "MANDATORY_FINISH",
    "MUST_FINISH_BY",
    "PROGRESS_COLUMNS",
    "SERIES_COLUMNS",
    "STEPS",
    "STEP_COLUMNS",
    "STEP_NAMES",
    "TYPE_COLUMNS",
    "WITHIN_LOOKAHEAD",
    "HalfStep",
    "Step",
    "engine_gap_wd",
    "finish_case",
    "finish_move_wd",
    "half_step",
    "half_step_series",
    "longest_path_float_d",
    "progressed",
    "revisions_by_horizon",
]
