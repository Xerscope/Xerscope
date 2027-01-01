"""Draw the Earned value page: the work done and spent against what the baseline planned by the status date.

The reader picks an update, and a task code if wanted. From top to bottom the page gives: the indices of the
update, how far they can be trusted and how they are computed; who carries the variance; the last 4 weeks;
the Earned Schedule (where the work stands in time, at what pace, whether it ends on the planned finish);
the S-curve and the indices by update; the earned hours of each task.

``analysis/against_baseline/`` computes the earned value and ``viz/charts/`` draws it. The page adds a few
figures of its own: the SPI of each week in the table of the last 4 weeks, the hours asked and earned over
them, and counts such as the updates left blank. Read ``show_page``, then the steps in the order it calls them.
"""

from dataclasses import dataclass
from functools import partial

import pandas as pd
import streamlit as st

from xerscope.analysis import Baseline, builtin_standards
from xerscope.analysis.against_baseline.confidence import (
    CONFIDENCE_LOW_BELOW,
    changed_tasks,
    confidence_pct,
    confidence_reading,
    tasks_since_baseline,
)
from xerscope.analysis.against_baseline.earned_schedule_min_max import EarnedScheduleMinMax, earned_schedule_min_max
from xerscope.analysis.against_baseline.ev_anomalies import ev_anomalies
from xerscope.analysis.against_baseline.ev_since_baseline import PaceHeld, gains_since_baseline, pace_held
from xerscope.analysis.against_baseline.evm import (
    EarnedSchedule,
    EvPoint,
    baseline_changes,
    bei_series,
    change_since_previous,
    copied_lag,
    earned,
    earned_schedule,
    etc_settings,
    etc_technique_counts,
    ev_point,
    evm_series_on_own_baselines,
    forecast_curve,
    gain_ratio,
    gains_since_first,
    moving_window,
    priced_assignment_count,
    pv_curve,
    settings_using_pf,
    spi_by_window,
    spi_of_weeks,
    update_and_baseline_of_code,
    update_and_previous,
    weekly_gains,
    weeks_in_window,
    window_weeks,
)
from xerscope.analysis.against_baseline.variance_by_group import (
    WBS_LEVEL_1,
    group_of_tasks,
    variance_by_group,
    variance_reading,
)
from xerscope.analysis.against_baseline.week_by_week import tasks_of_the_weeks, weeks_on_their_schedule
from xerscope.analysis.readings import (
    ES_MIN_MAX_CLOCK,
    ES_MIN_MAX_STARTED_BASELINE,
    KPI_FORMULAS,
    SPI_WINDOW_READING,
    baseline_change_text,
    calendar_days_after,
    es_min_max_reading,
    p6_finish_reading,
    schedule_reading,
)
from xerscope.analysis.schedule.baseline import EV_BASES, KIND_CHOSEN, KIND_PROBABLE
from xerscope.analysis.schedule.task_filters import CodeFilter
from xerscope.app.base import ui
from xerscope.app.base.code_picker import pick_code_filter
from xerscope.app.base.session import counted
from xerscope.app.baseline.baselines import (
    baseline_for,
    baseline_for_checks,
    baseline_note,
    kind_of,
    what_gives_a_baseline,
)
from xerscope.app.page.cache import (
    memo,
    metric_result,
)
from xerscope.app.page.downloads import (
    costs_shown,
    csv_download,
    sources_of,
)
from xerscope.app.page.state import (
    baseline_warnings,
    checks_rule,
    page_header,
    require_store,
    snapshot_picker,
)
from xerscope.store import SnapshotStore
from xerscope.viz.charts import INDEX_ALERT, build_index_trend, build_scurve
from xerscope.xer import Snapshot

COST_COLUMNS = ["bac_cost", "pv_cost", "ev_cost", "spi_cost"]
COST_MEASURES = ["BAC cost", "PV cost", "EV cost", "SPI"]  # the rows of the calculation table that read costs
BEI_METRIC_IDS = {"P6": "P6-13", "DCMA": "DCMA-14"}  # the BEI check of each built-in standard
NO_WINDOW = "Last 4 weeks: no update dated at least 28 days before this one, nothing to read."
ACTIVITY_COLUMNS = [
    "task_code",
    "bl_name",
    "wbs_code",
    "ev_labor_hr",
    "schedule_pct",
    "pv_hr",
    "ev_technique",
    "perf_pct",
    "ev_hr",
    "labor_actual_hr",
    "ev_finish",
]
EV_BASIS_COLUMNS = {"bl_labor_hr": "ev_labor_hr", "bl_start": "ev_start", "bl_finish": "ev_finish"}
ES_MIN_MAX_COLUMNS = [
    "task_code",
    "task_name",
    "bl_start",
    "bl_duration_d",
    "pct_complete",
    "earned_date",
    "es_wd",
    "bl_total_float_d",
    "late_earned_date",
    "late_es_wd",
]


@dataclass(frozen=True)
class Choice:
    """What the reader picked: the files, the update shown, its baseline and the task codes."""

    store: SnapshotStore
    snapshot: Snapshot
    baseline: Baseline | None  # None: the update has no baseline
    code_filter: CodeFilter | None  # None: every task
    link: bool  # tasks matched across updates by GUID (Baseline window)


@dataclass(frozen=True)
class Weeks:
    """The chain of weeks, each update read on the schedule that opened its week; it reads no baseline."""

    every: pd.DataFrame  # ``weeks_on_their_schedule``
    last: pd.DataFrame  # those of the window of the update shown
    tasks: pd.DataFrame  # the tasks of ``last``


@dataclass(frozen=True)
class Part:
    """The update and its baseline, cut to the task codes picked, and the keys their results are kept under."""

    snapshot: Snapshot
    baseline: Baseline
    cache_key: tuple  # names the baseline and the codes
    update_key: tuple  # names the update shown


@dataclass(frozen=True)
class EarnedValue:
    """The earned value of the update shown, and of every update, each on its own baseline."""

    point: EvPoint  # ``ev_point``
    earned_values: pd.DataFrame  # ``earned``, one row per baseline task
    curve: pd.DataFrame  # ``pv_curve``
    schedule: EarnedSchedule
    gains: pd.DataFrame  # ``weekly_gains``
    series: pd.DataFrame  # one row per update, with BEI and the SPI of 4 weeks
    row: pd.Series  # that of the update shown
    previous: pd.Series | None


@dataclass(frozen=True)
class Pace:
    """What the Earned Schedule section is written from."""

    schedule: EarnedSchedule
    window: pd.Series | None  # the gains of the last 4 weeks
    since_first: pd.Series  # the gains of all the updates
    lag: tuple[int, float]  # ``copied_lag`` of the update
    weeks: pd.DataFrame  # the weeks the 4 weeks' figures add up (``window_weeks``)
    p6_finish: pd.Timestamp | None  # the latest finish of the update
    since_baseline: pd.Series | None  # ``gains_since_baseline``: set when work was under way at the baseline


def show_page() -> None:
    """Draw the page from top to bottom."""
    choice = pick_update()
    weeks = read_weeks(choice)
    baseline = baseline_with_hours(choice, weeks)
    part = part_of_the_codes(choice, baseline)
    earned_value = compute_earned_value(choice, part, weeks)
    costs = costs_shown()
    show_kpis(earned_value.row, earned_value.previous, costs)
    show_trust_and_calculation(choice, baseline, part, earned_value, costs)
    show_variance_by_group(part.snapshot, choice.baseline, earned_value.earned_values)
    show_last_four_weeks(weeks.last, weeks.tasks)
    pace = read_pace(part, earned_value)
    show_since_baseline(pace.since_baseline)
    show_earned_schedule(pace)
    show_earned_schedule_min_max(part.snapshot, part.baseline, part.cache_key + ("es_min_max", *part.update_key))
    show_charts(choice, part, earned_value, costs)
    show_activity_detail(choice.snapshot, choice.baseline, earned_value.point, earned_value.earned_values)


def pick_update() -> Choice:
    """Draw the update picker, the page header and the task code picker, and return what they hold."""
    store = require_store()
    top = st.container()
    snapshot = snapshot_picker(store, "Update", key="ev_snap")
    baseline = baseline_for(snapshot)
    with top:
        page_header(
            "Earned value",
            store,
            snapshot,
            lead="Labor hours, computed like P6's earned value fields. Planned value follows the baseline dates, "
            "earned value follows the % complete reported in the update.",
            baseline=baseline,
            rule=checks_rule(baseline),
        )
        baseline_warnings(snapshot, baseline)
    code_filter = pick_code_filter(snapshot, "ev")
    link = st.session_state.get("guid_link", False)
    return Choice(store, snapshot, baseline, code_filter, link)


def read_weeks(choice: Choice) -> Weeks:
    """Return the weeks of the files read, and those of the window of the update shown."""
    store, code_filter = choice.store, choice.code_filter
    # the chain of the updates, each true until the next: the same for whichever update is shown
    every = memo(("weeks_on_their_schedule", code_filter), weeks_on_their_schedule, store, code_filter, choice.link)
    last = weeks_in_window(every, choice.snapshot.data_date)
    tasks = memo(
        ("tasks_of_the_weeks", choice.snapshot.source, code_filter),
        tasks_of_the_weeks,
        store,
        last,
        code_filter,
        choice.link,
    )
    return Weeks(every, last, tasks)


def baseline_with_hours(choice: Choice, weeks: Weeks) -> Baseline:
    """Return the baseline of the update shown; stop the page, saying why, without one or without labor hours.

    The last 4 weeks read no baseline: they are shown before stopping for want of one.
    """
    baseline, snapshot = choice.baseline, choice.snapshot
    if baseline is None:
        if not weeks.last.empty:
            show_last_four_weeks(weeks.last, weeks.tasks)
        ui.need(
            f"No baseline for this update. {what_gives_a_baseline(snapshot, choice.store)}, or show another update."
        )
        st.stop()
    if baseline.bac_hours <= 0:
        ui.notices(
            [
                ui.Notice(
                    "The baseline has no labor hours: nothing to earn.",
                    f"{ui.md_text(baseline.label)}: export it with its resources (TASK.target_work_qty, TASKRSRC).",
                )
            ]
        )
        st.stop()
    return baseline


def part_of_the_codes(choice: Choice, baseline: Baseline) -> Part:
    """Return the update and baseline cut to the task codes picked; stop when these have no hours to earn."""
    snapshot, code_filter = choice.snapshot, choice.code_filter
    part, part_baseline = update_and_baseline_of_code(snapshot, baseline, code_filter)
    if code_filter is not None:
        st.caption(
            f"Filtered on {ui.md_text(code_filter.type_name)}: BAC, PV, EV, AC, ETC, BEI, ESmin, ESmax and the "
            "curves count only the tasks of the values picked, read in each update."
        )
        if part_baseline.bac_hours <= 0:
            nothing = "The tasks picked have no labor hours in the baseline: nothing to earn."
            ui.notices([ui.Notice(nothing, "", "info")])
            st.stop()
    # which baseline: its label alone is not unique (two baselines of one P6 XML export with the same data
    # date); its source and the project it was read from are ("planned dates" baselines differ per update)
    identity = (baseline.label, baseline.source, baseline.snapshot.source, baseline.snapshot.project_id)
    cache_key = ("evm", *identity, baseline.ev_basis, code_filter)
    update_key = (snapshot.source, str(snapshot.data_date))
    return Part(part, part_baseline, cache_key, update_key)


def memo_of_update(part: Part, name: str, function):
    """Return ``function`` of the update and baseline of ``part``, computed once per session."""
    return memo(part.cache_key + (name, *part.update_key), function, part.snapshot, part.baseline)


def compute_earned_value(choice: Choice, part: Part, weeks: Weeks) -> EarnedValue:
    """Return the earned value of the update shown and the series of every update."""
    # the update's lists (techniques not modelled, tasks not in the baseline, curves) as its KPIs computed them
    point = memo_of_update(part, "point", ev_point)
    earned_values = memo_of_update(part, "earned", earned)
    curve = memo(part.cache_key + ("pv", *part.update_key), pv_curve, part.baseline, part.snapshot)
    schedule = memo_of_update(part, "schedule", earned_schedule)
    gains = weekly_gains_of(choice)
    series = series_of_updates(choice, weeks)
    row, previous = update_and_previous(series, choice.snapshot.data_date)
    return EarnedValue(point, earned_values, curve, schedule, gains, series, row, previous)


def weekly_gains_of(choice: Choice) -> pd.DataFrame:
    """Return every week on the plan in force that week: the same for whichever update is shown."""
    return memo(
        ("evm_weekly", choice.code_filter),
        weekly_gains,
        choice.store,
        partial(baseline_for, link=False),
        choice.link,
        choice.code_filter,
    )


def series_of_updates(choice: Choice, weeks: Weeks) -> pd.DataFrame:
    """Return one row per update, each on its own baseline, with its BEI and its SPI of 4 weeks."""
    # each update on its own baseline: the same for whichever update is shown
    series = memo(
        ("evm_series", choice.code_filter),
        evm_series_on_own_baselines,
        choice.store,
        partial(baseline_for, link=False),  # linked in the series, on each update's own renumbered tasks
        choice.link,
        choice.code_filter,
    )
    series = series.merge(bei_of_updates(choice), on="data_date", how="left")
    return series.merge(spi_by_window(weeks.every), on="data_date", how="left")


def bei_of_updates(choice: Choice) -> pd.DataFrame:
    """Return each update's BEI, a check, against the baseline assigned in that update, as Health computes it.

    A value comes from the session's cache when Health or Audit computed it, and is not kept otherwise; on a
    task code it is computed on its tasks (the cache holds the whole project's).
    """
    standards = builtin_standards()
    bei_metrics = {code: standards[code][metric_id] for code, metric_id in BEI_METRIC_IDS.items()}
    return memo(
        ("bei", repr(bei_metrics), choice.code_filter),
        bei_series,
        choice.store,
        bei_metrics,
        baseline_for_checks,
        partial(metric_result, store=choice.store, keep=False),
        choice.code_filter,
    )


def format_points(change: float) -> str:
    """Write a change of a percentage, in points."""
    return f"{change:+.1f} pts since the previous update"


def format_index_change(change: float) -> str:
    """Write a change of an index, signed."""
    return f"{change:+.2f}"


def percent_text(value: float) -> str:
    """Write a share of the BAC in %; a dash without one (no baselined task in the update)."""
    return ui.fmt_number(value, "{:.1f} %")


def counted_names(codes: list[str]) -> str:
    """Return how many tasks ``codes`` names and the first twenty, "…" after them when there are more."""
    named = ui.md_text(", ".join(codes[:20])) + ("…" if len(codes) > 20 else "")
    return f"{counted(len(codes), 'task')}: {named}"


def formatted_change(row: pd.Series, previous: pd.Series | None, column: str, formatter) -> str | None:
    """Format the change of ``column`` against the previous update; None when either side is missing."""
    change = change_since_previous(row, previous, column)
    return None if change is None else formatter(change)


def cost_spi_text(row: pd.Series, template: str = "{:.2f}") -> str:
    """Write the cost SPI, or why there is none."""
    if pd.notna(row["spi_cost"]):
        return template.format(row["spi_cost"])
    return "n/a — no cost in the baseline" if not row["bac_cost"] else "n/a — no planned value cost yet"


def show_kpis(row: pd.Series, previous: pd.Series | None, costs: bool) -> None:
    """Draw the cards of the update shown; the cost SPI when costs are shown."""
    cost_card = (
        "SPI",
        cost_spi_text(row),
        formatted_change(row, previous, "spi_cost", format_index_change),
    )
    ui.kpis(
        [
            ("Percent complete", percent_text(row["ev_pct"]), formatted_change(row, previous, "ev_pct", format_points)),
            ("Percent scheduled", percent_text(row["pv_pct"])),
            *([cost_card] if costs else []),
            (
                "SPI (labor units)",
                ui.fmt_number(row["spi"], "{:.2f}"),
                formatted_change(row, previous, "spi", format_index_change),
            ),
            ("SV", f"{row['sv_hr']:+,.0f} h"),
            (
                "BEI (P6 / DCMA)",
                " / ".join(ui.fmt_number(value, "{:.2f}") for value in (row["bei_p6"], row["bei_dcma"])),
            ),
            (
                "EAC",
                f"{row['eac_hr']:,.0f} h",
                # the signed number first: st.metric colours the delta by the sign it starts with
                f"{row['vac_hr']:+,.0f} h",
            ),
        ],
        formulas=KPI_FORMULAS,
    )


def show_trust_and_calculation(
    choice: Choice, baseline: Baseline, part: Part, earned_value: EarnedValue, costs: bool
) -> None:
    """Draw, under the cards, how far they can be trusted and how they are computed."""
    snapshot = choice.snapshot
    if not baseline.is_planned:  # planned dates are the update's own: nothing to compare it with
        key = part.cache_key + ("confidence", *part.update_key)
        compared = memo(key, tasks_since_baseline, snapshot, baseline, choice.code_filter)
        show_confidence(compared, "ev_changed", "SPI", baseline.ev_basis)
    if not costs:
        show_costs_ignored(snapshot)
    show_calculation(earned_value.row, baseline, snapshot, earned_value.point, costs)
    series = earned_value.series
    show_anomalies(ev_anomalies(series[series["data_date"] <= snapshot.data_date]))


def show_confidence(tasks: pd.DataFrame, key: str, index: str, ev_basis: str = "") -> None:
    """Show how far ``index`` can be trusted given the tasks that changed (``confidence``), then these tasks."""
    share = confidence_pct(tasks)
    if share is None:
        return
    show = st.warning if share < CONFIDENCE_LOW_BELOW else st.caption
    show(confidence_reading(tasks, index, ev_basis))
    changed = changed_tasks(tasks)
    if changed.empty:
        return
    with st.expander(f"The tasks that changed ({changed.index.nunique()})", icon=":material/table_rows:"):
        show_changed_tasks(changed, key)


def show_changed_tasks(changed: pd.DataFrame, key: str) -> None:
    """Draw the table of the tasks that changed, their week first when several weeks are listed."""
    columns = ["task_name", "change", "budget_before_hr", "budget_now_hr", "pct_prev", "pct_now", "pv_hr", "ev_hr"]
    first = ["week_start", "task_code"] if "week_start" in changed else ["task_code"]
    ui.table(
        changed.rename_axis("task_code").reset_index()[[*first, *columns, "ev_now_hr"]],
        key=key,
        reading="ev_changed_tasks",
    )


def show_costs_ignored(snapshot) -> None:
    """Say, costs being off, how many assignments of the file carry a cost, so the switch is findable."""
    priced = priced_assignment_count(snapshot)
    if priced:
        st.caption(
            f"Costs ignored: {priced} of {len(snapshot.assignments)} assignments carry a cost in the file "
            "(resource prices). Turn on Costs in the sidebar to see P6's cost SPI."
        )


def show_calculation(row: pd.Series, baseline, snapshot, point, costs: bool) -> None:
    """Draw each measure with its formula, its operands and the P6 column it stands for."""
    with st.expander("How it is calculated", icon=":material/calculate:"):
        # one decimal: a result and the operands shown beside it agree to 0.1 h
        settings = etc_settings(snapshot)
        counts = etc_technique_counts(settings)
        etc_counts = " · ".join(f"{item.etc_technique}: {item.wbs} WBS" for item in counts.itertuples())
        with_pf = settings_using_pf(settings)
        show_calculation_table(calculation_table(row, baseline, etc_counts, costs), snapshot)
        if not with_pf.empty:
            show_performance_factor_notice(with_pf)
        show_calculation_caveats(point, costs)


def calculation_table(row: pd.Series, baseline, etc_counts: str, costs: bool) -> pd.DataFrame:
    """Return one row per measure; without costs, none that reads them."""
    rows = [
        *labor_value_rows(row, baseline),
        *cost_rows(row),
        *forecast_rows(row, etc_counts),
        *performance_rows(row),
    ]
    calculation = pd.DataFrame(rows, columns=["measure", "formula", "this update", "P6 column"])
    calculation = calculation[["measure", "P6 column", "formula", "this update"]]  # the value stays last
    if not costs:
        calculation = calculation[~calculation["measure"].isin(COST_MEASURES)]
    return calculation


def labor_value_rows(row: pd.Series, baseline) -> list[tuple]:
    """Return the measures in labor hours: BAC, PV, EV, AC and the SPI."""
    planned, earned_hours = row["pv_hr"], row["ev_hr"]
    return [
        (
            "BAC",
            f"Σ baseline labor hours of the tasks the update holds ({EV_BASES[baseline.ev_basis]})",
            f"{row['bac_hr']:,.1f} h",
            "Budget At Completion - Labor Units",
        ),
        (
            "PV",
            "Σ BL hours × Schedule % Complete (working time elapsed between the EV start and EV finish "
            "of the earned value basis, on the task's calendar, at the status date)",
            f"{planned:,.1f} h  ({percent_text(row['pv_pct'])} of BAC)",
            "Planned Value Labor Units",
        ),
        (
            "EV",
            "Σ BL hours × Performance % Complete (WBS EV technique: task %, 0/100, 50/50 or custom)",
            f"{earned_hours:,.1f} h  ({percent_text(row['ev_pct'])} of BAC)",
            "Earned Value Labor Units",
        ),
        ("AC", "Σ actual labor hours", f"{row['ac_hr']:,.1f} h", "Actual Labor Units"),
        (
            "SPI (labor units)",
            "EV / PV",
            f"{earned_hours:,.1f} / {planned:,.1f} = {ui.fmt_number(row['spi'], '{:.2f}')}",
            "Schedule Performance Index - Labor Units",
        ),
    ]


def cost_rows(row: pd.Series) -> list[tuple]:
    """Return the measures in cost: BAC, PV, EV and the SPI."""
    return [
        (
            "BAC cost",
            "Σ TASKRSRC.target_cost (all resource types) + Σ PROJCOST.target_cost of the baseline",
            f"{row['bac_cost']:,.1f}",
            "Budget At Completion (BL Total Cost)",
        ),
        (
            "PV cost",
            "Σ over assignments of BL cost × share of the assignment's dates elapsed at the status date "
            "(date difference; working time assumed, unverified); expenses and tasks without "
            "resource: BL cost × Schedule % Complete",
            f"{row['pv_cost']:,.1f}",
            "Planned Value Cost",
        ),
        (
            "EV cost",
            "Σ BL cost × Performance % Complete",
            f"{row['ev_cost']:,.1f}",
            "Earned Value Cost",
        ),
        (
            "SPI",
            "EV cost / PV cost",
            f"{row['ev_cost']:,.1f} / {row['pv_cost']:,.1f} = {cost_spi_text(row)}",
            "Schedule Performance Index",
        ),
    ]


def forecast_rows(row: pd.Series, etc_counts: str) -> list[tuple]:
    """Return the variance and the forecasts: SV, ETC, its technique and EAC."""
    return [
        (
            "SV",
            "EV − PV",
            f"{row['ev_hr']:,.1f} − {row['pv_hr']:,.1f} = {row['sv_hr']:+,.1f} h",
            "Schedule Variance - Labor Units",
        ),
        (
            "ETC",
            "Σ remaining labor hours",
            f"{row['etc_hr']:,.1f} h",
            "Estimate To Complete Labor Units (Remaining Total Units)",
        ),
        (
            "ETC technique",
            "Per WBS: remaining units, or PF × (BAC − EV). ETC above is always the remaining hours",
            etc_counts,
            "ETC technique (ev_etc_compute_type), Earned Value tab - WBS Details, Pro 25",
        ),
        (
            "EAC",
            "AC + ETC",
            f"{row['ac_hr']:,.1f} + {row['etc_hr']:,.1f} = {row['eac_hr']:,.1f} h",
            "Estimate At Completion - Labor Units",
        ),
    ]


def performance_rows(row: pd.Series) -> list[tuple]:
    """Return the two ratios of what was earned to what was spent."""
    earned_hours, baselined_actual = row["ev_hr"], row["ac_baselined_hr"]
    return [
        (
            "CPI (labor units)",
            "EV / AC, all actual hours",
            f"{earned_hours:,.1f} / {row['ac_hr']:,.1f} = {ui.fmt_number(row['cpi'], '{:.2f}')}",
            "Cost Performance Index - Labor Units",
        ),
        (
            "EV / AC (baselined work)",
            "EV / AC without the hours of tasks the baseline does not have: EV exists only for "
            "baselined tasks, so those hours would lower the ratio",
            f"{earned_hours:,.1f} / {baselined_actual:,.1f} = {ui.fmt_number(row['productivity'], '{:.2f}')}",
            "not a P6 column: P6 divides by all actual units (CPI above)",
        ),
    ]


def show_calculation_table(calculation: pd.DataFrame, snapshot) -> None:
    """Draw the calculation table, its value column headed by the status date."""
    ui.table(
        calculation,
        key="ev_calculation",
        reading="ev_calculation",
        overrides={"this update": st.column_config.TextColumn(ui.stamp(snapshot.data_date))},  # the date it holds
    )


def show_performance_factor_notice(with_pf: pd.DataFrame) -> None:
    """Warn that P6 applies a performance factor on these WBS, the page does not."""
    listed = ", ".join(f"{ui.md_text(item.wbs_code)} ({item.etc_technique})" for item in with_pf.itertuples())
    ui.notices(
        [
            ui.Notice(
                f"ETC and EAC may differ from P6's on {len(with_pf)} WBS with a performance factor.",
                f"They are the remaining hours here; P6 applies the factor of: {listed}.",
            )
        ]
    )


def show_calculation_caveats(point, costs: bool) -> None:
    """Say which resource curves are not modelled, and that BEI is a count."""
    curves = point.not_modelled_cost if costs else []
    if curves:
        st.caption(f"PV cost: resource curves not modelled (linear spread used) for {counted_names(curves)}")
    st.caption("BEI is a count, not hours (see Schedule health for the list).")


def show_anomalies(anomalies: pd.DataFrame) -> None:
    """Warn about the updates whose hours do not add up; nothing when there is none."""
    if anomalies.empty:
        return
    count = anomalies["data_date"].nunique()
    ui.notices(
        [
            ui.Notice(
                f"Earned and actual hours do not add up in {counted(count, 'update')}: see the list below.",
                "Read with care the CPI, the EV / AC and the weekly gains of these weeks.",
            )
        ]
    )
    with st.expander("The hours that do not add up", icon=":material/table_rows:"):
        ui.table(anomalies, key="ev_anomalies", reading="ev_anomalies")


def show_variance_by_group(snapshot, baseline, earned_values: pd.DataFrame) -> None:
    """Draw who carries the variance: the SV by WBS level 1 or by the values of a task code, and in words."""
    ui.section("Who carries the variance")
    group = st.selectbox(
        "Share the variance by",
        [WBS_LEVEL_1, *dict.fromkeys(snapshot.code_values["code_type"])],
        help="WBS level 1, or a task code of the update (ACTVTYPE in the file). Pick the one that says who does the "
        "work: the first row is then who to call.",
        **ui.kept("ev_variance_group"),
    )
    groups = variance_by_group(earned_values, group_of_tasks(snapshot, group), snapshot.by_code["total_float_d"])
    if groups.empty:  # no baseline task of this update: nothing was compared, nothing to conclude
        return
    st.info(ui.md_text(variance_reading(groups)), icon=":material/groups:")
    ui.table(
        groups,
        key="ev_variance",
        reading="ev_variance",
    )
    csv_download(
        groups.assign(split_by=group, note=baseline_note(baseline)),
        f"variance_{ui.stamp(snapshot.data_date)}.csv",
        "Download the variance by group (CSV)",
        key="ev_variance_csv",
        sources=sources_of(snapshot, baseline=baseline),  # as the page's other downloads: prepared once for all
    )


def ratio_text(ratio: float | None) -> str:
    """Write a ratio to two decimals, a dash without one."""
    return "–" if ratio is None else f"{ratio:.2f}"


def show_last_four_weeks(weeks: pd.DataFrame, tasks: pd.DataFrame) -> None:
    """Show whether each of the last weeks held the schedule that opened it: the SPI of the window, then its weeks.

    ``weeks``: ``weeks_on_their_schedule`` in the window of the update shown; ``tasks``: ``tasks_of_the_weeks`` of
    these. It reads no baseline.
    """
    ui.section("The last 4 weeks")
    if weeks.empty:
        st.caption(NO_WINDOW)
        return
    first, last = ui.fmt_date(weeks["week_start"].min()), ui.fmt_date(weeks["data_date"].max())
    st.caption(f"{first} → {last}, read over {counted(len(weeks) + 1, 'update')}.")
    show_four_week_cards(weeks)
    show_week_table(weeks)
    show_confidence(tasks, "ev_weeks_changed", "SPI (4 weeks)")


def show_four_week_cards(weeks: pd.DataFrame) -> None:
    """Draw the SPI of the 4 weeks and the hours asked and earned in them."""
    asked_hr, earned_hr = weeks["pv_gain_hr"].sum(), weeks["ev_gain_hr"].sum()
    ui.kpis(
        [
            ("SPI (4 weeks)", ratio_text(spi_of_weeks(weeks)), None, SPI_WINDOW_READING),
            ("Asked in 4 weeks", f"{asked_hr:,.0f} h"),
            ("Earned in 4 weeks", f"{earned_hr:,.0f} h"),
        ],
        formulas=KPI_FORMULAS,
    )


def show_week_table(weeks: pd.DataFrame) -> None:
    """Draw one row per week with its own SPI, blank for a week that asked nothing."""
    ui.table(
        weeks[["week_start", "data_date", "pv_gain_hr", "ev_gain_hr"]].assign(
            spi_week=(weeks["ev_gain_hr"] / weeks["pv_gain_hr"]).where(weeks["pv_gain_hr"] > 0)
        ),
        key="ev_last_weeks",
        reading="ev_last_weeks",
    )


def read_pace(part: Part, earned_value: EarnedValue) -> Pace:
    """Return what the Earned Schedule section and the one since the baseline are written from."""
    since_baseline = memo_of_update(part, "since", gains_since_baseline)
    lag = memo_of_update(part, "copied_lag", copied_lag)
    schedule, gains, data_date = earned_value.schedule, earned_value.gains, part.snapshot.data_date
    window = moving_window(gains, data_date)
    since_first = gains_since_first(gains, data_date)
    weeks = window_weeks(gains, data_date, schedule.hours_per_day).drop(columns=["ev_gain_hr", "pv_gain_hr"])
    # of the tasks shown: finish_date stays the project's under a task code
    p6_finish = part.snapshot.activities["finish"].max()
    return Pace(schedule, window, since_first, lag, weeks, p6_finish, since_baseline)


def show_since_baseline(since: pd.Series | None) -> None:
    """Show the SPI and SPI(t) without the work done before the baseline was made; nothing when there was none."""
    if since is None:
        return
    made_on = ui.fmt_date(since["baseline_date"])
    ui.section(
        "Since the baseline was made",
        f"The baseline has a status date of {made_on} and work was under way: the cumulative SPI and SPI(t) carry "
        "that work. These two count only what was planned and earned since.",
    )
    ui.kpis(
        [
            (
                "SPI since the baseline",
                ratio_text(gain_ratio(since, "ev_gain_hr", "pv_gain_hr")),
                None,
                f"{since['ev_gain_hr']:,.0f} h earned / {since['pv_gain_hr']:,.0f} h planned since {made_on}. DCMA "
                "takes the same differences after an over target baseline (PAM 200.1, 3.1.2.1).",
            ),
            (
                "SPI(t) since the baseline",
                ratio_text(gain_ratio(since, "es_gain_min", "at_gain_min")),
                None,
                f"Plan time gained / time elapsed since {made_on}: 1.00 = the plan's pace.",
            ),
        ],
        formulas=KPI_FORMULAS,
    )


def show_earned_schedule(pace: Pace) -> None:
    """Show where the update stands on its plan in time, at what pace, and whether it ends on the planned finish.

    Three groups of figures, one per question, then the figures put in words (``schedule_reading``) and the
    weeks the 4 weeks' figures add up. A lag copied into the baseline is warned about under the figures.
    """
    ui.section("Earned Schedule")
    schedule = pace.schedule
    if schedule.es_date is None:
        st.caption(f"Not computed: {schedule.note}.")
        return
    pace_4w = gain_ratio(pace.window, "es_gain_min", "at_gain_min")
    pace_all = gain_ratio(pace.since_first, "es_gain_min", "at_gain_min")
    show_where_the_project_stands(schedule)
    show_paces(pace, pace_4w, pace_all)
    finishes = forecast_finishes(pace, pace_4w, pace_all)
    show_finish_cards(pace, finishes)
    show_schedule_reading(pace, finishes, pace_4w, pace_all)
    lag_notice = copied_lag_notice(*pace.lag)
    if lag_notice is not None:
        ui.notices([lag_notice])
    if not pace.weeks.empty:
        with st.expander("The weeks of the pace (4 weeks)", icon=":material/table_rows:"):
            ui.table(pace.weeks, key="ev_window_weeks", reading="ev_window_weeks")


def show_where_the_project_stands(schedule: EarnedSchedule) -> None:
    """Draw the plan reached, the time gap and SPI(t)."""
    gap = schedule.gap_calendar_d
    st.markdown("**Where the project stands**")
    ui.kpis(
        [
            ("Plan reached", ui.fmt_date(schedule.es_date)),
            ("Time gap", "n/a — every planned hour is earned" if gap is None else f"{gap:+.0f} cal. d"),
            ("SPI(t)", "–" if schedule.spi_t is None else f"{schedule.spi_t:.3f}"),
        ],
        formulas=KPI_FORMULAS,
    )


def show_paces(pace: Pace, pace_4w: float | None, pace_all: float | None) -> None:
    """Draw the two paces and say which weeks they were read over."""
    st.markdown("**At what pace**")
    ui.kpis(
        [
            ("Pace (4 weeks)", ratio_text(pace_4w)),
            ("Pace (all updates)", ratio_text(pace_all)),
        ],
        formulas=KPI_FORMULAS,
    )
    st.caption(window_text(pace.window))
    show_weeks_read(pace.since_first)


def window_text(window: pd.Series | None) -> str:
    """Write the weeks the pace is read over in words, or why there is none."""
    if window is None:
        return NO_WINDOW
    text = (
        f"Last 4 weeks: read from the update of {ui.fmt_date(window['window_start'])}, {window['weeks']} updates since"
    )
    if window["baseline_changes"]:
        text += "; the baseline changed in between, each week is read on the plan in force that week"
    if pd.isna(window["es_gain_min"]):
        text += "; not summed: a week opens on an update without a baseline of its own, or before the plan starts"
    return text + "."


def show_weeks_read(since_first: pd.Series) -> None:
    """Say how many of the weeks loaded the figures over all updates read, and why the others are left out."""
    weeks, weeks_read = int(since_first["weeks"]), int(since_first["weeks_read"])
    if weeks == 0:  # the first update: nothing to count
        return
    left_out = " A week is not summed when it opens on an update without a baseline, or before the plan starts."
    st.caption(f"All updates: {weeks_read} of {counted(weeks, 'week')} read.{left_out if weeks_read < weeks else ''}")


@dataclass(frozen=True)
class Finishes:
    """The finish dates the pace forecasts, and the pace held so far."""

    planned: pd.Timestamp | None  # at the plan's pace
    held: PaceHeld  # ``pace_held``: SPI(t), or SPI(t) since the baseline was made
    so_far: pd.Timestamp | None  # at that pace
    last_4_weeks: pd.Timestamp | None
    all_updates: pd.Timestamp | None


def forecast_finishes(pace: Pace, pace_4w: float | None, pace_all: float | None) -> Finishes:
    """Return the finish each pace leads to."""
    schedule = pace.schedule
    planned = schedule.finish_at(1.0)
    held = pace_held(schedule, pace.since_baseline)
    so_far = schedule.finish_at(held.ratio)
    return Finishes(planned, held, so_far, schedule.finish_at(pace_4w), schedule.finish_at(pace_all))


def show_finish_cards(pace: Pace, finishes: Finishes) -> None:
    """Draw the planned finish beside the forecasts, P6's and those of the paces, and the TSPI."""
    schedule = pace.schedule
    st.markdown("**Does it end on the planned finish**")
    ui.kpis(
        [
            ("Planned finish", ui.fmt_date(schedule.plan_finish)),
            ("Forecast finish (P6)", ui.fmt_date(pace.p6_finish, "n/a")),
            ("Forecast finish (pace so far)", ui.fmt_date(finishes.so_far, "n/a")),
            ("Forecast finish (4 weeks)", ui.fmt_date(finishes.last_4_weeks, "n/a")),
            ("Forecast finish (all updates)", ui.fmt_date(finishes.all_updates, "n/a")),
            ("Forecast finish (plan's pace)", ui.fmt_date(finishes.planned, "n/a")),
            ("TSPI (planned finish)", ratio_text(schedule.tspi)),
        ],
        formulas=KPI_FORMULAS,
    )


def show_schedule_reading(pace: Pace, finishes: Finishes, pace_4w: float | None, pace_all: float | None) -> None:
    """Put the figures in words, P6's finish of the tasks measured set against the pace held so far."""
    schedule, held = pace.schedule, finishes.held
    against_p6 = p6_finish_reading(
        schedule.measured_finish,
        finishes.so_far,
        held.ratio,
        held.days,
        held.baseline_date,
        update_finish=pace.p6_finish,
        at_plan_pace=finishes.planned,
    )
    reading = schedule_reading(
        schedule.gap_calendar_d,
        ui.fmt_date(schedule.es_date),
        pace_4w,
        pace_all,
        ui.fmt_date(finishes.last_4_weeks, ""),
        ui.fmt_date(finishes.all_updates, ""),
        ui.fmt_date(schedule.plan_finish),
        schedule.tspi,
        against_p6,
        calendar_days_after(schedule.measured_finish, schedule.plan_finish),
    )
    st.info(reading, icon=":material/schedule:")


def copied_lag_notice(lagging: int, behind_hr: float) -> ui.Notice | None:
    """Write why the plan reached and the forecasts may carry a lag the baseline made.

    Tasks already started and past their planned finish when the baseline was copied; None without any.
    """
    if lagging == 0:
        return None
    return ui.Notice(
        f"The baseline was already {behind_hr:,.0f} h late when copied: the forecasts keep that lag.",
        f"{counted(lagging, 'task')} in progress {'were' if lagging > 1 else 'was'} past the baseline finish then. "
        "P6 stops moving the planned dates of a task once it has started, so the plan reached, the time gap, "
        "the TSPI and the forecast finishes carry that lag from the copy on. The week after such a copy reads a "
        "catch-up as pace.",
    )


def show_earned_schedule_min_max(snapshot, baseline, cache_key: tuple) -> None:
    """Show ESmin and ESmax, the finishes they forecast and the tasks behind them.

    (analysis/against_baseline/earned_schedule_min_max.py)
    """
    ui.section("Earned Schedule min-max")
    include_level_of_effort = st.toggle(
        "Include level of effort",
        value=False,
        **ui.kept("ev_es_min_max_loe"),
        help="Off, level of effort tasks are left out: their dates follow other tasks, and one that spans the "
        "project can set ESmin by itself.",
    )
    result = memo(
        cache_key + (include_level_of_effort,), earned_schedule_min_max, snapshot, baseline, include_level_of_effort
    )
    if result.note:
        st.caption(f"Not computed: {result.note}.")
        return
    show_es_min_max_cards(result)
    show_es_min_max_reading(result)
    show_es_min_max_tasks(result, snapshot)


def working_days_text(value_wd: float | None) -> str:
    """Write a duration in working days, "n/a" without one."""
    return "n/a" if value_wd is None else f"{value_wd:.1f} wd"


def show_es_min_max_cards(result: EarnedScheduleMinMax) -> None:
    """Draw ESmin, ESmax and the finish each forecasts."""
    ui.kpis(
        [
            ("ESmin", working_days_text(result.es_min_wd)),
            ("ESmax", working_days_text(result.es_max_wd)),
            ("Forecast finish (ESmin)", ui.fmt_date(result.finish_at_es_min, "n/a")),
            ("Forecast finish (ESmax)", ui.fmt_date(result.finish_at_es_max, "n/a")),
        ],
        formulas=KPI_FORMULAS,
    )


def show_es_min_max_reading(result: EarnedScheduleMinMax) -> None:
    """Say what the figures were counted on, then put them in words (``es_min_max_reading``)."""
    st.caption(
        f"Actual time {result.actual_time_wd:.1f} wd, planned duration {result.planned_duration_wd:.1f} wd, from "
        f"{ui.fmt_date(result.plan_start)}. {ES_MIN_MAX_CLOCK}"
    )
    finish_min, finish_max = result.finish_at_es_min, result.finish_at_es_max
    st.info(
        es_min_max_reading(
            result.es_min_wd,
            ui.md_text(result.es_min_task_code),
            ui.fmt_date(finish_min, ""),
            result.es_max_wd,
            ui.md_text(result.es_max_task_code),
            ui.fmt_date(finish_max, ""),
            is_es_min_finish_earlier=finish_min is not None and finish_max is not None and finish_min < finish_max,
        ),
        icon=":material/schedule:",
    )
    if result.started_in_baseline:
        st.warning(ES_MIN_MAX_STARTED_BASELINE.format(count=result.started_in_baseline))


def show_es_min_max_tasks(result: EarnedScheduleMinMax, snapshot) -> None:
    """List the tasks behind ESmin and ESmax, with their names."""
    with st.expander("The tasks behind ESmin and ESmax"):
        names = snapshot.by_code["task_name"].reindex(result.activities.index)
        ui.table(
            result.activities.assign(task_name=names).reset_index(),
            columns=ES_MIN_MAX_COLUMNS,
            max_height=ui.TABLE_LONG,
            key="ev_es_min_max",
            reading="ev_es_min_max",
        )


def show_charts(choice: Choice, part: Part, earned_value: EarnedValue, costs: bool) -> None:
    """Draw the S-curve, the indices by update and their table, the changes of baseline marked and told."""
    changes = memo(
        ("baseline_changes", choice.code_filter),
        baseline_changes,
        choice.store,
        partial(baseline_for, link=False),
        choice.link,
        choice.code_filter,
    )
    show_scurve(choice, part, earned_value)
    show_index_trend(choice, part.baseline, earned_value.series, changes, costs)


def show_scurve(choice: Choice, part: Part, earned_value: EarnedValue) -> None:
    """Draw PV, EV, AC and the forecast, in labor hours or as a share of the BAC."""
    ui.section("S-curve")
    as_percent = st.toggle(
        "Show as % of BAC",
        value=False,
        **ui.kept("ev_pct_toggle"),
        help="Draws PV, EV, AC and the forecast as a share of the Budget at Completion instead of labour hours; "
        "each update's points over its own BAC, the curves over the BAC of the update shown. "
        "Use it to compare updates whose baselines differ in size.",
    )
    snapshot = part.snapshot
    key = ("forecast", snapshot.source, choice.code_filter)
    forecast = memo(key, forecast_curve, snapshot, baseline=False)
    series = earned_value.series
    ui.chart(
        build_scurve(
            earned_value.curve,
            series[series["data_date"] <= snapshot.data_date],
            forecast,
            snapshot.data_date,
            as_percent,
        )
    )


def show_index_trend(choice: Choice, baseline, series: pd.DataFrame, changes: pd.DataFrame, costs: bool) -> None:
    """Draw the performance indices of each update, say which baselines they read, and list them."""
    ui.section(
        "Performance indices by update",
        f"1.00 = on plan; the dotted line marks :red-background[**{INDEX_ALERT:g}**], the usual alert threshold.",
    )
    ui.chart(build_index_trend(series, drawn_indices(series, costs), changes["data_date"].tolist()))
    st.caption(own_baselines_text(series, baseline.is_planned, uncertain_updates(choice.store)))
    if not changes.empty:
        show_baseline_changes(changes)
    # VAC and the actual hours of baselined work are read above, for the update shown
    hidden = ["bac_hr", "vac_hr", "ac_baselined_hr"] + ([] if costs else COST_COLUMNS)
    ui.table(series.drop(columns=[*hidden, "baseline_changed"]), key="ev_updates", reading="ev_updates")


def drawn_indices(series: pd.DataFrame, costs: bool) -> dict[str, str]:
    """Return the indices charted, column to name; the cost SPI first when costs are shown and there is one."""
    indices = {
        "spi": "SPI (labor units)",
        "spi_4w": "SPI (4 weeks)",
        "bei_dcma": "BEI (DCMA)",
        "productivity": "EV / AC (baselined work)",
    }
    if costs and series["spi_cost"].notna().any():
        indices = {"spi_cost": "SPI", **indices}
    return indices


def uncertain_updates(store) -> int:
    """Return the number of updates of the series read against a probable baseline or one chosen by hand."""
    kinds = [kind_of(baseline_for(update, link=False)) for update in store]
    return sum(kind in (KIND_PROBABLE, KIND_CHOSEN) for kind in kinds)


def own_baselines_text(series: pd.DataFrame, is_planned: bool, uncertain: int) -> str:
    """Say which baseline the points of the series are read against, and how many updates are left blank.

    ``uncertain``: the updates read against a probable baseline or one chosen by hand.
    """
    against = "its own planned dates (`target_*`)" if is_planned else "its own baseline"
    text = f"Each update is read against {against}, true at its status date."
    if uncertain:
        which = f"{counted(uncertain, 'update')} on an uncertain baseline: see the Baseline window."
        text = f"{text.removesuffix('.')}, but {which}"
    without = int(series["bac_hr"].isna().sum())
    if without:
        text += f" Left blank, without a baseline at hand: {counted(without, 'update')}."
    return text


def show_baseline_changes(changes: pd.DataFrame) -> None:
    """Tell each change of baseline: the indices on each side of one are not one trend."""
    told = "\n".join(f"- {ui.md_text(baseline_change_text(change))}" for _, change in changes.iterrows())
    st.info(f"The indices on each side of a new baseline are not one trend.\n{told}", icon=":material/flag:")


def show_activity_detail(snapshot, baseline, point, earned_values: pd.DataFrame) -> None:
    """List the earned hours of each baseline task, and what the totals leave out."""
    with st.expander(f"Earned hours by task ({ui.stamp(snapshot.data_date)})"):
        # earned() names the EV basis values bl_*: here they carry their own name, apart from the BL columns
        values = earned_values.reset_index().rename(columns=EV_BASIS_COLUMNS)
        # the tasks BAC, PV and EV total: the baseline tasks the update holds (deleted ones below)
        activities, gone = values[values["in_snapshot"]], values[~values["in_snapshot"]]
        show_earned_tasks(activities, snapshot, baseline)
        show_tasks_left_out(point)
        if not gone.empty:
            show_deleted_tasks(gone, snapshot, baseline, point)


def show_earned_tasks(activities: pd.DataFrame, snapshot, baseline) -> None:
    """Draw the table of the baseline tasks the update holds, and its download."""
    ui.table(
        activities,
        columns=ACTIVITY_COLUMNS,
        max_height=ui.TABLE_LONG,
        key="ev_tasks",
        reading="ev_tasks",
        empty="No baseline task is in this update: the table lists the baseline tasks the update still holds.",
    )
    st.caption(
        f"EV budget and EV finish: the hours and finish PV and EV are computed from, under the earned value "
        f"basis {EV_BASES[baseline.ev_basis]} (Baseline window); not P6's BL Project columns."
    )
    csv_download(
        activities[ACTIVITY_COLUMNS].assign(note=baseline_note(baseline)),
        f"earned_{ui.stamp(snapshot.data_date)}.csv",
        sources=sources_of(snapshot, baseline=baseline),
    )


def show_tasks_left_out(point) -> None:
    """Say which tasks earn on another technique than theirs, and which are not in the baseline."""
    fallback = point.not_modelled
    if fallback:
        st.caption(f"EV technique not modelled (task % complete used instead) for {counted_names(fallback)}")
    missing = point.unbaselined
    if missing:
        st.caption(
            f"Not in the baseline (earn nothing; their actual hours count in AC, not in this table): "
            f"{ui.md_text(', '.join(missing))}"
        )


def show_deleted_tasks(gone: pd.DataFrame, snapshot, baseline, point) -> None:
    """Say which baseline tasks the update no longer holds, and offer them as a file."""
    st.caption(
        f"In the baseline, no longer in the update ({point.pv_deleted_hr:,.1f} h of PV): left out of "
        "this table, BAC, PV and EV, as P6 totals the tasks of the current project: "
        f"{ui.md_text(', '.join(gone['task_code']))}"
    )
    csv_download(
        gone[ACTIVITY_COLUMNS].assign(note=baseline_note(baseline)),
        f"earned_deleted_{ui.stamp(snapshot.data_date)}.csv",
        label="Download deleted tasks (CSV)",
        key="ev_deleted_csv",
        sources=sources_of(snapshot, baseline=baseline),
    )


show_page()
