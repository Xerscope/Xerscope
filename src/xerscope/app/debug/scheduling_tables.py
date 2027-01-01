"""Blocks 1 to 3 of the Debug page: the scheduling options, and what the recalculation differs on.

A SCHEDOPTIONS row without ``sched_float_type`` reads: raw "", applied "FT_FF", origin "default (blank
in file)". An activity stored with an early finish on Friday that recalculates to Monday is one row of
block 3, ``differs`` naming that field, followed by what the CPM read for it.

In order: the options (alone, then update beside baseline), the expected finishes, then the differences
of activities (INT-01) and of assignments (INT-03).
"""

from __future__ import annotations

import pandas as pd

from xerscope.analysis.schedule.cpm import (
    ASSIGNMENT_FIELDS,
    FIELDS,
    Options,
    compare_assignments,
    compare_with_stored,
    schedule,
)
from xerscope.config import DEFAULT_SETTINGS
from xerscope.xer.model import Snapshot

FROM_FILE, DEFAULTED, BLANK = "file", "default (blank in file)", "blank in file (no default)"

# Activity inputs the CPM reads (analysis/schedule/cpm/network/activity.py): shown next to every difference.
INPUT_COLS = [
    "task_type",
    "status_code",
    "cstr_type",
    "cstr_date",
    "cstr_type2",
    "cstr_date2",
    "clndr_id",
    "remain_drtn_hr_cnt",
    "expect_end_date",
    "is_loe",
    "is_milestone",
]

ASSIGNMENT_INPUT_COLS = ["rsrc_id", "rsrc_clndr_id", "driving", "remain_qty", "remain_qty_per_hr", "relag_drtn_hr_cnt"]


def options_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return one row per scheduling option ``Options.from_snapshot`` reads.

    XER value (a SCHEDOPTIONS code in P6's spelling), value applied, origin.
    """
    options = Options.from_snapshot(snapshot)
    sched = snapshot.options.get("sched", {}) or {}
    project = snapshot.options.get("project", {})
    lag_early_start = "sched_lag_early_start_flag"
    rows = [
        _sched_row(sched, "use_expected_finish", "sched_use_expect_end_flag", options.use_expected_finish, True),
        _sched_row(sched, "float_type", "sched_float_type", options.float_type, "FT_FF"),
        _sched_row(sched, "open_critical", "sched_open_critical_flag", options.open_critical, False),
        _sched_row(sched, "lag_from_early_start", lag_early_start, options.lag_from_early_start, True),
        _sched_row(sched, "honor_external", "sched_outer_depend_type", options.honor_external, "SD_Both"),
        _export_version_row(snapshot, options),
        _progressed_row(sched, options),
        _sched_row(sched, "lag_calendar", "sched_calendar_on_relationship_lag", options.lag_calendar,
                   "rcal_Successor"),
        _row("critical_path_type", "PROJECT.critical_path_type", project.get("critical_path_type"),
             snapshot.options.get("critical_path_type"), "CT_TotFloat"),
        _critical_float_row(snapshot, project),
        _row("must_finish_by", "PROJECT.plan_end_date", project.get("plan_end_date"), options.must_finish_by, None),
    ]  # fmt: skip
    return pd.DataFrame(rows)


def _sched_row(sched: dict, option: str, flag: str, applied: object, default: object) -> dict:
    """Return the row of an option that one SCHEDOPTIONS field holds."""
    return _row(option, f"SCHEDOPTIONS.{flag}", sched.get(flag), applied, default)


def _export_version_row(snapshot: Snapshot, options: Options) -> dict:
    """Return the row of the version and product that wrote the file (ERMHDR), which set one behaviour."""
    export = snapshot.options.get("export", {}) or {}
    written_by = " / ".join(part for part in (export.get("version"), export.get("product")) if part)
    applied = f"collapse_early_expected_finish={options.collapse_early_expected_finish}"
    return _row("export_version", "ERMHDR.version + product", written_by, applied, None)


def _progressed_row(sched: dict, options: Options) -> dict:
    """Return the row of how progressed activities are scheduled, which two SCHEDOPTIONS flags say together."""
    retained, override = sched.get("sched_retained_logic", ""), sched.get("sched_progress_override", "")
    flags = f"{retained}+{override}" if retained or override else ""
    source = "SCHEDOPTIONS.sched_retained_logic + sched_progress_override"
    return _row("progressed", source, flags, options.progressed, "retained_logic")


def _critical_float_row(snapshot: Snapshot, project: dict) -> dict:
    """Return the row of the critical float threshold; the default is the one of the Settings, in days."""
    settings_value = f"{DEFAULT_SETTINGS.critical_float_days} d (Settings)"
    applied = snapshot.options.get("critical_float_hr")
    if applied is None:
        applied = settings_value
    raw = project.get("critical_drtn_hr_cnt")
    return _row("critical_float_hr", "PROJECT.critical_drtn_hr_cnt", raw, applied, settings_value)


def _row(option: str, source: str, raw: object, applied: object, default: object) -> dict:
    """Return one option: as written in the file, as applied, and where the applied value comes from."""
    is_blank = raw is None or raw == "" or (isinstance(raw, float) and pd.isna(raw))
    return {
        "option": option,
        "xer_field": source,
        "raw": "" if is_blank else str(raw),
        "applied": str(applied),
        "origin": _origin(is_blank, default),
        "default": "" if default is None else str(default),
    }


def _origin(is_blank: bool, default: object) -> str:
    """Return whether the value applied is the file's, a default, or nothing at all."""
    if not is_blank:
        return FROM_FILE
    return BLANK if default is None else DEFAULTED


def options_comparison(update: Snapshot, baseline: Snapshot) -> pd.DataFrame:
    """Return the scheduling options of an update next to those of its baseline file.

    One row per option of ``options_table``, the value applied on each side with its origin, and ``same``
    where the two applied values are equal. Two files scheduled with different options (retained logic or
    progress override, float type, lag calendar...) hold dates and floats that do not compare.
    """
    ours, theirs = options_table(update).set_index("option"), options_table(baseline).set_index("option")
    frame = pd.DataFrame(
        {
            "xer_field": ours["xer_field"],
            "update": ours["applied"],
            "update_origin": ours["origin"],
            "baseline": theirs["applied"],
            "baseline_origin": theirs["origin"],
        }
    )
    frame["same"] = frame["update"] == frame["baseline"]
    return frame.reset_index()


def expected_finish_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return the activities with an expected finish.

    Stored dates and remaining, recalculated early dates, and whether the expected finish set the
    remaining duration (``rem_override_hr``, 0 = brought to 0).
    """
    tasks = snapshot.by_code
    with_expected = tasks[tasks["expect_end_date"].notna()] if "expect_end_date" in tasks else tasks.iloc[0:0]
    frame = schedule(snapshot).frame
    columns = ["status_code", "early_start_date", "early_end_date", "remain_drtn_hr_cnt", "expect_end_date"]
    out = with_expected[[column for column in columns if column in with_expected]].copy()
    out["es_recalc"] = frame["es"].reindex(out.index)
    out["remaining_start_recalc"] = frame["remaining_start"].reindex(out.index)
    out["ef_recalc"] = frame["ef"].reindex(out.index)
    out["rem_override_hr"] = frame["rem_override_hr"].reindex(out.index)
    out["remaining_set_to_0"] = out["rem_override_hr"] == 0
    return out.reset_index()


def recalculation_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return INT-01: one row per activity with a stored date or float that differs.

    Stored and recalculated values side by side, then the inputs the CPM read for it.
    """
    differences = _differences_wide(compare_with_stored(snapshot), "task_code", FIELDS)
    if differences.empty:
        return pd.DataFrame(columns=["task_code", "differs"])
    return differences.join(_inputs(snapshot, differences.index)).reset_index()


def _inputs(snapshot: Snapshot, codes: pd.Index) -> pd.DataFrame:
    """Return what the CPM read for the activities ``codes``, to read next to their differences."""
    tasks = snapshot.by_code
    inputs = tasks.loc[codes, [column for column in INPUT_COLS if column in tasks]].copy()
    inputs["calendar_hours_per_day"] = [snapshot.calendar(clndr).hours_per_day for clndr in inputs["clndr_id"]]
    frame = schedule(snapshot).frame
    for column in ("resource_dependent", "longest_path", "rem_override_hr"):
        inputs[column] = frame[column].reindex(codes)
    return inputs


def assignments_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return INT-03: one row per open assignment whose stored remaining dates differ, with TASKRSRC inputs."""
    comparison = compare_assignments(snapshot)
    differences = _differences_wide(comparison, "taskrsrc_id", ASSIGNMENT_FIELDS)
    if differences.empty:
        return pd.DataFrame(columns=["taskrsrc_id", "task_code", "differs"])
    differences.insert(0, "task_code", comparison.groupby("taskrsrc_id")["task_code"].first())
    assignments = snapshot.assignments.astype({"taskrsrc_id": str}).set_index("taskrsrc_id")
    inputs = assignments.loc[differences.index, [column for column in ASSIGNMENT_INPUT_COLS if column in assignments]]
    return differences.join(inputs).reset_index()


def _differences_wide(comparison: pd.DataFrame, key: str, fields: list[tuple[str, str]]) -> pd.DataFrame:
    """Return one row per ``key`` with a stored value that differs from the recalculation.

    Each field stored, then ``<field>_recalc``, then ``differs`` naming the fields that differ. Empty when
    no key differs.
    """
    if comparison.empty:
        return pd.DataFrame()
    comparison = comparison[comparison["stored"].notna()]
    differing = comparison[~comparison["agree"]][key].unique()
    if not len(differing):
        return pd.DataFrame()
    wide = comparison[comparison[key].isin(differing)]
    stored = wide.pivot(index=key, columns="field", values="stored")
    computed = wide.pivot(index=key, columns="field", values="computed")
    side_by_side = pd.DataFrame(index=pd.Index(sorted(differing), name=key))
    for _, stored_name in fields:
        if stored_name in stored:
            side_by_side[stored_name] = stored[stored_name]
            side_by_side[f"{stored_name}_recalc"] = computed[stored_name]
    side_by_side["differs"] = wide[~wide["agree"]].groupby(key)["field"].agg(", ".join)
    return side_by_side
