"""What "critical" means in an update, in words.

Example: a project whose critical path type is total float with a threshold of 0 h gives
"Open tasks (LOE and milestones included) total float ≤ 0 h".
"""

from __future__ import annotations

from ....xer import Snapshot


def critical_definition(snapshot: Snapshot, default_days: float) -> str:
    """Return what ``is_critical`` counts in this update (xer/model/content/activities.py).

    The project's critical path type (PROJECT.critical_path_type): longest path, or total float <=
    threshold (PROJECT.critical_drtn_hr_cnt, else ``default_days``, the Settings the file was read with).
    """
    options = snapshot.options
    if options.get("critical_path_type") == "CT_DrivPath":
        rule = "on the longest path (P6 Longest Path flag)"
    elif options.get("critical_float_hr") is not None:
        rule = f"total float ≤ {options['critical_float_hr']:g} h"
    else:
        rule = f"total float ≤ {default_days:g} d"
    return f"Open tasks (LOE and milestones included) {rule}"
