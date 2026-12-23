"""Texts the pages show next to a figure, a chart or a table.

``schedule_reading`` and ``es_min_max_reading`` put the figures of a section of the Earned value page
into one paragraph. Nothing here computes: the texts name what the analysis modules compute.
"""

from __future__ import annotations

TSPI_HOLDS, TSPI_CATCH_UP = 1.00, 1.10  # Lipke: up to 1.00 the date holds; above 1.10 it is rarely caught up


def schedule_reading(
    gap_d: float | None,
    plan_reached: str,
    pace_4w: float | None,
    pace_all: float | None,
    finish_4w: str,
    finish_all: str,
    plan_finish: str,
    tspi: float | None,
) -> str:
    """Put the Earned Schedule figures of an update into one paragraph, in the order a reader asks.

    Where the project stands, at what pace, whether it ends on the planned finish. Dates come formatted; a
    figure missing leaves its sentence out. The only judgement is Lipke's TSPI band, which the TSPI help cites.
    """
    sentences = [
        _standing(gap_d, plan_reached),
        _pace(pace_4w, pace_all),
        _forecasts(finish_4w, finish_all),
        _tspi(tspi, plan_finish),
    ]
    return " ".join(sentence for sentence in sentences if sentence)


def _standing(gap_d: float | None, plan_reached: str) -> str:
    """Where the project stands on its plan, from the time gap in calendar days."""
    if gap_d is None:
        return "Every planned hour is earned."
    if round(gap_d) == 0:
        return f"On plan: the plan reached is the status date ({plan_reached})."
    side = "behind" if gap_d < 0 else "ahead of"
    return f"{abs(gap_d):.0f} calendar days {side} the plan: the work done was planned for {plan_reached}."


def _pace(pace_4w: float | None, pace_all: float | None) -> str:
    """Compare the pace of the last four weeks with the pace since the first update; empty without both."""
    if pace_4w is None or pace_all is None:
        return ""
    trend = "slower than" if pace_4w < pace_all else "faster than" if pace_4w > pace_all else "the same as"
    return f"Pace over the last 4 weeks {pace_4w:.2f}, {trend} since the first update ({pace_all:.2f})."


def _forecasts(finish_4w: str, finish_all: str) -> str:
    """When the plan ends at each pace; empty without either forecast."""
    forecasts = [
        f"at the recent pace on {finish_4w}" if finish_4w else "",
        f"at the overall pace on {finish_all}" if finish_all else "",
    ]
    forecasts = [text for text in forecasts if text]
    return "The plan ends " + " and ".join(forecasts) + "." if forecasts else ""


def _tspi(tspi: float | None, plan_finish: str) -> str:
    """Read the pace the planned finish needs on Lipke's band; empty once the planned finish is passed."""
    if tspi is None:
        return ""
    if tspi <= TSPI_HOLDS:
        verdict = "the date holds"
    elif tspi <= TSPI_CATCH_UP:
        verdict = "it can be caught up"
    else:
        verdict = "it is rarely caught up (Lipke)"
    return f"Ending on the planned finish ({plan_finish}) needs a pace of {tspi:.2f}: {verdict}."


NO_ES_MIN = "No ESmin: no task below 100 % holds a baseline total float."
NO_ES_MAX = "No ESmax: no task is above 0 %."


def es_min_max_reading(
    es_min_wd: float | None,
    es_min_task: str,
    finish_at_es_min: str,
    es_max_wd: float | None,
    es_max_task: str,
    finish_at_es_max: str,
    is_es_min_finish_earlier: bool = False,
) -> str:
    """Put ESmin, ESmax and their finishes into one paragraph: the most delayed path, then the most advanced.

    Dates and task names come formatted; a finish not forecast comes empty, a figure not computed None.
    The bounds are the article's words (Ballesteros-Pérez et al. 2019), given only with both finishes.
    """
    sentences = [
        _path("most delayed", es_min_wd, es_min_task, finish_at_es_min, NO_ES_MIN),
        _path("most advanced", es_max_wd, es_max_task, finish_at_es_max, NO_ES_MAX),
    ]
    if finish_at_es_min and finish_at_es_max:
        sentences.append(
            "In the article the first finish is on average an upper bound of the project duration, the second a "
            "lower bound."
        )
        if is_es_min_finish_earlier:
            sentences.append("Here the first is the earlier of the two.")
    return " ".join(sentences)


def _path(name: str, position_wd: float | None, task: str, finish: str, missing: str) -> str:
    """Where one path stands on the baseline and the finish it forecasts; ``missing`` without a position."""
    if position_wd is None:
        return missing
    standing = f"The {name} path, set by {task}, stands at {position_wd:.1f} wd on the baseline"
    if not finish:
        return f"{standing}, at or past the plan finish: it forecasts no finish."
    return f"{standing}: if what is left goes as planned, the plan ends on {finish}."
