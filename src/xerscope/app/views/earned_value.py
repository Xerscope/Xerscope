from functools import partial

import pandas as pd
import streamlit as st

from xerscope.analysis import builtin_standards
from xerscope.analysis.baseline import EV_BASES
from xerscope.analysis.confidence import (
    CONFIDENCE_LOW_BELOW,
    changed_tasks,
    confidence_pct,
    confidence_reading,
    tasks_since_baseline,
)
from xerscope.analysis.earned_schedule_min_max import EarnedScheduleMinMax, earned_schedule_min_max
from xerscope.analysis.ev_anomalies import ev_anomalies
from xerscope.analysis.ev_since_baseline import gains_since_baseline, pace_held
from xerscope.analysis.evm import (
    EarnedSchedule,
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
from xerscope.analysis.readings import (
    ES_MIN_MAX_CLOCK,
    ES_MIN_MAX_STARTED_BASELINE,
    KPI_FORMULAS,
    SPI_WINDOW_READING,
    baseline_change_text,
    es_min_max_reading,
    p6_finish_reading,
    schedule_reading,
)
from xerscope.analysis.variance_by_group import WBS_LEVEL_1, group_of_tasks, variance_by_group, variance_reading
from xerscope.analysis.week_by_week import tasks_of_the_weeks, weeks_on_their_schedule
from xerscope.app import ui
from xerscope.app.baselines import baseline_for, baseline_for_checks
from xerscope.app.cache import (
    memo,
    metric_result,
)
from xerscope.app.code_picker import pick_code_filter
from xerscope.app.downloads import (
    costs_shown,
    csv_download,
    sources_of,
)
from xerscope.app.session import counted
from xerscope.app.state import (
    baseline_warnings,
    checks_rule,
    page_header,
    require_store,
    snapshot_picker,
)
from xerscope.viz.charts import INDEX_ALERT, build_index_trend, build_scurve

COST_COLUMNS = ["bac_cost", "pv_cost", "ev_cost", "spi_cost"]
COST_MEASURES = ["BAC cost", "PV cost", "EV cost", "SPI"]  # the rows of the calculation table that read costs
BEI_METRIC_IDS = {"P6": "P6-13", "DCMA": "DCMA-14"}  # the BEI check of each built-in standard
NO_WINDOW = "Last 4 weeks: no update dated at least 28 days before this one, nothing to read."
# ratios, missing on the first update (spi_4w: until an update is 28 days old)
INDEX_COLUMNS = ["spi", "spi_4w", "spi_cost", "productivity", "cpi", "bei_p6", "bei_dcma"]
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


def format_points(change: float) -> str:
    return f"{change:+.1f} pts this week"


def format_index_change(change: float) -> str:
    return f"{change:+.2f}"


def formatted_change(row: pd.Series, previous: pd.Series | None, column: str, formatter) -> str | None:
    """Formatted change of ``column`` against the previous update, None when either side is missing."""
    change = change_since_previous(row, previous, column)
    return None if change is None else formatter(change)


def cost_spi_text(row: pd.Series, template: str = "{:.2f}") -> str:
    """The cost SPI, or why there is none."""
    if pd.notna(row["spi_cost"]):
        return template.format(row["spi_cost"])
    return "n/a — no cost in the baseline" if not row["bac_cost"] else "n/a — no planned value cost yet"


def show_kpis(row: pd.Series, previous: pd.Series | None, costs: bool) -> None:
    cost_card = (
        "SPI",
        cost_spi_text(row),
        formatted_change(row, previous, "spi_cost", format_index_change),
        "EV cost / PV cost; P6 column: Schedule Performance Index",
    )
    ui.kpis(
        [
            (
                "Percent complete",
                f"{row['ev_pct']:.1f} %",
                formatted_change(row, previous, "ev_pct", format_points),
                "EV / BAC (BCWP / BAC)",
            ),
            ("Percent scheduled", f"{row['pv_pct']:.1f} %", None, "PV / BAC (BCWS / BAC)"),
            *([cost_card] if costs else []),
            (
                "SPI (labor units)",
                ui.fmt_number(row["spi"], "{:.2f}"),
                formatted_change(row, previous, "spi", format_index_change),
                "EV / PV in labor hours; P6 column: Schedule Performance Index - Labor Units",
            ),
            ("SV", f"{row['sv_hr']:+,.0f} h", None, "EV − PV"),
            (
                "BEI (P6 / DCMA)",
                " / ".join(ui.fmt_number(value, "{:.2f}") for value in (row["bei_p6"], row["bei_dcma"])),
                None,
                (
                    "P6 (P6-13): completed / every baseline task, milestones and LOE out; "
                    "DCMA (DCMA-14): completed / due by the status date, no baseline finish = due"
                ),
            ),
            (
                "EAC",
                f"{row['eac_hr']:,.0f} h",
                # the signed number first: st.metric colours the delta by the sign it starts with
                f"{row['vac_hr']:+,.0f} h",
                "AC + remaining hours. The delta is the VAC = BAC − EAC: negative = overrun",
            ),
        ],
        formulas=KPI_FORMULAS,
    )


def ratio_text(ratio: float | None) -> str:
    return "–" if ratio is None else f"{ratio:.2f}"


def show_last_four_weeks(weeks: pd.DataFrame, tasks: pd.DataFrame) -> None:
    """Whether each of the last weeks held the schedule that opened it: the SPI of the window, then its weeks.

    ``weeks``: ``weeks_on_their_schedule`` in the window of the update shown; ``tasks``: ``tasks_of_the_weeks`` of
    these. It reads no baseline.
    """
    ui.section(
        "The last 4 weeks",
        "Each week read on the update that opens it: what it had left to do by the next status date, and what the "
        "next update reports done. No baseline is read.",
    )
    if weeks.empty:
        st.caption(NO_WINDOW)
        return
    first, last = ui.fmt_date(weeks["week_start"].min()), ui.fmt_date(weeks["data_date"].max())
    st.caption(f"{first} → {last}, read over {counted(len(weeks) + 1, 'update')}.")
    asked_hr, earned_hr = weeks["pv_gain_hr"].sum(), weeks["ev_gain_hr"].sum()
    ui.kpis(
        [
            ("SPI (4 weeks)", ratio_text(spi_of_weeks(weeks)), None, SPI_WINDOW_READING),
            ("Asked in 4 weeks", f"{asked_hr:,.0f} h", None, "Work left in each week's opening update, due that week."),
            ("Earned in 4 weeks", f"{earned_hr:,.0f} h", None, "Rise of the % complete x the budgeted hours."),
        ],
        formulas=KPI_FORMULAS,
    )
    ui.table(
        weeks[["week_start", "data_date", "pv_gain_hr", "ev_gain_hr"]].assign(
            spi_week=(weeks["ev_gain_hr"] / weeks["pv_gain_hr"]).where(weeks["pv_gain_hr"] > 0)
        ),
        key="ev_last_weeks",
        reading="ev_last_weeks",
    )
    show_confidence(tasks, "ev_weeks_changed", "SPI (4 weeks)")


def show_confidence(tasks: pd.DataFrame, key: str, index: str) -> None:
    """Show how far ``index`` can be trusted given the tasks that changed (``confidence``), then these tasks."""
    share = confidence_pct(tasks)
    if share is None:
        return
    show = ui.caveat if share < CONFIDENCE_LOW_BELOW else st.caption
    show(confidence_reading(tasks, index))
    changed = changed_tasks(tasks)
    if changed.empty:
        return
    with st.expander(f"The tasks that changed ({changed.index.nunique()})", icon=":material/table_rows:"):
        columns = ["task_name", "change", "budget_before_hr", "budget_now_hr", "pct_prev", "pct_now", "pv_hr", "ev_hr"]
        first = ["week_start", "task_code"] if "week_start" in changed else ["task_code"]
        ui.table(
            changed.rename_axis("task_code").reset_index()[[*first, *columns, "ev_now_hr"]],
            key=key,
            reading="ev_changed_tasks",
        )


def window_text(window: pd.Series | None) -> str:
    """The weeks the pace is read over in words, or why there is none."""
    if window is None:
        return NO_WINDOW
    text = (
        f"Last 4 weeks: read from the update of {ui.fmt_date(window['window_start'])}, {window['weeks']} updates since"
    )
    if window["baseline_changes"]:
        text += "; the baseline changed in between, each week is read on the plan in force that week"
    if pd.isna(window["es_gain_min"]):
        text += "; not summed: a week opens on an update without a baseline of its own"
    return text + "."


def copied_lag_text(lagging: int, behind_hr: float) -> str | None:
    """Why the plan reached and the forecasts may carry a lag the baseline made.

    Tasks already started and past their planned finish when the baseline was copied; None without any.
    """
    if lagging == 0:
        return None
    return (
        f"{lagging} task{'s' if lagging > 1 else ''} in progress {'were' if lagging > 1 else 'was'} already past "
        f"the baseline finish when the baseline was copied, {behind_hr:,.0f} h behind. P6 stops moving the planned "
        "dates of a task once it has started: a baseline copied from a project under way keeps that lag, and the "
        "plan reached, the time gap, the TSPI and the forecast finishes carry it from the copy on. The week after "
        "such a copy reads a catch-up as pace."
    )


def show_since_baseline(since: pd.Series | None) -> None:
    """The SPI and SPI(t) without the work done before the baseline was made; nothing when there was none."""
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


def show_anomalies(anomalies: pd.DataFrame) -> None:
    """The updates whose hours do not add up, warned about; nothing when there is none."""
    if anomalies.empty:
        return
    count = anomalies["data_date"].nunique()
    st.warning(
        f"{counted(count, 'update')} up to this one {'has' if count == 1 else 'have'} earned and actual hours that do "
        "not add up: CPI, EV / AC and the weekly gains of these weeks are to be read with care.",
        icon=":material/warning:",
    )
    with st.expander("The hours that do not add up", icon=":material/table_rows:"):
        ui.table(anomalies, key="ev_anomalies", reading="ev_anomalies")


def show_earned_schedule(
    schedule: EarnedSchedule,
    window: pd.Series | None,
    since_first: pd.Series,
    lag: tuple[int, float],
    weeks: pd.DataFrame,
    p6_finish: pd.Timestamp | None,
    since_baseline: pd.Series | None,
) -> None:
    """Where the update stands on its plan in time, at what pace, and whether it ends on the planned finish.

    Three groups of figures, one per question, then the figures put in words (``schedule_reading``) and the
    weeks the 4 weeks' figures add up (``window_weeks``). ``lag``: ``copied_lag`` of the update, warned
    about under the figures. ``p6_finish``: the finish P6 forecasts, set against the pace held so far: SPI(t),
    or SPI(t) ``since_baseline`` was made (``gains_since_baseline``) when work was under way then.
    """
    ui.section(
        "Earned Schedule",
        "The schedule read in time: where the project stands on its plan, at what pace it moves, and whether it "
        "ends on the planned finish.",
    )
    if schedule.es_date is None:
        st.caption(f"Not computed: {schedule.note}.")
        return
    gap = schedule.gap_calendar_d
    pace_4w = gain_ratio(window, "es_gain_min", "at_gain_min")
    pace_all = gain_ratio(since_first, "es_gain_min", "at_gain_min")
    finish_planned = schedule.finish_at(1.0)
    held = pace_held(schedule, since_baseline)
    finish_so_far = schedule.finish_at(held.ratio)
    finish_4w, finish_all = schedule.finish_at(pace_4w), schedule.finish_at(pace_all)
    st.markdown("**Where the project stands**")
    ui.kpis(
        [
            (
                "Plan reached",
                ui.fmt_date(schedule.es_date),
                None,
                "The date at which the baseline held the hours earned now. Before the status date: behind "
                "the plan; after it: ahead.",
            ),
            (
                "Time gap",
                "n/a — every planned hour is earned" if gap is None else f"{gap:+.0f} cal. d",
                None,
                "Plan reached − status date, in calendar days, weekends included; negative = behind. Compare "
                "updates measured against the same baseline: a baseline made again starts near zero. SV is "
                "the same gap in hours.",
            ),
            (
                "SPI(t)",
                "–" if schedule.spi_t is None else f"{schedule.spi_t:.3f}",
                None,
                "Earned schedule / actual time; 1.00 = on plan. Unlike SPI it does not come back to 1 at the "
                "end of a late project.",
            ),
        ],
        formulas=KPI_FORMULAS,
    )
    st.markdown("**At what pace**")
    ui.kpis(
        [
            (
                "Pace (4 weeks)",
                ratio_text(pace_4w),
                None,
                "Plan time gained / time elapsed over the same weeks: 1.00 = the plan's pace.",
            ),
            (
                "Pace (all updates)",
                ratio_text(pace_all),
                None,
                "The same over every week read since the first update loaded: steadier, slower to show a change.",
            ),
        ],
        formulas=KPI_FORMULAS,
    )
    st.caption(window_text(window))
    st.markdown("**Does it end on the planned finish**")
    ui.kpis(
        [
            ("Planned finish", ui.fmt_date(schedule.plan_finish), None, "The last planned finish of the baseline."),
            (
                "Forecast finish (P6)",
                ui.fmt_date(p6_finish, "n/a"),
                None,
                "The latest finish of the update, as P6 scheduled what is left: the durations entered, not the "
                "pace held. Compare it with the next one.",
            ),
            (
                "Forecast finish (pace so far)",
                ui.fmt_date(finish_so_far, "n/a"),
                None,
                "When the plan ends if what is left of it is done at the SPI(t) of this update; since the baseline "
                "was made when work was under way then: the text below says how many days that covers.",
            ),
            (
                "Forecast finish (4 weeks)",
                ui.fmt_date(finish_4w, "n/a"),
                None,
                "When the plan ends if what is left of it is done at the pace of the last four weeks. It moves a "
                "lot from week to week: read it with the one below.",
            ),
            (
                "Forecast finish (all updates)",
                ui.fmt_date(finish_all, "n/a"),
                None,
                "The same at the pace of every week read since the first update loaded: steadier, slower to "
                "show a change.",
            ),
            (
                "Forecast finish (plan's pace)",
                ui.fmt_date(finish_planned, "n/a"),
                None,
                "The same if what is left goes exactly as planned: the time gap of today is kept, neither caught "
                "up nor made worse. An earlier finish needs a pace above 1.00.",
            ),
            (
                "TSPI (planned finish)",
                ratio_text(schedule.tspi),
                None,
                "The pace needed from now on to end on the planned finish, to set against the paces above. Up "
                "to 1.00 the date holds; from 1.00 to 1.10 it can be caught up; above 1.10 it rarely is (Lipke). "
                "Empty once the planned finish is passed.",
            ),
        ],
        formulas=KPI_FORMULAS,
    )
    against_p6 = p6_finish_reading(p6_finish, finish_so_far, held.ratio, held.days, held.baseline_date)
    reading = schedule_reading(
        gap,
        ui.fmt_date(schedule.es_date),
        pace_4w,
        pace_all,
        ui.fmt_date(finish_4w, ""),
        ui.fmt_date(finish_all, ""),
        ui.fmt_date(schedule.plan_finish),
        schedule.tspi,
        against_p6,
    )
    st.info(reading, icon=":material/schedule:")
    lag_text = copied_lag_text(*lag)
    if lag_text is not None:
        st.warning(lag_text, icon=":material/warning:")
    if not weeks.empty:
        with st.expander("The weeks of the pace (4 weeks)", icon=":material/table_rows:"):
            ui.table(weeks, key="ev_window_weeks", reading="ev_window_weeks")


def show_variance_by_group(snapshot, baseline, earned_values: pd.DataFrame) -> None:
    """Who carries the variance: the SV of the page by WBS level 1 or by the values of a task code, and in words."""
    ui.section(
        "Who carries the variance",
        "The SV above, shared out: which part of the WBS, discipline or contractor is behind plan, and by how much.",
    )
    group = st.selectbox(
        "Share the variance by",
        [WBS_LEVEL_1, *dict.fromkeys(snapshot.code_values["code_type"])],
        help="WBS level 1, or a task code of the update (ACTVTYPE in the file). Pick the one that says who does the "
        "work: the first row is then who to call.",
        key="ev_variance_group",
    )
    groups = variance_by_group(earned_values, group_of_tasks(snapshot, group), snapshot.by_code["total_float_d"])
    st.info(ui.md_text(variance_reading(groups)), icon=":material/groups:")
    ui.table(
        groups,
        key="ev_variance",
        reading="ev_variance",
    )
    csv_download(
        groups.assign(split_by=group),
        f"variance_{ui.stamp(snapshot.data_date)}.csv",
        "Download the variance by group (CSV)",
        key="ev_variance_csv",
        sources=sources_of(snapshot, baseline=baseline),  # as the page's other downloads: prepared once for all
    )


def show_costs_ignored(snapshot) -> None:
    """Costs off: say how many assignments of the file carry a cost, so the switch is findable."""
    priced = priced_assignment_count(snapshot)
    if priced:
        st.caption(
            f"Costs ignored: {priced} of {len(snapshot.assignments)} assignments carry a cost in the file "
            "(resource prices). Turn on Costs in the sidebar to see P6's cost SPI."
        )


def show_calculation(row: pd.Series, baseline, snapshot, point, costs: bool) -> None:
    with st.expander("How it is calculated", icon=":material/calculate:"):
        bac, planned, earned_hours, actual = row["bac_hr"], row["pv_hr"], row["ev_hr"], row["ac_hr"]
        baselined_actual = row["ac_baselined_hr"]
        # one decimal: a result and the operands shown beside it agree to 0.1 h
        settings = etc_settings(snapshot)
        counts = etc_technique_counts(settings)
        etc_counts = " · ".join(f"{item.etc_technique}: {item.wbs} WBS" for item in counts.itertuples())
        with_pf = settings_using_pf(settings)
        calculation = pd.DataFrame(
            [
                (
                    "BAC",
                    f"Σ baseline labor hours of the tasks the update holds ({EV_BASES[baseline.ev_basis]})",
                    f"{bac:,.1f} h",
                    "Budget At Completion - Labor Units",
                ),
                (
                    "PV",
                    "Σ BL hours × Schedule % Complete (working time elapsed between the EV start and EV finish "
                    "of the earned value basis, on the task's calendar, at the status date)",
                    f"{planned:,.1f} h  ({row['pv_pct']:.1f} % of BAC)",
                    "Planned Value Labor Units",
                ),
                (
                    "EV",
                    "Σ BL hours × Performance % Complete (WBS EV technique: task %, 0/100, 50/50 or custom)",
                    f"{earned_hours:,.1f} h  ({row['ev_pct']:.1f} % of BAC)",
                    "Earned Value Labor Units",
                ),
                ("AC", "Σ actual labor hours", f"{actual:,.1f} h", "Actual Labor Units"),
                (
                    "SPI (labor units)",
                    "EV / PV",
                    f"{earned_hours:,.1f} / {planned:,.1f} = {ui.fmt_number(row['spi'], '{:.2f}')}",
                    "Schedule Performance Index - Labor Units",
                ),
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
                (
                    "SV",
                    "EV − PV",
                    f"{earned_hours:,.1f} − {planned:,.1f} = {row['sv_hr']:+,.1f} h",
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
                    f"{actual:,.1f} + {row['etc_hr']:,.1f} = {row['eac_hr']:,.1f} h",
                    "Estimate At Completion - Labor Units",
                ),
                (
                    "CPI (labor units)",
                    "EV / AC, all actual hours",
                    f"{earned_hours:,.1f} / {actual:,.1f} = {ui.fmt_number(row['cpi'], '{:.2f}')}",
                    "Cost Performance Index - Labor Units",
                ),
                (
                    "EV / AC (baselined work)",
                    "EV / AC without the hours of tasks the baseline does not have: EV exists only for "
                    "baselined tasks, so those hours would lower the ratio",
                    f"{earned_hours:,.1f} / {baselined_actual:,.1f} = {ui.fmt_number(row['productivity'], '{:.2f}')}",
                    "not a P6 column: P6 divides by all actual units (CPI above)",
                ),
            ],
            columns=["measure", "formula", "this update", "P6 column"],
        )[["measure", "P6 column", "formula", "this update"]]  # the value stays last
        if not costs:
            calculation = calculation[~calculation["measure"].isin(COST_MEASURES)]
        ui.table(
            calculation,
            key="ev_calculation",
            reading="ev_calculation",
            overrides={"this update": st.column_config.TextColumn(ui.stamp(snapshot.data_date))},  # the date it holds
        )
        if not with_pf.empty:
            st.warning(
                f"ETC / EAC computed as remaining hours; {len(with_pf)} WBS use a performance factor: "
                + ", ".join(f"{ui.md_text(item.wbs_code)} ({item.etc_technique})" for item in with_pf.itertuples()),
                icon=":material/warning:",
            )
        curves = point.not_modelled_cost if costs else []
        if curves:
            st.caption(
                "PV cost: resource curves not modelled (linear spread used) for " + ui.md_text(", ".join(curves[:20]))
            )
        st.caption(
            "BEI is a count, not hours: completed tasks / tasks due by the status date "
            "(see Schedule health for the list)."
        )


def _what_measures(snapshot, store) -> str:
    """Return what gives the update shown a baseline: the choice of the window serves the latest one alone."""
    if snapshot.source == store.latest.source:
        return "Choose a baseline from the sidebar's Baseline line"
    return "An update before the latest is read on the one its file names: put the P6 XML export next to the files"


def own_baselines_text(series: pd.DataFrame, is_planned: bool) -> str:
    """Which baseline the points of the series are read against, and how many updates are left blank."""
    against = "its own planned dates (`target_*`)" if is_planned else "its own baseline"
    text = f"Each update is read against {against}, true at its status date."
    without = int(series["bac_hr"].isna().sum())
    if without:
        text += f" Left blank, without a baseline at hand: {counted(without, 'update')}."
    return text


def show_charts(
    series: pd.DataFrame, curve: pd.DataFrame, snapshot, baseline, costs: bool, code_filter, changes: pd.DataFrame
) -> None:
    """The S-curve, the indices by update and their table; ``changes``: ``baseline_changes``, marked and told."""
    ui.section(
        "S-curve",
        "Planned value from the baseline, earned value and actual hours per update, "
        "then the forecast of remaining hours.",
    )
    as_percent = st.toggle(
        "Show as % of BAC",
        value=False,
        key="ev_pct_toggle",
        help="Draws PV, EV, AC and the forecast as a share of the Budget at Completion instead of labour hours; "
        "each update's points over its own BAC, the curves over the BAC of the update shown. "
        "Use it to compare updates whose baselines differ in size.",
    )
    forecast = memo(("forecast", snapshot.source, code_filter), forecast_curve, snapshot, baseline=False)
    ui.chart(
        build_scurve(
            curve,
            series[series["data_date"] <= snapshot.data_date],
            forecast,
            snapshot.data_date,
            as_percent,
        )
    )

    ui.section(
        "Performance indices by update",
        f"1.00 = on plan; the dotted line marks {INDEX_ALERT:g}, the usual alert threshold.",
    )
    indices = {
        "spi": "SPI (labor units)",
        "spi_4w": "SPI (4 weeks)",
        "bei_dcma": "BEI (DCMA)",
        "productivity": "EV / AC (baselined work)",
    }
    if costs and series["spi_cost"].notna().any():
        indices = {"spi_cost": "SPI", **indices}
    ui.chart(build_index_trend(series, indices, changes["data_date"].tolist()))
    st.caption(own_baselines_text(series, baseline.is_planned))
    if not changes.empty:
        told = "\n".join(f"- {ui.md_text(baseline_change_text(change))}" for _, change in changes.iterrows())
        st.info(f"The indices on each side of a new baseline are not one trend.\n{told}", icon=":material/flag:")
    # VAC and the actual hours of baselined work are read above, for the update shown
    hidden = ["bac_hr", "vac_hr", "ac_baselined_hr"] + ([] if costs else COST_COLUMNS)
    # the first update has no PV yet: its indices are missing, written as a dash
    shown, overrides = ui.numbers_as_text(series.drop(columns=[*hidden, "baseline_changed"]), INDEX_COLUMNS)
    ui.table(shown, overrides=overrides, key="ev_updates", reading="ev_updates")


def show_activity_detail(snapshot, baseline, point, earned_values: pd.DataFrame) -> None:
    with st.expander(f"Earned hours by task ({ui.stamp(snapshot.data_date)})"):
        # earned() names the EV basis values bl_*: here they carry their own name, apart from the BL columns
        values = earned_values.reset_index().rename(columns=EV_BASIS_COLUMNS)
        # the tasks BAC, PV and EV total: the baseline tasks the update holds (deleted ones below)
        activities, gone = values[values["in_snapshot"]], values[~values["in_snapshot"]]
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
            activities[ACTIVITY_COLUMNS],
            f"earned_{ui.stamp(snapshot.data_date)}.csv",
            sources=sources_of(snapshot, baseline=baseline),
        )
        fallback = point.not_modelled
        if fallback:
            st.caption(
                f"EV technique not modelled (task % complete used instead): {ui.md_text(', '.join(fallback[:20]))}"
            )
        missing = point.unbaselined
        if missing:
            st.caption(
                f"Not in the baseline (earn nothing; their actual hours count in AC, not in this table): "
                f"{ui.md_text(', '.join(missing))}"
            )
        if not gone.empty:
            st.caption(
                f"In the baseline, no longer in the update ({point.pv_deleted_hr:,.1f} h of PV): left out of "
                "this table, BAC, PV and EV, as P6 totals the tasks of the current project: "
                f"{ui.md_text(', '.join(gone['task_code']))}"
            )
            csv_download(
                gone[ACTIVITY_COLUMNS],
                f"earned_deleted_{ui.stamp(snapshot.data_date)}.csv",
                label="Download deleted tasks (CSV)",
                key="ev_deleted_csv",
                sources=sources_of(snapshot, baseline=baseline),
            )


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


def show_earned_schedule_min_max(snapshot, baseline, cache_key: tuple) -> None:
    """Show ESmin and ESmax, the finishes they forecast and the tasks behind them.

    (analysis/earned_schedule_min_max.py)
    """
    ui.section(
        "Earned Schedule min-max",
        "The Earned Schedule read task by task: where the most delayed and the most advanced paths stand on the "
        "baseline, and the finish each gives if what is left goes as planned.",
    )
    include_level_of_effort = st.toggle(
        "Include level of effort",
        value=False,
        key="ev_es_min_max_loe",
        help="Off, level of effort tasks are left out: their dates follow other tasks, and one that spans the "
        "project can set ESmin by itself.",
    )
    result = memo(
        cache_key + (include_level_of_effort,), earned_schedule_min_max, snapshot, baseline, include_level_of_effort
    )
    if result.note:
        st.caption(f"Not computed: {result.note}.")
        return

    def working_days(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.1f} wd"

    ui.kpis(
        [
            (
                "ESmin",
                working_days(result.es_min_wd),
                None,
                "The most delayed path: the lowest baseline position, float added, of the tasks below 100 %.",
            ),
            (
                "ESmax",
                working_days(result.es_max_wd),
                None,
                "The most advanced path: the highest baseline position of the tasks above 0 %.",
            ),
            (
                "Forecast finish (ESmin)",
                ui.fmt_date(result.finish_at_es_min, "n/a"),
                None,
                "When the plan ends if the most delayed path sets the finish and what is left goes as planned.",
            ),
            (
                "Forecast finish (ESmax)",
                ui.fmt_date(result.finish_at_es_max, "n/a"),
                None,
                "The same for the most advanced path.",
            ),
        ],
        formulas=KPI_FORMULAS,
    )
    show_es_min_max_reading(result)
    with st.expander("The tasks behind ESmin and ESmax"):
        names = snapshot.by_code["task_name"].reindex(result.activities.index)
        ui.table(
            result.activities.assign(task_name=names).reset_index(),
            columns=ES_MIN_MAX_COLUMNS,
            max_height=ui.TABLE_LONG,
            key="ev_es_min_max",
            reading="ev_es_min_max",
        )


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
# the chain of the updates, each true until the next: the same for whichever update is shown
weeks = memo(("weeks_on_their_schedule", code_filter), weeks_on_their_schedule, store, code_filter, link)
last_weeks = weeks_in_window(weeks, snapshot.data_date)
changed_weeks = memo(
    ("tasks_of_the_weeks", snapshot.source, code_filter), tasks_of_the_weeks, store, last_weeks, code_filter, link
)
if baseline is None:
    if not last_weeks.empty:
        show_last_four_weeks(last_weeks, changed_weeks)
    ui.need(f"No baseline for this update. {_what_measures(snapshot, store)}, or show another update.")
    st.stop()
if baseline.bac_hours <= 0:
    st.warning(
        f"The baseline ({ui.md_text(baseline.label)}) has no budgeted labor hours, so there is nothing to earn. "
        "Export the BL with resource assignments (TASK.target_work_qty / TASKRSRC)."
    )
    st.stop()

part, part_baseline = update_and_baseline_of_code(snapshot, baseline, code_filter)
if code_filter is not None:
    st.caption(
        f"Filtered on {ui.md_text(code_filter.type_name)}: BAC, PV, EV, AC, ETC, BEI, ESmin, ESmax and the curves "
        "count only the tasks of the values picked, read in each update."
    )
    if part_baseline.bac_hours <= 0:
        st.info("The tasks of the values picked hold no budgeted labor hours in the baseline: nothing to earn.")
        st.stop()

# which baseline: its label alone is not unique (two baselines of one P6 XML export with the same data
# date); its source and the project it was read from are ("planned dates" baselines differ per update);
identity = (baseline.label, baseline.source, baseline.snapshot.source, baseline.snapshot.project_id)
cache_key = ("evm", *identity, baseline.ev_basis, code_filter)
update_key = (snapshot.source, str(snapshot.data_date))
# the update's lists (techniques not modelled, tasks not in the baseline, curves) as its KPIs computed them
point = memo(cache_key + ("point", *update_key), ev_point, part, part_baseline)
earned_values = memo(cache_key + ("earned", *update_key), earned, part, part_baseline)
curve = memo(cache_key + ("pv", *update_key), pv_curve, part_baseline, part)
schedule = memo(cache_key + ("schedule", *update_key), earned_schedule, part, part_baseline)
# every week on the plan in force that week: the same for whichever update is shown
gains = memo(
    ("evm_weekly", code_filter),
    weekly_gains,
    store,
    partial(baseline_for, link=False),
    st.session_state.get("guid_link", False),
    code_filter,
)
# each update on its own baseline: the same for whichever update is shown
series = memo(
    ("evm_series", code_filter),
    evm_series_on_own_baselines,
    store,
    partial(baseline_for, link=False),  # linked in the series, on each update's own renumbered tasks
    st.session_state.get("guid_link", False),
    code_filter,
)
standards = builtin_standards()
bei_metrics = {code: standards[code][metric_id] for code, metric_id in BEI_METRIC_IDS.items()}
# each update's BEI, a check, against the baseline assigned in that update (as Health computes it), from the
# session's cache when Health or Audit computed it, not kept otherwise; on a task code, computed on its
# tasks (the cache holds the whole project's)
bei = memo(
    ("bei", repr(bei_metrics), code_filter),
    bei_series,
    store,
    bei_metrics,
    baseline_for_checks,
    partial(metric_result, store=store, keep=False),
    code_filter,
)
series = series.merge(bei, on="data_date", how="left")
series = series.merge(spi_by_window(weeks), on="data_date", how="left")
row, previous = update_and_previous(series, snapshot.data_date)

costs = costs_shown()
show_kpis(row, previous, costs)
if not baseline.is_planned:  # planned dates are the update's own: nothing to compare it with
    compared = memo(cache_key + ("confidence", *update_key), tasks_since_baseline, snapshot, baseline, code_filter)
    show_confidence(compared, "ev_changed", "SPI")
if not costs:
    show_costs_ignored(snapshot)
show_calculation(row, baseline, snapshot, point, costs)
show_anomalies(ev_anomalies(series[series["data_date"] <= snapshot.data_date]))
show_variance_by_group(part, baseline, earned_values)
show_last_four_weeks(last_weeks, changed_weeks)
since_baseline = memo(cache_key + ("since", *update_key), gains_since_baseline, part, part_baseline)
show_since_baseline(since_baseline)
lag = memo(cache_key + ("copied_lag", *update_key), copied_lag, part, part_baseline)
show_earned_schedule(
    schedule,
    moving_window(gains, snapshot.data_date),
    gains_since_first(gains, snapshot.data_date),
    lag,
    window_weeks(gains, snapshot.data_date, schedule.hours_per_day).drop(columns=["ev_gain_hr", "pv_gain_hr"]),
    part.activities["finish"].max(),  # of the tasks shown: finish_date stays the project's under a task code
    since_baseline,
)
show_earned_schedule_min_max(part, part_baseline, cache_key + ("es_min_max", *update_key))
changes = memo(
    ("baseline_changes", code_filter),
    baseline_changes,
    store,
    partial(baseline_for, link=False),
    st.session_state.get("guid_link", False),
    code_filter,
)
show_charts(series, curve, part, part_baseline, costs, code_filter, changes)
show_activity_detail(snapshot, baseline, point, earned_values)
