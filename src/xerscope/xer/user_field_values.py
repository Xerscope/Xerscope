"""The text user defined fields of the tasks, as rows of ``Snapshot.code_values`` and ``Snapshot.task_codes``.

A planner can keep the trade, the area or the contract in a user defined field instead of an Activity Code: its values
then filter and group the tasks the same way. Oracle, "P6 EPPM XER Import/Export Data Map Guide (Project)", v23, p. 47:
UDFTYPE (``udf_type_label`` the Title, ``table_name`` the table of the objects carrying the field,
``logical_data_type``) and UDFVALUE (``udf_type_id``, ``fk_id`` the object, ``proj_id``, ``udf_text``). Only the FT_TEXT
fields of TASK are read: a number, a date, a cost or an indicator is not offered. No public file holds a UDFVALUE table,
so this reading rests on the guide alone. The name "<title> (user defined field)" is xerscope's own.
"""

from __future__ import annotations

import pandas as pd

from .parser import RawXer
from .text import fold

USER_FIELD_ID = "udf:"  # starts the ``code_id`` of a field's value: P6's own ids are whole numbers
TYPE_COLUMNS = ["udf_type_id", "udf_type_label", "table_name", "logical_data_type"]
VALUE_COLUMNS = ["udf_type_id", "fk_id", "udf_text"]


def is_user_field(code_ids: pd.Series) -> pd.Series:
    """Tell, for each ``code_id``, whether it is a value of a user defined field and not of an Activity Code."""
    return code_ids.astype(str).str.startswith(USER_FIELD_ID).astype(bool)


def with_user_fields(
    activity_codes: tuple[pd.DataFrame, pd.DataFrame], raw: RawXer, tasks: pd.DataFrame, project_id: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return ``activity_codes`` (``code_values``, ``task_codes``), then the text user defined fields of ``tasks``.

    A value is the text without its outer blanks; a blank one is none. ``code_id`` is the field's id and the value, so
    it is the same in every update; ``name`` repeats the value. Fields and values are in alphabetical order, case and
    accents ignored. Both tables come back as they are when no such field holds a text.
    """
    values = _texts_of_tasks(raw, tasks, project_id)
    if values.empty:
        return activity_codes
    values["code_id"] = USER_FIELD_ID + values["udf_type_id"] + ":" + values["value"]
    different = values.drop_duplicates("code_id")
    order = different[["code_type", "value"]].map(fold).assign(as_written=different["value"])
    different = different.loc[order.sort_values(["code_type", "value", "as_written"]).index]
    code_values = different.assign(parent_id="", name=different["value"], seq=range(len(different)))
    of_fields = (code_values, values.drop_duplicates(["task_code", "code_id"]))
    code_values, task_codes = (
        rows[table.columns] if table.empty else pd.concat([table, rows[table.columns]])
        for table, rows in zip(activity_codes, of_fields, strict=True)
    )
    return code_values.reset_index(drop=True), task_codes.reset_index(drop=True)


def _texts_of_tasks(raw: RawXer, tasks: pd.DataFrame, project_id: str) -> pd.DataFrame:
    """Return the rows of UDFVALUE that give one of ``tasks`` a text.

    Columns: ``udf_type_id``, ``task_code``, ``value``, then the names of the field, ``code_type`` and ``type_name``.
    """
    types, values = raw.table("UDFTYPE"), raw.table("UDFVALUE")
    if not (set(TYPE_COLUMNS) <= set(types.columns) and set(VALUE_COLUMNS) <= set(values.columns)):
        return pd.DataFrame()
    if "proj_id" in values:
        values = values[values["proj_id"] == project_id]
    types = types[(types["table_name"] == "TASK") & (types["logical_data_type"] == "FT_TEXT")]
    titles = types.drop_duplicates("udf_type_id").set_index("udf_type_id")["udf_type_label"].str.strip()
    code_of_task = tasks.drop_duplicates("task_id").set_index("task_id")["task_code"]
    rows = pd.DataFrame(
        {
            "udf_type_id": values["udf_type_id"],
            "task_code": values["fk_id"].map(code_of_task),
            "value": values["udf_text"].str.strip(),
            "code_type": values["udf_type_id"].map(_labels(titles)),
            "type_name": values["udf_type_id"].map(titles + " (user defined field)"),
        }
    ).dropna()
    return rows[rows["value"] != ""]


def _labels(titles: pd.Series) -> pd.Series:
    """Return the label of each field: its title, and its id when another text field of the tasks has the same title."""
    ids = (", " + titles.index.to_series()).where(titles.duplicated(keep=False), "")
    return titles + " (user defined field" + ids + ")"
