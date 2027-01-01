"""Draw the trend charts of the pages and reports.

The question: how does the schedule move from one update to the next?

Each function named build_... takes a table the analyses computed, one row per update as a rule, and returns a
Plotly figure. Nothing about the schedule is computed here: the figure places values and writes them.

Worked example, the S-curve: at the status date the update holds PV 1,000 h and EV 900 h, for a BAC of
4,000 h. ``build_scurve`` joins the two points by a vertical mark labelled "SV -100 h", red because EV is
under PV. With ``percent`` the same mark reads "SV -2.5 % of BAC".

Read in this order:

1. ``style.py``: the colours, and the house style every figure goes through;
2. ``end_labels.py``: the labels written where lines end, without covering one another;
3. ``scurve.py`` and ``index_trend.py``: earned value;
4. ``milestones.py``: the milestone trend analysis;
5. ``activity.py``: one activity across the updates;
6. ``finish.py``: the project finish across the updates, and what moved it;
7. ``ppc.py``: the commitments kept each week;
8. ``metric_trend.py``: one check of a standard across the updates.
"""

from .activity import build_activity_dates, build_activity_float, build_activity_history, link_text
from .finish import build_finish_trend, build_half_step, build_slip_trend
from .index_trend import build_index_trend
from .metric_trend import build_metric_trend
from .milestones import build_mta
from .ppc import PPC_TARGET, build_ppc
from .scurve import SCURVE_PX, build_scurve
from .style import ACCENT, FONT_FAMILY, INDEX_ALERT, NEUTRAL, SERIES, STATUS, TEXT

__all__ = [
    "ACCENT",
    "FONT_FAMILY",
    "INDEX_ALERT",
    "NEUTRAL",
    "PPC_TARGET",
    "SCURVE_PX",
    "SERIES",
    "STATUS",
    "TEXT",
    "build_activity_dates",
    "build_activity_float",
    "build_activity_history",
    "build_finish_trend",
    "build_half_step",
    "build_index_trend",
    "build_metric_trend",
    "build_mta",
    "build_ppc",
    "build_scurve",
    "build_slip_trend",
    "link_text",
]
