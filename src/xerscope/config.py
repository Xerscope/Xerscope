"""Tunable defaults. Thresholds that come from a standard live in standards/*.toml."""

from dataclasses import dataclass

DATE_FMT = "%Y-%m-%d"
DATETIME_FMT = "%Y-%m-%d %H:%M"  # P6's own XER and screen format


@dataclass(frozen=True)
class Settings:
    default_hours_per_day: float = 8.0  # used when a task's calendar is missing
    critical_float_days: float = 0.0  # total float <= this => critical
    near_critical_float_days: float = 10.0  # near critical: colours, Gantt filter, Ask field; no check reads it
    table_filter_min_rows: int = 10  # app tables with more rows than this get column filters
    lookahead_weeks: float = 6.0  # Delay analysis: revisions starting within this many weeks are make-ready work
    site_item_max_open_days: int = 14  # an older open Dalux item on the longest path is an alert (ADR-0037)
    # Remote stack, a reader's sign-in (ADR-0031; OWASP ASVS 5.0.0 7.3.1 and 7.3.2, within NIST SP 800-63B-4
    # AAL2's 1 h inactivity and 24 h): 30 min lets a schedule review in a meeting hold, 8 h a working day
    sign_in_idle_minutes: float = 30.0
    sign_in_max_hours: float = 8.0


DEFAULT_SETTINGS = Settings()
