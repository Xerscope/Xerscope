"""The two periods a report covers, a week and a month, and what each one is written with."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import month_sections, sections
from .figures import without_names
from .month import month_without_names


@dataclass(frozen=True)
class Period:
    """What writes a report of one period, from its figures (``Figures`` or ``MonthFigures``)."""

    contents: Mapping[str, Callable[[Any], sections.Content]]
    summary_sentences: Callable[[Any], list[str]]
    headline: Callable[[Any], list[tuple[str, str, str]]]
    without_names: Callable[..., Any]


PERIODS = {
    "week": Period(sections.CONTENTS, sections.summary_sentences, sections.headline, without_names),
    "month": Period(
        month_sections.MONTH_CONTENTS, month_sections.summary_sentences, month_sections.headline, month_without_names
    ),
}
