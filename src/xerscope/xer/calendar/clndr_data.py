"""What ``CALENDAR.clndr_data`` says: the working periods of each weekday, and of each exception date.

::

    (0||CalendarData()(
      (0||DaysOfWeek()(
        (0||1()())                                  1 = Sunday ... 7 = Saturday
        (0||2()((0||0(s|08:00|f|12:00)())(0||1(s|13:00|f|17:00)())))
        ...))
      (0||Exceptions()(
        (0||0(d|43650)())                           non-working day (Excel serial date)
        (0||1(d|43651)((0||0(s|08:00|f|12:00)())))  working day with its own hours

Here Sunday is not worked, Monday is 08:00-12:00 and 13:00-17:00, 4 July 2019 (43650) is a holiday and 5 July is
worked in the morning. Periods are kept day by day, to the minute, so working time between two dates is exact.
How each case is read, and why: docs/formulas.md, "Working time".
"""

from __future__ import annotations

from datetime import date, timedelta

from .date_range import EXCEPTION_FIRST_DATE, EXCEPTION_LAST_DATE
from .node_tree import Node, parse_nodes, read_attributes
from .periods import MINUTES_PER_DAY, Intervals, merge_periods

EXCEL_EPOCH = date(1899, 12, 30)  # day 0 of the serial dates of the exceptions
# Added to the note on a period P6's calendar dialog cannot enter (read the way MPXJ reads it: overview, "Limits").
LIMIT_MARK = "dates on this calendar may differ from P6"

Week = tuple[Intervals, ...]  # Monday .. Sunday


def parse_clndr_data(text: str, notes: list[str] | None = None) -> tuple[Week, dict[date, Intervals]] | None:
    """Return (working periods Monday..Sunday, {date: periods} exceptions) of a ``clndr_data`` blob.

    None when it holds neither a week nor exceptions; exceptions alone come with seven empty days. P6 never writes a
    malformed blob: one raises ``ValueError`` naming the fault (a malformed node, a period time that is not ``HH:MM``,
    a tree nested past ``MAX_TREE_DEPTH``, an exception dated outside ``EXCEPTION_FIRST_DATE`` ..
    ``EXCEPTION_LAST_DATE``). A period that crosses midnight adds one line to ``notes``, when given.
    """
    if not isinstance(text, str) or ("DaysOfWeek" not in text and "Exceptions" not in text):
        return None
    try:
        return _read_blob(text, notes)
    except (IndexError, RecursionError) as error:  # the text ends inside a node, or the stack is too deep
        raise ValueError(f"malformed calendar data ({type(error).__name__})") from error


def _read_blob(text: str, notes: list[str] | None) -> tuple[Week, dict[date, Intervals]] | None:
    """Return the week and the exceptions of the tree written in ``text``."""
    roots = parse_nodes(text)
    week_node = _find_node(roots, "DaysOfWeek")
    exceptions_node = _find_node(roots, "Exceptions")
    if week_node is None and exceptions_node is None:
        return None
    week = _read_week(week_node.children if week_node is not None else [], notes)
    exception_nodes = exceptions_node.children if exceptions_node is not None else []
    return week, _read_exceptions(exception_nodes, notes)


def _find_node(roots: list[Node], name: str) -> Node | None:
    """Return the first node called ``name`` in the trees, or None."""
    return next((root.find(name) for root in roots if root.find(name)), None)


def _read_week(day_nodes: list[Node], notes: list[str] | None) -> Week:
    """Return the working periods Monday..Sunday; a day without a node has none."""
    week: list[Intervals] = [()] * 7
    for day_node in day_nodes:
        if day_node.name.isdigit() and 1 <= int(day_node.name) <= 7:
            weekday = (int(day_node.name) + 5) % 7  # P6 1 = Sunday; Python 0 = Monday
            week[weekday] = _read_day(day_node, notes)
    return tuple(week)


def _read_exceptions(exception_nodes: list[Node], notes: list[str] | None) -> dict[date, Intervals]:
    """Return the working periods of each exception date; no period means a day off."""
    exceptions: dict[date, Intervals] = {}
    for exception_node in exception_nodes:
        exception_date = _read_exception_date(exception_node)
        exceptions[exception_date] = _read_day(exception_node, notes)
    return exceptions


def _read_exception_date(exception_node: Node) -> date:
    """Return the date of an exception, written as an Excel serial number in its ``d`` attribute."""
    serial = read_attributes(exception_node.attributes).get("d", "")
    if not serial.isdigit():
        raise ValueError(f"malformed exception date {serial!r}")
    first_serial = (EXCEPTION_FIRST_DATE - EXCEL_EPOCH).days
    last_serial = (EXCEPTION_LAST_DATE - EXCEL_EPOCH).days
    if not first_serial <= int(serial) <= last_serial:
        raise ValueError(
            f"exception date out of range {serial!r} (outside {EXCEPTION_FIRST_DATE}..{EXCEPTION_LAST_DATE})"
        )
    return EXCEL_EPOCH + timedelta(days=int(serial))


def _read_day(day_node: Node, notes: list[str] | None) -> Intervals:
    """Return the working periods of one day, merged."""
    periods = (_read_period(period_node, notes) for period_node in day_node.children)
    return merge_periods(period for period in periods if period)


def _read_period(period_node: Node, notes: list[str] | None) -> tuple[int, int] | None:
    """Return one working period in minutes from midnight, or None when it holds no work.

    Only an end of 00:00 means midnight at the end of the day. A period ending at its start is empty; one ending
    before it (22:00-06:00, across midnight) has an unknown meaning, counts no work and is named in ``notes``
    (docs/formulas.md, "Working time").
    """
    attributes = read_attributes(period_node.attributes)
    if "s" not in attributes or "f" not in attributes:
        raise ValueError(f"working period without start and finish {period_node.attributes!r}")
    start, end = _read_minute(attributes["s"]), _read_minute(attributes["f"])
    if end == 0:
        end = MINUTES_PER_DAY
    if end < start:
        _note_crossing_midnight(attributes["s"], attributes["f"], notes)
        return None
    return (start, end) if end > start else None


def _read_minute(text: str) -> int:
    """Return the minutes from midnight of a time ``HH:MM``, at most 24:00; anything else is a malformed period."""
    hours, colon, minutes = text.partition(":")
    if not (colon and hours.isdigit() and minutes.isdigit() and int(hours) <= 24 and int(minutes) < 60):
        raise ValueError(f"malformed working period time {text!r}")
    return min(int(hours) * 60 + int(minutes), MINUTES_PER_DAY)


def _note_crossing_midnight(start_text: str, end_text: str, notes: list[str] | None) -> None:
    """Add to ``notes``, once, that a period crossing midnight counts no work."""
    note = f"working period {start_text}-{end_text} crosses midnight: no work counted; {LIMIT_MARK}"
    if notes is not None and note not in notes:
        notes.append(note)
