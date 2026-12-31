"""The dates a time axis can hold, and the dates an exception of a calendar may have.

An axis works in nanoseconds since 1970 (``Timestamp.value``), which reach from 1677 to 2262. It opens a year before
the first exception of its calendar and runs three years after it, so an exception has to leave that room: one dated
outside ``EXCEPTION_FIRST_DATE`` .. ``EXCEPTION_LAST_DATE`` is malformed calendar data.

Example: the axis holds 22 September 1677 to 10 April 2262, so an exception may be dated from 23 September 1678
(366 days later) to 8 April 2259 (1098 days earlier).
"""

from datetime import timedelta

import pandas as pd

AXIS_MARGIN_DAYS = 366  # the axis starts a year before the first exception date
AXIS_SPAN_DAYS = 3 * 366  # and runs three years after it, then grows on demand

AXIS_FIRST_DATE = (pd.Timestamp.min + pd.Timedelta(days=1)).date()  # 1677-09-22
AXIS_LAST_DATE = (pd.Timestamp.max - pd.Timedelta(days=1)).date()  # 2262-04-10
EXCEPTION_FIRST_DATE = AXIS_FIRST_DATE + timedelta(days=AXIS_MARGIN_DAYS)
EXCEPTION_LAST_DATE = AXIS_LAST_DATE - timedelta(days=AXIS_SPAN_DAYS)
