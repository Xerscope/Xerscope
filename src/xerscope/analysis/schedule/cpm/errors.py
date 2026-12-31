"""What the engine refuses to schedule, and the largest duration it accepts."""

from __future__ import annotations

import math

# Longest remaining duration, lag, assignment duration or asked delay the engine schedules, in hours (114 years
# of 24 h days). The model clamps such values on load, with a warning. A value within it that still lands past
# the year 2262, pandas' limit, on a sparse calendar is refused by the engine (``engine._recalculated``).
MAX_HOURS = 1e6


class ScheduleError(ValueError):
    """The snapshot cannot be scheduled; ``members`` name the activities (or links) at fault."""

    def __init__(self, message: str, members: tuple[str, ...] = ()):
        """Keep the activities at fault beside the message."""
        super().__init__(message)
        self.members = members


class CycleError(ScheduleError):
    """The logic has a loop; ``members`` are the activities on a loop, not the ones downstream of it."""


def is_bounded(hours: float) -> bool:
    """Tell whether the engine can place a duration: a finite number of at most ``MAX_HOURS``, either sign."""
    return math.isfinite(hours) and abs(hours) <= MAX_HOURS


def refuse_unbounded_delays(extra_hours: dict[str, float]) -> None:
    """Refuse a delay the engine cannot place, naming the activities to delay."""
    unbounded = sorted(task_code for task_code, delay_hr in extra_hours.items() if not is_bounded(delay_hr))
    if unbounded:
        raise ScheduleError(
            f"{len(unbounded)} activities are asked a delay that is not finite or beyond {MAX_HOURS:g} h: "
            f"{unbounded[:8]}",
            tuple(unbounded),
        )
