"""CSV cells a spreadsheet would run as a formula (CWE-1236), neutralised before any CSV leaves.

Every CSV xerscope writes goes through :func:`csv_safe`: the Power BI tables (``export.py``),
``check --out`` / ``--flagged`` and the other CLI CSVs (``cli.common.write_csv``), the page downloads
(``app/page/downloads.py``, ``app/views/health.py``) and the anonymised tables (``anonymize/``). The
text in those cells comes from the XER file, and a crafted file must not run in the reader's
spreadsheet. The Power BI CSVs are covered too: Power BI itself does not evaluate formulas, but
the same files are opened in Excel. A reader that wants the raw text strips the apostrophe
(Excel: Data > Text to Columns, or read the Parquet export, which is untouched).
"""

from __future__ import annotations

import re

import pandas as pd

# OWASP CSV injection guidance: a cell starting with = + - @, or a full-width form of one, is read as a
# formula by Excel and LibreOffice, and a spreadsheet may split the file on ";", tab or a line break.
# One match is a whole run of blanks, control characters and ";" before a sign: the look-behind keeps a
# match from starting inside a run, so a long run is read once.
_RUN_THEN_SIGN = re.compile("(?<![\\x00-\\x20\\x7f;])([\\x00-\\x20\\x7f;]*)([=+\\-@\uff1d\uff0b\uff0d\uff20])")
# Most cells hold nothing to change and are left at once: no start of FORMULA_STARTS, no sign after a
# blank, a control character or ";". The pattern opens on the sign, which the engine finds quickly.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\uff1d", "\uff0b", "\uff0d", "\uff20")
_SIGN_AFTER_BLANK = re.compile("[=+\\-@\uff1d\uff0b\uff0d\uff20](?<=[\\x00-\\x20\\x7f;].)")


def _quoted_sign(match: re.Match[str]) -> str:
    """The run and its sign, with ``'`` before the sign when a cell starts there."""
    run, sign = match.groups()
    starts_a_cell = match.start() == 0 or any(separator in run for separator in ";\t\r\n")
    return f"{run}'{sign}" if starts_a_cell else match.group()


def neutralised_label(label: object) -> object:
    """A cell, index value, index name or column header as it is written: ``'`` before each formula
    sign that starts the text or follows ``;``, a tab or a line break, past any blanks, and in front
    of a text starting with a tab or a carriage return. Anything but a ``str`` as it is (ADR-0023)."""
    if not isinstance(label, str) or not (label.startswith(FORMULA_STARTS) or _SIGN_AFTER_BLANK.search(label)):
        return label
    safe = _RUN_THEN_SIGN.sub(_quoted_sign, label)
    return "'" + safe if label.startswith(("\t", "\r")) else safe


def is_formula_text(value: object) -> bool:
    """Whether the value is a text that :func:`neutralised_label` changes."""
    return isinstance(value, str) and neutralised_label(value) != value


def neutralised_labels(labels: pd.Index) -> pd.Index:
    """The index or the column headers, neutralised as the cells are (ADR-0023): the name of each
    level and every text value. A numeric or date index keeps its values and dtype."""
    if isinstance(labels, pd.MultiIndex):
        levels = [neutralised_labels(labels.get_level_values(level)) for level in range(labels.nlevels)]
        return pd.MultiIndex.from_arrays(levels)
    name = neutralised_label(labels.name)
    if labels.dtype != object and labels.dtype != "string":
        return labels.rename(name)
    return labels.map(neutralised_label).rename(name)


def csv_safe(frame: pd.DataFrame) -> pd.DataFrame:
    """The frame with every ``str`` cell, index value, index name and column header neutralised by
    :func:`neutralised_label` (ADR-0023: with ``index=True`` they are cells of the file too). Only
    text changes: numeric and date columns keep their values and dtype."""
    out = frame.copy()
    for column in out.columns:
        values = out[column]
        if values.dtype != object and values.dtype != "string":
            continue
        hit = values.map(is_formula_text).astype(bool)
        if hit.any():
            out[column] = values.where(~hit, values.map(neutralised_label))
    out.index = neutralised_labels(out.index)
    out.columns = neutralised_labels(out.columns)
    return out
