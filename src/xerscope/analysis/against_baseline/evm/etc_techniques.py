"""The ETC technique of each WBS element, as P6 stores it: read and shown, not applied.

P6 sets per WBS element how the Estimate To Complete is computed: the remaining units, or a performance
factor (PF) with ETC = PF x (BAC - EV) (Oracle Pro 25, Earned Value tab - WBS Details). xerscope's ETC
is always the remaining units. A WBS set to "PF = 1/CPI" with BAC 80 h, EV 24 h and CPI 0.75 would give
74.7 h in P6 against the 56 h remaining shown here, so the page warns.
"""

from __future__ import annotations

import pandas as pd

from ....xer import Snapshot
from ...schedule.ev_techniques import ev_technique

# PROJWBS.ev_etc_compute_type values found in the reference files; any other value is shown as it is.
ETC_TECHNIQUES = {"EE_Rem_hr": "remaining units", "EE_PF_1": "PF = 1", "EE_PF_cpi": "PF = 1/CPI"}


def etc_settings(snapshot: Snapshot) -> pd.DataFrame:
    """Return one row per WBS element of the project (the project node left out) with its two techniques.

    EV and ETC techniques as stored (``ev_compute_type``, ``ev_etc_compute_type``, ``ev_etc_user_value``),
    their labels, and the number of activities on the element.
    """
    wbs = snapshot.wbs
    if "proj_node_flag" in wbs:
        wbs = wbs[wbs["proj_node_flag"] != "Y"]
    activities_per_wbs = snapshot.activities["wbs_id"].value_counts()
    settings = pd.DataFrame(
        {
            "wbs_code": wbs["wbs_code"],
            "ev_compute_type": wbs["ev_compute_type"],
            "ev_technique": wbs["ev_compute_type"].map(ev_technique),
            "ev_etc_compute_type": wbs["ev_etc_compute_type"],
            "etc_technique": wbs["ev_etc_compute_type"].map(etc_technique),
            "ev_etc_user_value": wbs["ev_etc_user_value"],
            "activities": wbs["wbs_id"].map(activities_per_wbs).fillna(0).astype(int),
        }
    )
    return settings.reset_index(drop=True)


def etc_technique(code: object) -> str:
    """Return the label of a PROJWBS.ev_etc_compute_type code; an unknown code as it is, a blank one "(blank)"."""
    text = str(code or "").strip()
    return ETC_TECHNIQUES.get(text, text or "(blank)")


def uses_pf(code: object) -> bool:
    """Tell whether a WBS with this code computes its ETC with a performance factor.

    Oracle: PF = 1, 1/CPI, 1/(CPI x SPI) or entered.
    """
    return str(code or "").strip().startswith("EE_PF")


def settings_using_pf(settings: pd.DataFrame) -> pd.DataFrame:
    """Return the rows of ``etc_settings`` whose WBS element computes its ETC with a performance factor."""
    return settings[settings["ev_etc_compute_type"].map(uses_pf)]


def etc_technique_counts(settings: pd.DataFrame) -> pd.DataFrame:
    """Return the WBS elements and activities per ETC technique, from ``etc_settings``."""
    by_technique = settings.groupby(["ev_etc_compute_type", "etc_technique"], as_index=False)
    counts = by_technique.agg(wbs=("wbs_code", "size"), activities=("activities", "sum"))
    ranked = counts.sort_values(["wbs", "etc_technique"], ascending=[False, True])
    return ranked.reset_index(drop=True)
