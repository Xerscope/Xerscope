"""What reading a file said about it, one line each, kept apart from the file it came from.

A line holds its category, its message without the file name, the file and, when the message counts
rows of the file, that count. Two files that say the same thing then give the same message, which the
series groups (``store.SnapshotStore.messages``); ``str()`` writes the line as it always read:
"file: message (N rows)".
"""

from __future__ import annotations

from dataclasses import dataclass

# The fixed list of categories, in the order the Messages page lists them.
CALENDARS = "calendars"  # a calendar read, repaired or completed from its base
CODES = "codes"  # a P6 code in another case, or no P6 code at all
DATES = "dates"  # a date unreadable, time-zoned, or a status date taken elsewhere
VALUES = "values"  # a number unreadable, unbounded or out of range
STRUCTURE = "structure"  # keys, tables, columns, projects of the file
LIMITS = "limits"  # what xerscope reads differently from P6 (calendar.LIMIT_MARK)
CATEGORIES = (CALENDARS, CODES, DATES, VALUES, STRUCTURE, LIMITS)


def counted_rows(rows: int) -> str:
    """``1 row`` or ``N rows``."""
    return "1 row" if rows == 1 else f"{rows} rows"


@dataclass(frozen=True)
class LoadWarning:
    """One line of what reading ``file`` said.

    ``message`` names no file and, when ``rows`` is given, holds no row count: the same message from two
    files is then the same text.
    """

    category: str
    message: str
    file: str = ""
    rows: int | None = None

    def __str__(self) -> str:
        """Return the line as it reads: "file: message (N rows)"."""
        text = f"{self.file}: {self.message}" if self.file else self.message
        if self.rows is not None:
            text += f" ({counted_rows(self.rows)})"
        return text
