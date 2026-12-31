"""The calculation sheet written for a built-in check: ``sheets/<standard>/<id>.md``."""

from __future__ import annotations

from importlib.resources import files

from ..standards import Metric, builtin_standards


def sheet(standard_id: str, metric: Metric) -> str | None:
    """Return the calculation sheet of a built-in metric, None when there is none.

    None too when ``metric`` is not the built-in one (an uploaded standard reusing the id).
    """
    if not _is_built_in(standard_id, metric):
        return None
    path = files("xerscope") / "sheets" / standard_id / f"{metric.id}.md"
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _is_built_in(standard_id: str, metric: Metric) -> bool:
    """Return whether the built-in standard of this id has this metric, with the same rule."""
    builtin = builtin_standards().get(standard_id)
    if builtin is None or metric.id not in {known.id for known in builtin.metrics}:
        return False
    return builtin[metric.id].rule == metric.rule
