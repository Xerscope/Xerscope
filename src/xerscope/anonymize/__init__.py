"""Anonymised copies of XER exports and of the tables the app lets you download.

Built for sharing: a copy carries no name, code, user or free text of the original, and P6
(and xerscope) compute the same dates, floats and checks on it, save one: costs are written 0, so DCMA-10
reads a task loaded by cost alone as not loaded.

Worked example. A file holds the activities E1010 and C3050. Under the session key, the new code of an
activity is "XA" and the first 12 hex digits of HMAC-SHA256(key, "A:E1010"). Under the key made of the
number 488 (32 bytes), those digits are 69C305070C59: XA69C305070C59 would spell "C3050", the other
activity, so the code is drawn again from "A:E1010:1": XA109BA964666F. The task_name becomes "Activity
XA109BA964666F", and both read the same in every file and download made from this set of files. A code
drawn again depends on the files read: under the same key, a set without C3050 gives E1010 the first draw,
XA69C305070C59.

Read in this order: ``anonymizer.py`` (``Anonymizer.from_raws``, one per set of files), ``originals.py``
(what must not come out), ``columns.py`` (what happens to each column), ``new_codes.py``, then one file
per output: ``xer_copy.py`` (the XER), ``shown_tables.py`` (the pages' tables), ``debug_tables.py`` (the
Debug page). ``leak_check.py`` is what every output passes before it is handed out. ``session.py`` holds
what one ``Anonymizer`` remembers.
"""

from .anonymizer import Anonymizer
from .columns import (
    CALENDAR_WORDS,
    CODE_VALUE_COLUMNS,
    CODES,
    DRAWS,
    GENERIC_FILE_STEMS,
    GENERIC_HEADER,
    GUIDS,
    HIDDEN,
    KEEP,
    LABELS,
    MONEY,
    MONEY_COLUMNS,
    NOT_AN_ID,
    NOT_SEARCHED,
    OWN_WORDS,
    P6_VALUE,
    PROJECT_ID_COLUMN,
    PROJECT_ID_IN_NOTE,
    PROJECT_ID_LIST_COLUMNS,
    PROJECT_ID_LOW,
    PROJECT_ID_SPAN,
    READ_IN_ANY_CASE,
    TEXT_COLUMNS,
    UNNAMED_VALUES,
    VALUE_COLUMNS,
    WIDTH,
    is_project_id_column,
)
from .session import CodeClash, LeakError, Report

__all__ = [
    "CALENDAR_WORDS",
    "CODES",
    "CODE_VALUE_COLUMNS",
    "DRAWS",
    "GENERIC_FILE_STEMS",
    "GENERIC_HEADER",
    "GUIDS",
    "HIDDEN",
    "KEEP",
    "LABELS",
    "MONEY",
    "MONEY_COLUMNS",
    "NOT_AN_ID",
    "NOT_SEARCHED",
    "OWN_WORDS",
    "P6_VALUE",
    "PROJECT_ID_COLUMN",
    "PROJECT_ID_IN_NOTE",
    "PROJECT_ID_LIST_COLUMNS",
    "PROJECT_ID_LOW",
    "PROJECT_ID_SPAN",
    "READ_IN_ANY_CASE",
    "TEXT_COLUMNS",
    "UNNAMED_VALUES",
    "VALUE_COLUMNS",
    "WIDTH",
    "Anonymizer",
    "CodeClash",
    "LeakError",
    "Report",
    "is_project_id_column",
]
