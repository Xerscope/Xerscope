"""The scheduling options of the project the dates depend on (P6: Schedule > Options)."""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

from ....xer import Snapshot

# "When scheduling progressed activities use"
PROGRESSED = ("retained_logic", "progress_override", "actual_dates")

# "Compute Total Float as" -> the float shown. P6's dialog writes FT_FF (finish float: late - early finish), FT_SS
# (start float: late - early start) and FT_Min (the smaller). FT_Start and FT_Total only come from imported files:
# a start float too, run to the late finish (``floats.start_float_to_late_finish``).
FLOAT_TYPE = {"FT_FF": "finish", "FT_SS": "start", "FT_Min": "min", "FT_Start": "start", "FT_Total": "start"}

# First version of P6 whose files keep the stored remaining duration when the expected finish is before the early
# start. Up to 23.12 it falls to 0; 24 and 25 are not measured (docs/cpm-evidence.md, "Early expected finish").
KEEP_EARLY_EXPECTED_FINISH_FROM = 26


def collapses_early_expected_finish(version: str) -> bool:
    """Tell whether the P6 that wrote the file brings the remaining duration to 0 for an expected finish too early.

    A version absent or unreadable keeps the rule of 23.12.
    """
    match = re.match(r"\s*(\d+)", version or "")
    return match is None or int(match.group(1)) < KEEP_EARLY_EXPECTED_FINISH_FROM


@dataclass(frozen=True)
class Options:
    """P6 scheduling options, as the tables SCHEDOPTIONS and PROJECT give them."""

    progressed: str = "retained_logic"  # one of PROGRESSED
    float_type: str = "FT_FF"  # a key of FLOAT_TYPE
    lag_calendar: str = "rcal_Successor"  # Oracle: the successor's when none is selected
    open_critical: bool = False  # "Make open-ended activities critical"
    lag_from_early_start: bool = True  # "Calculate start-to-start lag from": Early Start, else Actual Start
    use_expected_finish: bool = True
    must_finish_by: pd.Timestamp | None = None
    # "Ignore relationships to and from other projects" unchecked: the external early start and late finish P6
    # stored for the links to projects missing from the file bound the dates
    honor_external: bool = True
    # an expected finish before the early start brings the remaining duration to 0; False: it is ignored
    collapse_early_expected_finish: bool = True

    def __post_init__(self):
        """Refuse an unknown rule for progressed activities."""
        if self.progressed not in PROGRESSED:
            raise ValueError(f"progressed must be one of {PROGRESSED}")

    @classmethod
    def from_snapshot(cls, snapshot: Snapshot) -> Options:
        """Read the options of the file, P6's default for each one it leaves out."""
        export_version = (snapshot.options.get("export", {}) or {}).get("version", "")
        sched_options = snapshot.options.get("sched", {}) or {}

        def flag(key: str, default: bool) -> bool:
            value = sched_options.get(key, "")
            return default if value in ("", None) else value == "Y"

        return cls(
            progressed=snapshot.options.get("progressed", "retained_logic"),
            float_type=sched_options.get("sched_float_type") or "FT_FF",
            lag_calendar=snapshot.options.get("lag_calendar", "rcal_Successor"),
            open_critical=flag("sched_open_critical_flag", False),
            lag_from_early_start=flag("sched_lag_early_start_flag", True),
            use_expected_finish=flag("sched_use_expect_end_flag", True),
            must_finish_by=snapshot.options.get("must_finish_by"),
            honor_external=(sched_options.get("sched_outer_depend_type") or "SD_Both") == "SD_Both",
            collapse_early_expected_finish=collapses_early_expected_finish(export_version),
        )
