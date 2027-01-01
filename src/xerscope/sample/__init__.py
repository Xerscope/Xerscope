"""The demo project as weekly XER files, one per data date, with something to find in them.

The project is progressed week by week and rescheduled, so that dates, float and logic are consistent
inside each file. Every week starts on a Monday, the first on 2026-08-31; the calendar works 7 days a
week, 8 h a day, to keep the arithmetic simple.

Worked example, the baseline (week 0, no progress). E1010 "Basic design" lasts 15 days and starts with
the project: 2026-08-31 08:00 to 2026-09-14 16:00. E1040 is linked to it start-to-start with 5 days of
lag, so it starts 2026-09-05. A crew of 2 gives E1010 a budget of 15 x 8 x 2 = 240 labour hours.

What the analysis is given to find:

- week 0: P2030 is a 60-day activity (DCMA high duration).
- week 2 onwards: E1030 progresses slowly (from week 3, when it starts), P2030 too from week 6:
  slippage, float erosion.
- week 4: C3045 is added (scope change).
- week 5: 10 days are added to what remains of P2030 (vendor delay): the hard constraint of X4050
  (finish on or before) then gives negative float.
- week 6: the SS+10 link from C3050 to X4030 becomes FS (logic change); the actual finish of C3010 is
  written after the data date (invalid date).
- week 4: E1040 loses 3 days, week 6: E1020 loses 7 days: both miss the finish the previous update
  forecast (PPC below 100 %).
- always: E1040 to E1050 has a 3-day lead, K5040 has no successor (open end), K5040 and E1050 have no
  resources.
- task_id changes in every file (as after a re-import), task_code stays the same.
- labour hours: each resourced activity has a crew (1 to 4 people, 8 h a day). Budget = duration x
  crew, actual = days worked x crew, so slow activities burn more hours than they earn.

Read in this order: ``series.py`` (``generate``, the loop over the weeks), ``project.py`` (the
activities and links), ``progress.py`` (the work of one week), ``early_dates.py`` (what can start when),
``tables.py`` and ``task_rows.py`` (the rows of one file), ``xer_file.py`` (the file written, then its
dates replaced by those of the recalculation), ``date_texts.py`` (days as P6 writes them).
``sample_units.py``, beside this folder, repeats the project to simulate a large one.
"""

from .project import CREW, LINKS, PROJECT_CODE, PROJECT_ID, START, WBS, WBS_ID, Activity
from .series import generate

__all__ = [
    "CREW",
    "LINKS",
    "PROJECT_CODE",
    "PROJECT_ID",
    "START",
    "WBS",
    "WBS_ID",
    "Activity",
    "generate",
]
