"""Block 4 of the Debug page: what the P6 standard asks of each check, on the tabs of P6's dialog.

The user asks with which targets and options the checks ran. They get one row per check (its target
and x threshold), followed by one row per option of the Check Schedule dialog that applies to it.

In order: the dialog's options and tabs, then the table.
"""

from __future__ import annotations

import pandas as pd

from xerscope.analysis.quality.rules import RULES
from xerscope.analysis.quality.standards import Standard

# Check Schedule dialog options (113174) and the rule parameter that holds each (standards/p6.toml).
P6_DIALOG_OPTIONS = {
    "ignore_in_progress": "Ignore in-progress activities",
    "ignore_soft_constraints": "Ignore activities with soft constraints",
    "ignore_hard_constraints": "Ignore activities with hard constraints",
}

# The dialog's three tabs, as the P6 Professional 26 help names them (client_help 101248), each with
# its own help page: Relationships and Assignments (113174: logic, lags, relationship types, out of
# sequence, resource / cost, dangling), Dates and Durations (113175: large durations, large float,
# negative float, invalid progress dates, late activities, BEI), Constraints (113176: hard, soft).
RELATIONSHIPS, DATES, CONSTRAINTS = "Relationships and Assignments", "Dates and Durations", "Constraints"

P6_TABS = {
    "P6-01": RELATIONSHIPS,
    "P6-02": CONSTRAINTS,
    "P6-03": CONSTRAINTS,
    "P6-04": DATES,
    "P6-05": RELATIONSHIPS,
    "P6-06": DATES,
    "P6-07": RELATIONSHIPS,
    "P6-08": RELATIONSHIPS,
    "P6-09": RELATIONSHIPS,
    "P6-10a": DATES,
    "P6-10b": DATES,
    "P6-11": RELATIONSHIPS,
    "P6-12": DATES,
    "P6-13": DATES,
    "P6-14": DATES,
    "P6-15": RELATIONSHIPS,
    "P6-16": RELATIONSHIPS,
    "P6-17": RELATIONSHIPS,
}


def check_parameters(standard: Standard) -> pd.DataFrame:
    """Return the targets, the x threshold and the dialog options of the P6 standard.

    Each check is on its dialog tab; an option reads "checked" or "unchecked" as the standard sets it.
    """
    rows = []
    for metric in standard.metrics:
        params = {**RULES[metric.rule].params, **metric.params}
        tab = P6_TABS.get(metric.id, "")
        rows.append(
            {
                "tab": tab,
                "check": f"{metric.id} · {metric.name}",
                "target": metric.threshold_label,
                "x_hours": params.get("limit_hours"),
            }
        )
        rows += _option_rows(tab, metric.id, params)
    return pd.DataFrame(rows)


def _option_rows(tab: str, metric_id: str, params: dict) -> list[dict]:
    """Return one row per dialog option the check's rule has."""
    return [
        {
            "tab": tab,
            "check": f"{metric_id} · {option}",
            "target": "checked" if params[key] else "unchecked",
            "x_hours": None,
        }
        for key, option in P6_DIALOG_OPTIONS.items()
        if key in params
    ]
