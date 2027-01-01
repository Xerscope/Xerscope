"""Critical path method: the dates and floats Primavera P6 would calculate for a schedule.

Read ``engine.run_all_passes`` first: it runs the steps in the order P6 schedules.

1. ``network/graph``: the relationships, the order to compute in, any logic loop.
2. ``network/recalculation``: the state of one recalculation, read from the file (``network/activity``, ``options``).
3. ``passes/forward``: the soonest each activity can start and finish; with ``expected_finish``, ``resource_work``.
4. ``passes/backward``: the latest it can, without delaying the project.
5. ``passes/floats``: how much it can slip; with ``as_late_as_possible``.
6. ``passes/level_of_effort``: the bars that span other work.
7. ``driving``: the links that set the dates, and the longest path they draw.

``network/lags`` holds what forward and backward share: how much of a lag still counts. ``engine.schedule`` returns
a ``Schedule`` (``results``). Two readers use it: ``comparison`` sets it beside the dates P6 stored,
``critical_path_test`` delays the critical path and looks at the finish.

Dates are computed to the minute on each activity's own calendar (``TimeAxis``), and written as P6 does: a start
opens a working period, a finish closes one. A 1-day task that starts on Monday at 08:00 finishes on Monday at
17:00, and its successor starts on Tuesday at 08:00.

docs/cpm.md explains the method and its limits; docs/cpm-evidence.md gives, rule by rule, the P6 output it was read
from. Not modelled, and said in ``Schedule.warnings``: leveling, multiple float paths.
"""

from ....xer.model import axis_date_range
from .comparison import ASSIGNMENT_FIELDS, FIELDS, compare_assignments, compare_with_stored
from .critical_path_test import CriticalPathTest, critical_path_test
from .engine import NOT_READ, driving_on_p6_dates, early_dates, has_same_inputs, schedule
from .errors import MAX_HOURS, CycleError, ScheduleError
from .network.activity import EARLY_CONSTRAINTS, LATE_CONSTRAINTS, MANDATORY
from .network.graph import LINK_COLUMNS, loop_members
from .network.recalculation import CalendarAxes, Recalculation
from .options import FLOAT_TYPE, Options, collapses_early_expected_finish
from .results import LINK_COLS, RESULT_COLS, Schedule

__all__ = [
    "ASSIGNMENT_FIELDS",
    "FIELDS",
    "LINK_COLS",
    "RESULT_COLS",
    "EARLY_CONSTRAINTS",
    "FLOAT_TYPE",
    "LATE_CONSTRAINTS",
    "LINK_COLUMNS",
    "MANDATORY",
    "MAX_HOURS",
    "NOT_READ",
    "CalendarAxes",
    "CriticalPathTest",
    "CycleError",
    "Options",
    "Recalculation",
    "Schedule",
    "ScheduleError",
    "axis_date_range",
    "collapses_early_expected_finish",
    "compare_assignments",
    "compare_with_stored",
    "critical_path_test",
    "driving_on_p6_dates",
    "early_dates",
    "has_same_inputs",
    "loop_members",
    "schedule",
]
