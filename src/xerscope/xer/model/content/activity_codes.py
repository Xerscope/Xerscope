"""P6 activity codes: the values of each code type, and which value each activity is assigned.

Example: a global code type "Phase" and a project one of the same name are labelled "Phase (global)" and
"Phase (project)".
"""

from __future__ import annotations

import pandas as pd

from ...parser import RawXer
from ..cells import to_number

CODE_VALUE_COLUMNS = ["code_type", "code_id", "parent_id", "value", "name", "seq", "type_name"]
TASK_CODE_COLUMNS = ["task_code", "code_type", "code_id"]
CODE_TYPE_SCOPES = {"AS_Global": "global", "AS_EPS": "EPS", "AS_Project": "project"}


def activity_codes(raw: RawXer, tasks: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return ``code_values`` and ``task_codes`` of the project's activities.

    ``task_codes``: one row per activity and value. ``code_values``: every value of the types those rows
    use, parents included, ordered as in P6 (type, then ``seq_num``); ``code_type`` is the type's label
    unique in the file, ``type_name`` its P6 name, which two types may share. Rows naming an unknown
    task, value or type are left out. Tables and columns: docs/formulas.md, "1.1 Inputs".
    """
    types, values, links = raw.table("ACTVTYPE"), raw.table("ACTVCODE"), raw.table("TASKACTV")
    if not _has_code_tables(types, values, links):
        return pd.DataFrame(columns=CODE_VALUE_COLUMNS), pd.DataFrame(columns=TASK_CODE_COLUMNS)
    types = types.drop_duplicates("actv_code_type_id")
    label = _code_type_labels(types)
    values = values.assign(code_type=values["actv_code_type_id"].map(label)).dropna(subset=["code_type"])
    type_of_value = values.drop_duplicates("actv_code_id").set_index("actv_code_id")["actv_code_type_id"]
    task_codes = _task_codes(tasks, links, type_of_value, label)
    used_types = set(task_codes["code_id"].map(type_of_value))
    used_values = values[values["actv_code_type_id"].isin(used_types)]
    return _code_values(used_values, types), task_codes


def _has_code_tables(types: pd.DataFrame, values: pd.DataFrame, links: pd.DataFrame) -> bool:
    """Whether the three tables hold rows and the columns that tie them."""
    needed = (
        (types, {"actv_code_type_id", "actv_code_type"}),
        (values, {"actv_code_id", "actv_code_type_id", "short_name"}),
        (links, {"task_id", "actv_code_id"}),
    )
    return all(not table.empty and columns <= set(table.columns) for table, columns in needed)


def _task_codes(tasks: pd.DataFrame, links: pd.DataFrame, type_of_value: pd.Series, label: pd.Series) -> pd.DataFrame:
    """Return the TASKACTV rows of the project's activities; the type of a row is the value's own."""
    code_of_task = tasks.drop_duplicates("task_id").set_index("task_id")["task_code"]
    assigned = pd.DataFrame(
        {
            "task_code": links["task_id"].map(code_of_task),
            "code_type": links["actv_code_id"].map(type_of_value).map(label),
            "code_id": links["actv_code_id"],
        }
    )
    assigned = assigned.dropna()
    return assigned.drop_duplicates().reset_index(drop=True)


def _code_values(values: pd.DataFrame, types: pd.DataFrame) -> pd.DataFrame:
    """Return the ACTVCODE rows under the names of ``CODE_VALUE_COLUMNS``, in P6's order."""
    type_name = types.set_index("actv_code_type_id")["actv_code_type"]
    blank = pd.Series("", index=values.index)
    zero = pd.Series(0, index=values.index)
    code_values = pd.DataFrame(
        {
            "code_type": values["code_type"],
            "code_id": values["actv_code_id"],
            "parent_id": values.get("parent_actv_code_id", blank).fillna(""),
            "value": values["short_name"],
            "name": values.get("actv_code_name", values["short_name"]),
            "seq": to_number(values.get("seq_num", zero)).fillna(0),
            "type_name": values["actv_code_type_id"].map(type_name),
        }
    )
    code_values = code_values.drop_duplicates("code_id").sort_values(["code_type", "seq", "value"])
    return code_values.reset_index(drop=True)


def _code_type_labels(types: pd.DataFrame) -> pd.Series:
    """Return the label of each code type, by ``actv_code_type_id``.

    A type is identified by its id: P6 does not make ``actv_code_type`` unique across scopes
    (``actv_code_type_scope``), so a global "Phase" and a project "Phase" are two types.
    """
    names = types.set_index("actv_code_type_id")["actv_code_type"]
    written_scope = types.get("actv_code_type_scope", pd.Series("", index=types.index)).fillna("")
    scope_names = written_scope.map(_scope_name)
    scopes = pd.Series(scope_names.to_numpy(), index=names.index)
    labels = {type_id: _label_of_type(type_id, names, scopes) for type_id in names.index}
    return pd.Series(labels, dtype=object)


def _scope_name(written: str) -> str:
    return CODE_TYPE_SCOPES.get(written, written)


def _label_of_type(type_id: str, names: pd.Series, scopes: pd.Series) -> str:
    """Return the name when no other type has it, else the name and its scope ("Phase (global)").

    The id is added when two types share name and scope ("Phase (project, 702)").
    """
    name, scope = names[type_id], scopes[type_id]
    same_name = names == name
    if same_name.sum() == 1:
        return name
    if scope and (same_name & (scopes == scope)).sum() == 1:
        return f"{name} ({scope})"
    return f"{name} ({', '.join(filter(None, [scope, type_id]))})"
