"""CSV cells a spreadsheet would run as a formula (CWE-1236), neutralised before any CSV leaves.

Every CSV xerscope writes goes through :func:`csv_safe`: the Power BI tables (``export.py``),
``check --out`` / ``--flagged`` and the other CLI CSVs (``cli._write_csv``), the page downloads
(``app/page/state.py``, ``app/views/health.py``) and the anonymised tables (``anonymize.py``). The
text in those cells comes from the XER file, and a crafted file must not run in the reader's
spreadsheet. The Power BI CSVs are covered too: Power BI itself does not evaluate formulas, but
the same files are opened in Excel. A reader that wants the raw text strips the apostrophe
(Excel: Data > Text to Columns, or read the Parquet export, which is untouched).
"""

from __future__ import annotations

import pandas as pd

# OWASP CSV injection guidance: a text cell starting with one of these is read as a formula by
# Excel and LibreOffice; a leading apostrophe makes the cell text.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def is_formula_text(value: object) -> bool:
    """Whether a spreadsheet would read this value as a formula: a ``str`` starting with ``= + - @``,
    a tab or a carriage return (ADR-0023)."""
    return isinstance(value, str) and value.startswith(FORMULA_STARTS)


def neutralised_label(label: object) -> object:
    """The index value, index name or column header with ``'`` in front when it is formula text;
    anything else (a number, a date, ``None``) as it is (ADR-0023)."""
    return "'" + label if is_formula_text(label) else label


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
    """The frame with ``'`` prefixed to every ``str`` cell starting with ``= + - @``, a tab or a
    carriage return, and to every index value, index name and column header starting so (ADR-0023:
    with ``index=True`` they are cells of the file too). Only text changes: numeric and date columns
    keep their values and dtype, and a negative number stays a number."""
    out = frame.copy()
    for column in out.columns:
        values = out[column]
        if values.dtype != object and values.dtype != "string":
            continue
        hit = values.map(is_formula_text).astype(bool)
        if hit.any():
            out[column] = values.where(~hit, "'" + values.astype(str))
    out.index = neutralised_labels(out.index)
    out.columns = neutralised_labels(out.columns)
    return out
