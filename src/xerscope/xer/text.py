"""How xerscope compares two texts of a file: case and accents ignored."""

from __future__ import annotations

import unicodedata

import pandas as pd


def fold(text) -> str:
    """Lower-case without accents, for matching: "Béton" gives "beton"."""
    text = "" if text is None or (not isinstance(text, str) and pd.isna(text)) else str(text)
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
