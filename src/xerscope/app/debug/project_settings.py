"""Block 11 of the Debug page: the project settings of the file, and what each is in P6.

The user asks how the projects of the file are set up. They get the settings of every project as stored,
"absent" where the file has no such column, and a fixed table naming each setting as P6 names it, with
its source and what is unverified. A stored list "BL1,BL2" of baseline names shows as 2.

In order: the values of the file, then their meaning.
"""

from __future__ import annotations

import pandas as pd

from xerscope.app.debug.file_tables import ABSENT
from xerscope.xer.model import PCT_TYPE_COUNT_COLUMNS, PROJECT_SETTING_COLUMNS, Snapshot


def project_settings_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return block 11: the ``PROJECT_SETTING_COLUMNS`` of every project of the file as stored.

    ``absent`` when the file has no such column, and its TASK rows by complete_pct_type. Of
    baseline_names_to_export only the number of names is shown. No KPI reads this.
    """
    settings = snapshot.file_projects[["proj_id", "proj_short_name", *PROJECT_SETTING_COLUMNS, *PCT_TYPE_COUNT_COLUMNS]]
    settings = settings.copy()
    settings["baseline_names_to_export"] = settings["baseline_names_to_export"].map(_name_count)
    return settings.astype(object).where(settings.notna(), ABSENT)


def _name_count(value: object) -> object:
    """Return the items of a comma-separated list.

    The separator is assumed: no reference file fills one.
    """
    return value if value is None else sum(1 for item in str(value).split(",") if item.strip())


# What each setting is in P6. Label: P6 EPPM XER Import/Export Data Map, table PROJECT, version 23
# (docs.oracle.com/cd/F74771_01, xer_import_export_data_map_project.pdf). Help: P6 Professional 26
# help (G57535-02, October 2026), the section named. A Y / N reading taken from the label alone is
# marked unverified: no reference file holds the opposite value with P6's own output.
DATA_MAP = "data map v23"

CALCULATIONS = "help 26, Calculations tab - Project Details"

NEW_ACTIVITIES = "help 26, Project Details, Defaults for New Activities"

NO_LABEL = "not in data map v23"

SETTINGS_MEANING = [
    ("PROJECT.use_project_baseline_flag", "use_project_baseline_flag (no label)",
     "Baseline for earned value calculation: the project baseline or your primary baseline",
     "help 26, Settings tab - Project Details", "Y = project baseline: unverified (matched by name)"),
    ("PROJECT.sum_base_proj_id", "Project Baseline", "Project Baseline (Assign Baselines dialog box)",
     "help 26, Assign Baselines dialog box", "proj_id of the baseline project"),
    ("PROJECT.baselines_to_export", NO_LABEL, "Baselines to Export, per project, for a Primavera XML export",
     "help 26, Baselines to Export dialog box", "how the list is stored: unverified (blank in every reference file)"),
    ("PROJECT.baseline_names_to_export", NO_LABEL, "Baselines to Export: Baseline Name",
     "help 26, Baselines to Export dialog box", "shown as a number of comma-separated names: separator unverified"),
    ("PROJECT.def_complete_pct_type", "Default Percent Complete Type", "Percent complete type of new activities",
     NEW_ACTIVITIES, "CP_Phys / CP_Drtn / CP_Units"),
    ("PROJECT.add_act_remain_flag", "Add Actual To Remain", "When updating Actual Units or Cost: Add Actual to "
     "Remaining, or Subtract Actual from At Completion", CALCULATIONS,
     "Y = Add Actual to Remaining: unverified (from the label)"),
    ("PROJECT.act_this_per_link_flag", "Link actual to date and actual this period units and costs",
     "Link actual to date and actual this period units and costs", CALCULATIONS, "Y = marked (from the label)"),
    ("PROJECT.act_pct_link_flag", "Link Percent Complete With Actual",
     "Recalculate Actual Units and Cost when duration % complete changes", CALCULATIONS,
     "Y = marked: unverified (label matched to the help by name)"),
    ("PROJECT.rem_target_link_flag", "Link Budget and At Completion",
     "Link Planned or Budget and At Completion for not started activities", CALCULATIONS,
     "Y = marked (from the label)"),
    ("PROJECT.reset_planned_flag", "Reset Original to Remaining", "Reset Planned or Original Duration and Units to "
     "Remaining, or Reset Remaining Duration and Units to Planned or Original", CALCULATIONS,
     "Y = Reset Planned to Remaining: unverified (from the label)"),
    ("PROJECT.def_task_type", "Default Activity Type", "Activity type of new activities", NEW_ACTIVITIES,
     "TT_* codes"),
    ("PROJECT.def_duration_type", "Default Duration Type", "Duration type of new activities", NEW_ACTIVITIES,
     "DT_* codes"),
    ("PROJECT.next_data_date", NO_LABEL, "", "", "meaning unverified"),
    ("PROJECT.last_recalc_date", "Last Recalc Date", "", DATA_MAP,
     "xerscope's status date (else plan_start_date)"),
    ("TASK.complete_pct_type", "% Complete Type", "Activity % Complete Type", "xer/model/codes.py PCT_COMPLETE_TYPE",
     "tasks_* counts of the project"),
    ("PROJWBS: Use resource curves \\ future period buckets", "no column in data map v23 nor in the reference files",
     "Earned Value tab of the WBS: curves used for EV with Activity Percent Complete",
     "help 26, Calculating earned value using resource curves or manual future period buckets", ABSENT),
]  # fmt: skip


def project_settings_meaning_table() -> pd.DataFrame:
    """Return static text, the same for every file: shown on the page, not in the zip."""
    return pd.DataFrame(SETTINGS_MEANING, columns=["field", "xer_label", "p6_setting", "source", "reading"])
