"""Which items a check counted, which it left out, and what it would say with other settings.

The Audit page shows the answer. Worked example (P6-01 "Logic"): A, B, C linked finish to start, D not linked,
all four not started, and a fifth activity E, completed.

    sets = split(result, snapshot)
    sets.counted      # A, C, D: the numerator, 3 missing a predecessor or a successor
    sets.not_counted  # B: checked, nothing missing
    sets.excluded     # E: in the file, outside the check (completed)

The same check with a target of its own, then as a block to paste into a standard file:

    audited = with_settings(metric, target="< 80%")
    run_metric(audited, context)      # 75.0 % now passes
    print(toml_block(audited))        # [[metric]] ... target = "< 80%"

The sets are cut from what the rule returned (``CheckResult.checked`` / ``counted`` / ``flagged``): nothing
here decides which item a check counts.

Read in this order:

1. ``sets``: the three sets of one result.
2. ``sets_table``: the sets of every check in one table.
3. ``funnel``: the steps that took the excluded rows out.
4. ``settings``: the target and the parameters a reviewer can change.
5. ``standard_file``: a check as a ``[[metric]]`` table.
6. ``calculation_sheet``: the written calculation of a built-in check.
"""

from .calculation_sheet import sheet
from .funnel import funnel_table, removed_set, removing_steps, step_rows, step_sources
from .sets import AuditSets, counted_count, split
from .sets_table import PREFIXED_FIELDS, by_check, sets_long
from .settings import (
    TARGET_FORMS,
    choices,
    form_rows,
    has_same_settings,
    is_list,
    kept_params,
    settings_table,
    with_settings,
)
from .standard_file import toml_block

__all__ = [
    "PREFIXED_FIELDS",
    "TARGET_FORMS",
    "AuditSets",
    "by_check",
    "choices",
    "counted_count",
    "form_rows",
    "funnel_table",
    "has_same_settings",
    "is_list",
    "kept_params",
    "removed_set",
    "removing_steps",
    "settings_table",
    "sets_long",
    "sheet",
    "split",
    "step_rows",
    "step_sources",
    "toml_block",
    "with_settings",
]
