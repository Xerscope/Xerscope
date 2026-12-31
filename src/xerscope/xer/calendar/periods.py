"""The working periods of one day: each is (start, end) in minutes from midnight.

Example: 08:00-12:00 and 13:00-17:00 are ``((480, 720), (780, 1020))``, 480 working minutes.
"""

from __future__ import annotations

from collections.abc import Iterable

Intervals = tuple[tuple[int, int], ...]  # working periods of one day, minutes from midnight
MINUTES_PER_DAY = 24 * 60


def merge_periods(periods: Iterable[tuple[int, int]]) -> Intervals:
    """Return the periods sorted, overlapping or touching ones joined, so that no minute counts twice."""
    merged: list[list[int]] = []
    for start, end in sorted(periods):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return tuple((start, end) for start, end in merged)


def count_worked_periods(periods: Intervals) -> int:
    """Return how many periods of a day hold work: those a time axis lays out."""
    return sum(end > start for start, end in periods)


def count_worked_minutes(periods: Intervals) -> int:
    """Return the working minutes of a day."""
    return sum(end - start for start, end in periods if end > start)
