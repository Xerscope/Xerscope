"""The earned value technique of each WBS node and the Performance % Complete it gives its activities.

P6 holds the technique on the WBS node (``PROJWBS.ev_compute_type``). The percentage is read from one update
alone: earned value (``evm.earned``) and the hours earned in a week (``progress.progress_delta``) both use it.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ...xer import Snapshot

# PROJWBS.ev_compute_type -> technique key. Only EC_Cmp_pct is read from P6 exports (the reference
# corpus holds no other value); the four others are the codes the tests use, to confirm on an
# export with one WBS per technique. A code outside the table is "unknown", never guessed.
EV_TECHNIQUES = {
    "EC_Cmp_pct": "activity",
    "EC_0_100": "0/100",
    "EC_50_50": "50/50",
    "EC_User_pct": "custom",
    "EC_WBS_pct": "wbs_milestones",
}
# techniques earned with the activity % complete in place of the WBS's, and listed as such
NOT_MODELLED_TECHNIQUES = ("wbs_milestones", "unknown")


def ev_technique(code: object) -> str:
    """PROJWBS.ev_compute_type -> technique key; blank = activity % complete (P6 default)."""
    text = "" if code is None or (isinstance(code, float) and np.isnan(code)) else str(code).strip()
    return "activity" if text == "" else EV_TECHNIQUES.get(text, "unknown")


def performance_pct(snapshot: Snapshot) -> pd.DataFrame:
    """Per activity (index task_code): EV technique of its WBS and Performance % Complete."""
    activities = snapshot.by_code
    if "ev_compute_type" in activities:
        technique = activities["ev_compute_type"].map(ev_technique)
    else:
        technique = pd.Series("activity", index=activities.index)
    if "ev_user_pct" in activities:
        custom_pct = pd.to_numeric(activities["ev_user_pct"], errors="coerce")
    else:
        custom_pct = pd.Series(np.nan, index=activities.index)
    done = activities["is_complete"]
    in_progress = ~done & activities["is_started"]
    # the stepped techniques: 100 once done, 0 before starting, a fixed value in between
    zero_hundred = pd.Series(np.where(done, 100.0, 0.0), index=activities.index)
    fifty_fifty = zero_hundred.mask(in_progress, 50.0)
    custom = zero_hundred.mask(in_progress, custom_pct.fillna(0.0))
    percent = activities["pct_complete"].astype(float)
    percent = percent.mask(technique == "0/100", zero_hundred)
    percent = percent.mask(technique == "50/50", fifty_fifty)
    percent = percent.mask(technique == "custom", custom)
    return pd.DataFrame({"ev_technique": technique, "perf_pct": percent.clip(0, 100)})
