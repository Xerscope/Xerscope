"""The names a sentence can refer to in one update: the file's own labels."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import pandas as pd

from ...xer import Snapshot
from ...xer.user_field_values import is_user_field
from ..schedule.wbs import ROOT
from .lexicon import Lexicon
from .text import tokens, words_of

# the source columns of the file's labels (XER table.field): a variant group never crosses one
WBS_COLUMNS = ("PROJWBS.wbs_short_name", "PROJWBS.wbs_name")
RESOURCE_COLUMNS = ("RSRC.rsrc_short_name", "RSRC.rsrc_name")
CODE_COLUMNS = ("ACTVTYPE.actv_code_type", "ACTVCODE.short_name", "ACTVCODE.actv_code_name")
NAME_COLUMN = "TASK.task_name"


@dataclass(frozen=True)
class Vocabulary:
    """WBS nodes, activity-code values, resources, the words of the activity names.

    Built once per update by ``vocabulary``."""

    wbs: Mapping[str, str]  # wbs_id -> "CIV · Civil works" (code and name)
    codes: Mapping[str, tuple[str, str, str]] = field(default_factory=dict)  # code_id -> (type, value, name)
    resources: Mapping[str, tuple[str, str]] = field(default_factory=dict)  # rsrc_id -> (short name, name)
    words: frozenset[str] = frozenset()  # every folded word of the Activity IDs and names
    lexicon: Lexicon = field(default_factory=dict)  # trade words read as one (load_lexicon)
    # the Activity IDs holding a digit, as the sentence's tokens spell them -> the ID: an ID said
    # is that activity exactly ("C3020", never "C30201")
    ids: Mapping[tuple[str, ...], str] = field(default_factory=dict)
    data_date: pd.Timestamp | None = None  # what "this week", "next month" count from
    # the file's own variants, grouped within one source column ("PROJWBS.wbs_name", ...): a
    # word of a column is read as the other words of its group in that column only
    variants: Mapping[str, Lexicon] = field(default_factory=dict)


def vocabulary(
    snapshot: Snapshot,
    nodes: pd.DataFrame | None = None,
    lexicon: Lexicon | None = None,
    variants: Mapping[str, Lexicon] | None = None,
) -> Vocabulary:
    """The names of ``snapshot``; ``nodes`` is ``analysis.schedule.wbs.tree`` (``wbs_id``, ``wbs_code``, ``wbs_name``),
    ``snapshot.wbs`` when not given. The project node and the synthetic root are left out.
    ``lexicon``: the company's trade words (``load_lexicon``), none by default. ``variants``: the
    groups of each source column (``generated.lexicons``)."""
    return Vocabulary(
        wbs=wbs_labels(snapshot.wbs if nodes is None else nodes),
        codes=code_values(snapshot),
        resources=resource_names(snapshot),
        words=name_words(snapshot.activities),
        lexicon=lexicon or {},
        ids=activity_ids(snapshot.activities),
        data_date=snapshot.data_date,
        variants=dict(variants or {}),
    )


def activity_ids(activities: pd.DataFrame) -> dict[tuple[str, ...], str]:
    """The Activity IDs that hold a digit, keyed by their tokens ("EL-100" -> ("el", "100"))."""
    codes = activities["task_code"].dropna().astype(str)
    return {tuple(tokens(code)): code for code in codes if any(c.isdigit() for c in code) and tokens(code)}


def wbs_labels(frame: pd.DataFrame) -> dict[str, str]:
    """wbs_id -> "CODE · name", the project node and the synthetic root left out."""
    codes_column = "wbs_code" if "wbs_code" in frame else "wbs_short_name"
    flags = frame["proj_node_flag"] if "proj_node_flag" in frame else pd.Series("N", index=frame.index)
    labels = {}
    for wbs_id, code, name, flag in zip(frame["wbs_id"], frame[codes_column], frame["wbs_name"], flags, strict=True):
        if isinstance(wbs_id, str) and wbs_id and wbs_id != ROOT and flag != "Y":
            labels[wbs_id] = " · ".join(s for s in (code, name) if isinstance(s, str) and s)
    return labels


def code_values(snapshot: Snapshot) -> dict[str, tuple[str, str, str]]:
    """code_id -> (type, value, description) of the file's Activity Codes.

    The user defined fields are left out: their free text would change what a sentence finds."""
    values = snapshot.code_values[~is_user_field(snapshot.code_values["code_id"])]
    if values.empty:
        return {}
    rows = zip(values["code_id"], values["code_type"], values["value"], values["name"], strict=True)
    return {code_id: (str(kind), str(value), "" if pd.isna(name) else str(name)) for code_id, kind, value, name in rows}


def resource_names(snapshot: Snapshot) -> dict[str, tuple[str, str]]:
    """rsrc_id -> (short name, name) of the resources assigned in the file."""
    assigned = snapshot.assignments
    if assigned.empty or "rsrc_id" not in assigned:
        return {}
    named = assigned.dropna(subset=["rsrc_id"]).drop_duplicates("rsrc_id")
    rows = zip(named["rsrc_id"], named["rsrc_short_name"], named["rsrc_name"], strict=True)
    return {
        rsrc_id: ("" if pd.isna(short) else str(short), "" if pd.isna(name) else str(name))
        for rsrc_id, short, name in rows
        if isinstance(rsrc_id, str) and rsrc_id
    }


def name_words(activities: pd.DataFrame) -> frozenset[str]:
    """Every folded word (2+ characters) of the Activity IDs and names."""
    text = " ".join(activities["task_code"].astype(str)) + " " + " ".join(activities["task_name"].astype(str))
    return frozenset(w for w in words_of(text) if len(w) > 1)
