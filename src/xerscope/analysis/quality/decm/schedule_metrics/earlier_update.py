"""The update "a status period ago" that the metrics about change compare the schedule with."""

from __future__ import annotations

import pandas as pd

# 06A504a / 06A504b / 06A506c: an update is compared with the one a period older; decm.toml repeats it.
STATUS_PERIOD_DAYS = 28


def update_a_period_ago(context, status_period_days: float):
    """Return the latest update whose status date is at least one status period before this one, or None.

    Counted in calendar days; the clock time of the two status dates is left aside.
    """
    store, snapshot = context.store, context.snapshot
    if store is None or snapshot.data_date is None:
        return None
    cutoff = snapshot.data_date.normalize() - pd.Timedelta(days=status_period_days)
    earlier = [update for update in store if update.data_date is not None and update.data_date.normalize() <= cutoff]
    return earlier[-1] if earlier else None
