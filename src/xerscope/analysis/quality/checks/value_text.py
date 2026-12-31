"""The text of a value shown beside its verdict: it never reads on the wrong side of the target.

Example: a target "< 5%" and a value of 4.96 %. One decimal would write "5.0 %" beside "pass": one more
decimal is written, "4.96 %" (docs/formulas.md §1.5).
"""

from __future__ import annotations

from collections.abc import Callable

from ..standards import Metric


def fmt_value(value: float | None, unit: str, metric: Metric | None = None) -> str:
    """Return the text of a value.

    With its ``metric``, a % or ratio is written on the side of the target the value is on
    (docs/formulas.md §1.5).
    """
    if value is None:
        return "–"
    verdict = metric.evaluate if metric else lambda _: None
    if unit == "%":
        return f"{text_on_the_side_of(value, 1, verdict)} %"
    if unit == "ratio":
        return text_on_the_side_of(value, 2, verdict)
    if unit == "pass/fail":
        return "pass" if value >= 1 else "fail"
    return f"{value:g}"


def text_on_the_side_of(value: float, decimals: int, verdict: Callable[[float], object]) -> str:
    """Return ``value`` with ``decimals`` decimals, or more (six at most), so that it keeps its verdict.

    Decimals are added as long as ``verdict`` says of the number written something else than of the value:
    a value beside its verdict must not contradict it.
    """
    expected = verdict(value)
    for places in range(decimals, 6):
        text = f"{value:.{places}f}"
        if verdict(float(text)) == expected:
            return text
    return f"{value:.6f}"
