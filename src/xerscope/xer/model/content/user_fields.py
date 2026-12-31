"""User defined fields: which ones hold a value in the project, and how much."""

from __future__ import annotations

import pandas as pd

from ...parser import RawXer

UDF_FIELD_COLUMNS = ["udf_type_id", "label", "table_name", "data_type", "values", "distinct_values", "tasks"]
UDF_VALUE_COLUMNS = ["udf_text", "udf_number", "udf_date", "udf_code_id"]  # a value sits in one of them
UDF_TYPE_COLUMNS = {"label": "udf_type_label", "table_name": "table_name", "data_type": "logical_data_type"}


def user_fields(raw: RawXer, tasks: pd.DataFrame, project_id: str) -> pd.DataFrame:
    """Return one row per user defined field holding a value in the project read.

    ``values``: UDFVALUE rows of the project; ``distinct_values``: the different values among them;
    ``tasks``: activities of the project carrying one, for a field of the TASK table only (the ids of
    two tables can be equal). A field UDFTYPE does not hold keeps a blank label, table and type.
    Tables and columns: docs/formulas.md, "1.1 Inputs".
    """
    types, values = raw.table("UDFTYPE"), raw.table("UDFVALUE")
    if values.empty or not {"udf_type_id", "fk_id"} <= set(values.columns):
        return pd.DataFrame(columns=UDF_FIELD_COLUMNS)
    if "proj_id" in values:
        values = values[values["proj_id"] == project_id]
    fields = _counted_values(values, tasks)
    _describe(fields, types)
    is_task_field = fields["table_name"] == "TASK"
    fields["tasks"] = fields["tasks"].where(is_task_field, 0).fillna(0).astype(int)
    return fields.rename_axis("udf_type_id").reset_index()[UDF_FIELD_COLUMNS]


def _counted_values(values: pd.DataFrame, tasks: pd.DataFrame) -> pd.DataFrame:
    """``values``, ``distinct_values`` and ``tasks`` by udf_type_id."""
    value_columns = [column for column in UDF_VALUE_COLUMNS if column in values]
    different = values.drop_duplicates(["udf_type_id", *value_columns])
    on_activities = values[values["fk_id"].isin(tasks["task_id"])]
    fields = pd.DataFrame({"values": values.groupby("udf_type_id").size()})
    fields["distinct_values"] = different.groupby("udf_type_id").size()
    fields["tasks"] = on_activities.groupby("udf_type_id")["fk_id"].nunique()
    return fields


def _describe(fields: pd.DataFrame, types: pd.DataFrame) -> None:
    """Add to ``fields``, in place, what UDFTYPE says of each; "" where it says nothing."""
    described = pd.DataFrame()
    if "udf_type_id" in types:
        described = types.drop_duplicates("udf_type_id").set_index("udf_type_id")
    for column, type_column in UDF_TYPE_COLUMNS.items():
        if type_column in described:
            fields[column] = described[type_column].reindex(fields.index).fillna("")
        else:
            fields[column] = ""
