"""Texts the pages show next to a figure, a chart or a table.

``KPI_FORMULAS``: how the figure of each card is computed, by the standard that words it. ``KPI_HELP``:
what a card says, by its label. ``SECTION_CAPTIONS``: the line under a section heading, by its title.
``READINGS``: the "How to read" text of each chart and table, by the key its builder or its page sets.
``schedule_reading`` and ``es_min_max_reading`` put the figures of a section of the Earned value page
into one paragraph. Nothing here computes: the texts name what the analysis modules compute.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

# Page figures (ui.kpis ``formulas``): label -> standard -> how it is computed. The page's own
# calculation (docs/formulas.md) first, under the name of the standard it follows; a second line
# where another standard words the same figure otherwise. Sources are in docs/formulas.md.
P6 = "P6 Professional"
EVMS = "DCMA EVMS (EIA-748)"
LPS = "Last Planner (PPC)"
LIPKE = "Earned Schedule (Lipke)"
XS = "xerscope"
AACE = "AACE RP 29R-03 MIP 3.4"
ES_MIN_MAX = "Ballesteros-Pérez et al. 2019"

# The Earned Schedule min-max of the Earned value page: the clock its figures are counted on, and the
# warning of a baseline exported under way (docs/formulas.md 3.1).
ES_MIN_MAX_CLOCK = (
    "Each task is placed on its own baseline calendar; the figures are counted in working days of the project "
    "calendar, so work done while that calendar is closed counts when it reopens."
)
ES_MIN_MAX_STARTED_BASELINE = (
    "{count} of the tasks measured had already started in the baseline's file: their baseline float is that of "
    "their remaining work, not the slack of a plan made before the start, which the method reads. ESmin can then "
    "pass ESmax."
)


# The help of the "SPI (4 weeks)" figure: what it says, how it is calculated, what it does not say.
SPI_WINDOW_READING = (
    "**What it says.** Hours earned / hours asked over the last four weeks: 0.80 means that 80 % of what each "
    "week's own schedule asked for was done.\n\n"
    "**How it is calculated.**\n"
    "1. The window runs from the last update dated at least 28 days before this one, to this one.\n"
    "2. Each week is read on the update that opens it, true until the next status date: the budgeted hours it had "
    "left (budgeted labor units x (1 - Performance %)), spread in working time from its remaining start to its "
    "finish, that fall before the next status date (ΔPV).\n"
    "3. The next update says what was done: the rise of Performance % x the budgeted hours (ΔEV).\n"
    "4. SPI = Σ ΔEV / Σ ΔPV over these weeks.\n\n"
    "**Only fields of P6, no baseline.** P6 has no such figure: it is xerscope's sum of P6's hours, dates and "
    "% complete. The baseline picked changes nothing in it.\n\n"
    "**What it does not say.** How late the project is on its contract plan. A delay put into each new schedule is "
    "not asked again: the figure can stay near 1.00 while the finish moves out. Read it with SPI (labor units), "
    "which is read on the baseline.\n\n"
    "**Why a ratio of sums, not the mean of the weekly SPI.** A week weighs what was asked of it. Weeks asked 500, "
    "500, 500 and 20 h and earned 400, 400, 400 and 60 h have SPI of 0.80, 0.80, 0.80 and 3.00, mean 1.35; yet "
    "1,260 h were earned for 1,520 planned: 0.83.\n\n"
    "**Why the last weeks do not weigh more.** Weighing the recent weeks more (weights 1-2-3-4, or an "
    "exponential smoothing) is a known way to make such a figure react faster. It is not done here, for "
    "three reasons. One week's figure follows the way progress was reported that week more than the pace "
    "of the work: a week at 0.30 and a week at 1.40 can follow each other, and one says little about the "
    "next. The last week is the least sure of the four: progress reported late lands in a later update. "
    "And over four weeks, a heavier last week comes close to reading that week alone. Weeks planned 400 h "
    "each and earned 120, 260, 228 and 560 h give 0.73 here and 0.89 with the weights 1-2-3-4; one more "
    "week, at 168 h, gives 0.76 here and 0.77 with the weights: the figure moves by 0.03 here, by 0.12 "
    "with the weights, for the same work.\n\n"
    "**To know.** Work late at the end of a week is asked again by the next schedule. A task added or deleted "
    "during a week is left out of that week. A missing update makes a week longer.\n\n"
    "**Empty.** No update dated at least 28 days before this one, or no hours asked over the window."
)


KPI_FORMULAS: dict[str, dict[str, str]] = {
    "Finish before replanning": {
        AACE: "Finish of the half-step schedule: the previous update with this update's progress data "
        "(actual start, actual finish, percent complete, decreased remaining duration), recalculated at this "
        "update's status date (3.4.K.4.b, c); its shift is the slip due to progress (3.4.K.4.d)"
    },
    "Finish shown": {
        AACE: "Recalculated finish of this update; its shift from the half-step schedule is the slip or gain due "
        "to the non-progress revisions (3.4.K.4.e)"
    },
    "Slip due to progress": {
        AACE: "Shift of the finish from the earlier update to the half-step schedule (3.4.K.4.d); working days of "
        "the project calendar, days lost negative"
    },
    "Overlap between values": {
        XS: "Shift with every own delay together - sum of the shifts of each value alone. Positive: parallel "
        "delays, each counted alone; negative: delays that move the finish only once added up"
    },
    "Not attributed": {XS: "Slip due to progress - shift with every own delay together; 0 when all is explained"},
    "Longest path float": {
        XS: "Lowest total float on the recalculated longest path / hours per day of the project calendar"
    },
    "Tasks matched": {XS: "Tasks of both updates, by Task ID; added and deleted ones enter at the scope step"},
    "Forecast finish": {P6: "Latest Finish of the project's activities (actual, else remaining, else early finish)"},
    "Shift since first update": {
        XS: "working_days(forecast finish in the first update, forecast finish now), project calendar"
    },
    "Tasks complete": {P6: "Activities with status Complete / activities (WBS summaries left out)"},
    "Critical tasks": {
        P6: "Open activities critical as the project's critical path type says (float ≤ threshold, or driving path)"
    },
    "% complete": {
        XS: "Σ (% complete × weight) / Σ weight over the node's activities; weight = budgeted hours, else duration"
    },
    "Labor hours": {P6: "Actual Labor Units / Budgeted Labor Units of the node's activities"},
    "Open critical": {P6: "Open critical activities under the node"},
    "Negative float": {P6: "Open activities under the node with Total Float < 0"},
    "BEI": {"DCMA 14-Point": "Tasks completed / tasks with BL finish ≤ status date or none (DCMA-14); flagged < 0.95"},
    "CPLI": {"DCMA 14-Point": "(critical path length + total float of the finish) / critical path length (DCMA-13)"},
    "Percent complete": {P6: "Earned Value Labor Units / Budget At Completion", EVMS: "BCWP / BAC"},
    "Percent scheduled": {P6: "Planned Value Labor Units / Budget At Completion", EVMS: "BCWS / BAC"},
    "SPI (labor units)": {P6: "Earned Value Labor Units / Planned Value Labor Units", EVMS: "SPI = BCWP / BCWS"},
    "SPI": {P6: "Earned Value Cost / Planned Value Cost", EVMS: "SPI = BCWP / BCWS (cost)"},
    "SV": {P6: "Earned Value − Planned Value (labor units)", EVMS: "SV = BCWP − BCWS"},
    "BEI (P6 / DCMA)": {
        P6: "Complete activities / activities with a baseline, milestones and LOE out (P6-13)",
        "DCMA 14-Point": "Complete activities / activities with BL finish ≤ status date, no BL finish = due (DCMA-14)",
    },
    "EAC": {P6: "Actual Labor Units + Remaining Labor Units", EVMS: "EAC = ACWP + ETC; VAC = BAC − EAC"},
    "Plan reached": {
        LIPKE: "ES: the date t of the baseline at which PV(t) = EV (Schedule is Different, 2003)",
        XS: "the status date while the plan asks for no hours",
    },
    "Time gap": {LIPKE: "SV(t) = ES − AT, shown in calendar days: plan reached − status date"},
    "SPI(t)": {LIPKE: "SPI(t) = ES / AT, both from the plan's start, in the tasks' working time"},
    "SPI (4 weeks)": {
        XS: "Σ ΔEV / Σ ΔPV over the weeks since the last update dated 28 days before or more, each week read "
        "on the update that opens it: its remaining work due by the next status date, and what the next one reports"
    },
    "Planned finish": {LIPKE: "Plan start + PD: the last planned finish of the baseline tasks measured"},
    "Forecast finish (4 weeks)": {
        LIPKE: "IEAC(t) long form, AT + (PD − ES) / PF(t), from the plan's start",
        XS: "PF(t) = Σ ΔES / Σ ΔAT over the weeks of the same window",
    },
    "Forecast finish (all updates)": {
        LIPKE: "IEAC(t) long form, AT + (PD − ES) / PF(t), from the plan's start",
        XS: "PF(t) = Σ ΔES / Σ ΔAT over every week read since the first update loaded",
    },
    "Forecast finish (plan's pace)": {LIPKE: "IEAC(t) long form with PF(t) = 1: AT + (PD − ES), from the plan's start"},
    "Forecast finish (P6)": {P6: "Latest Finish of the project's activities, as P6 last scheduled them"},
    "Forecast finish (pace so far)": {
        LIPKE: "IEAC(t) long form, AT + (PD − ES) / PF(t), PF(t) = SPI(t)",
        XS: "PF(t) = SPI(t) since the baseline when it was made with work under way",
    },
    "SPI since the baseline": {
        "DCMA 14-Point": "(BCWPcum − BCWPcum at the baseline) / (BCWScum − BCWScum at the baseline), written for an "
        "over target baseline (PAM 200.1, 3.1.2.1)",
        XS: "read at the baseline's own status date, on the tasks the update holds",
    },
    "SPI(t) since the baseline": {
        XS: "(ES − ES at the baseline) / (AT − AT at the baseline): the same differences read in plan time"
    },
    "Pace (4 weeks)": {XS: "PF(t) = Σ ΔES / Σ ΔAT over the weeks since the last update dated 28 days before or more"},
    "Pace (all updates)": {XS: "PF(t) = Σ ΔES / Σ ΔAT over every week read since the first update loaded"},
    "TSPI (planned finish)": {LIPKE: "TSPI = (PD − ES) / (TD − AT), the total duration wanted TD = PD"},
    "ESmin": {
        ES_MIN_MAX: "MIN(ES_i + s_i) over the activities with PC_i in [0, 1), ES_i = SD_i + PC_i × d_i (3, 4): "
        "planned start, percentage of completion, planned duration and baseline slack of each activity",
        XS: "SD_i and d_i = P6's BL start and baseline duration, PC_i = Activity % Complete, s_i = the Total "
        "Float the baseline's file stores; each activity on its own baseline calendar, the result in "
        "working days of the project calendar from the plan start (ADR-0041)",
    },
    "ESmax": {
        ES_MIN_MAX: "MAX(ES_i) over the activities with PC_i in (0, 1] (5)",
        XS: "as ESmin, without the float (ADR-0041)",
    },
    "Forecast finish (ESmin)": {
        ES_MIN_MAX: "EAC(t) = AT + PD − ESmin (1), from the plan's start",
        XS: "counted on the project calendar",
    },
    "Forecast finish (ESmax)": {
        ES_MIN_MAX: "EAC(t) = AT + PD − ESmax (2), from the plan's start",
        XS: "counted on the project calendar",
    },
    "PPC Start": {
        XS: "Starts kept / starts committed: not started at W−1 with a W−1 start before W's status date; "
        "kept = actual start in W on or before that date (milestones and LOE left out)"
    },
    "PPC Finish": {
        LPS: "Finishes kept / finishes committed: not complete at W−1 with a W−1 finish on or before W's status "
        "date; kept = actual finish in W on or before that date (milestones and LOE left out)"
    },
    "PPC W/W−1": {XS: "(starts + finishes kept) / (starts + finishes committed)"},
}
for _ahead in (1, 2, 4, 8):  # the lookahead horizons of the PPC page, one KPI label each
    KPI_FORMULAS[f"TA ({_ahead} ahead)"] = {
        LPS: f"Tasks Anticipated = commitments of the weekly work plan that the plan {_ahead} update(s) before "
        "held for the same week / commitments of the weekly work plan (Hamzeh, Ballard & Tommelein 2012, fig. 5)"
    }
    KPI_FORMULAS[f"TMR ({_ahead} ahead)"] = {
        LPS: f"Tasks Made Ready = commitments the plan {_ahead} update(s) before held for the week that were kept "
        f"in W / commitments that plan held for the week (TMR({_ahead}, 0), Hamzeh, Ballard & Tommelein 2012)"
    }


# What a card says, by its label: ``ui.kpis`` reads it for a card that gives no help of its own. By page;
# a label two pages share is under the first.
KPI_HELP: dict[str, str] = {
    # changelog
    "Added / deleted": "Tasks",
    "Retroactive actuals": "Actual dates edited or removed after being reported: should not happen",
    # earned_value
    "Asked in 4 weeks": "Work left in each week's opening update, due that week.",
    "Earned in 4 weeks": "Rise of the % complete x the budgeted hours.",
    "SPI": "EV cost / PV cost; P6 column: Schedule Performance Index",
    "Percent complete": "EV / BAC (BCWP / BAC)",
    "Percent scheduled": "PV / BAC (BCWS / BAC)",
    "SPI (labor units)": "EV / PV in labor hours; P6 column: Schedule Performance Index - Labor Units",
    "SV": "EV − PV",
    "BEI (P6 / DCMA)": (
        "P6 (P6-13): completed / every baseline task, milestones and LOE out; DCMA (DCMA-14): completed "
        "/ due by the status date, no baseline finish = due"
    ),
    "EAC": "AC + remaining hours. The delta is the VAC = BAC − EAC: negative = overrun",
    "Plan reached": (
        "The date at which the baseline held the hours earned now. Before the status date: behind the "
        "plan; after it: ahead."
    ),
    "Time gap": (
        "Plan reached − status date, in calendar days, weekends included; negative = behind. Compare "
        "updates measured against the same baseline: a baseline made again starts near zero. SV is the "
        "same gap in hours."
    ),
    "SPI(t)": (
        "Earned schedule / actual time; 1.00 = on plan. Unlike SPI it does not come back to 1 at the end "
        "of a late project. Once every planned hour is earned, it stays at its value on the last actual finish."
    ),
    "Pace (4 weeks)": "Plan time gained / time elapsed over the same weeks: 1.00 = the plan's pace.",
    "Pace (all updates)": (
        "The same over every week read since the first update loaded: steadier, slower to show a change."
    ),
    "Planned finish": "The last planned finish of the baseline.",
    "Forecast finish (P6)": (
        "The latest finish of the update, as P6 scheduled what is left: the durations entered, not the "
        "pace held. Compare it with the next one."
    ),
    "Forecast finish (pace so far)": (
        "When the plan ends if what is left of it is done at the SPI(t) of this update; since the "
        "baseline was made when work was under way then: the text below says how many days that covers."
    ),
    "Forecast finish (4 weeks)": (
        "When the plan ends if what is left of it is done at the pace of the last four weeks. It moves a "
        "lot from week to week: read it with the one below."
    ),
    "Forecast finish (all updates)": (
        "The same at the pace of every week read since the first update loaded: steadier, slower to show a change."
    ),
    "Forecast finish (plan's pace)": (
        "The same if what is left goes exactly as planned: the time gap of today is kept, neither caught "
        "up nor made worse. An earlier finish needs a pace above 1.00."
    ),
    "TSPI (planned finish)": (
        "The pace needed from now on to end on the planned finish, to set against the paces above. Up to "
        "1.00 the date holds; from 1.00 to 1.10 it can be caught up; above 1.10 it rarely is (Lipke). "
        "Empty once the planned finish is passed."
    ),
    "ESmin": "The most delayed path: the lowest baseline position, float added, of the tasks below 100 %.",
    "ESmax": "The most advanced path: the highest baseline position of the tasks above 0 %.",
    "Forecast finish (ESmin)": (
        "When the plan ends if the most delayed path sets the finish and what is left goes as planned."
    ),
    "Forecast finish (ESmax)": "The same for the most advanced path.",
    # gantt
    "Labor hours": "Actual / budgeted",
    "Negative float": (
        "Open tasks of the focus with a total float below 0: they finish later than a constraint or the "
        "project's Must Finish By allows."
    ),
    # health
    "Errors": "Checks that could not be computed: see their note",
    "Checks passed": "Checks with a target that meet it",
    "Checks failed": "Checks with a target that miss it",
    "For review": "Reported without a pass/fail target",
    "Not applicable": "No population, or no baseline",
    # ppc
    "PPC Start": "Starts kept / starts committed; n/a when nothing was due to start",
    "PPC Finish": (
        "Finishes kept / finishes committed (Last Planner: complete / planned); n/a when nothing was due to finish"
    ),
    "PPC W/W−1": "(Starts + finishes kept) / (starts + finishes committed); n/a when nothing was due",
    "Starts kept": "Not started at W−1, start at W−1 before this status date; actual start on or before it now",
    "Finishes kept": (
        "Not complete at W−1, finish at W−1 on or before this status date; actual finish on or before it now"
    ),
    "Project progress": (
        "Earned labor hours this week / budget hours (baseline hours and EV technique when a baseline is set)"
    ),
    "Progress of the tasks picked": (
        "Earned labor hours this week / budget hours, both of the tasks the filters keep alone (baseline hours and EV "
        "technique when a baseline is set)"
    ),
    # site_items
    "Not judged": (
        "Items without alert because something is missing: status not in the column file, no task found, "
        "no creation date, or several tasks of which only some would raise the alert"
    ),
    "Linked to one task": "One task has the item's room and lot",
    "To confirm": "Several tasks have the item's room and lot",
    "Not linked": "No task has the item's room and lot",
    # audit
    "Standard": "As the loaded standard sets it",
    "Audit": "With the settings of this page",
}

# The Overview shows two figures of the Earned value page under words of its own.
OVERVIEW_KPI_HELP: dict[str, str] = {
    "Percent complete": "Whole project, in labor units. The figure of the Earned value page.",
    "SPI (labor units)": "Whole project; below 1, less work earned than planned. The figure of the Earned value page.",
}

# The line under a section heading, by its title: ``ui.section`` reads it for a heading given no caption.
SECTION_CAPTIONS: dict[str, str] = {
    # audit
    "Calculation": "With the settings of this page.",
    "Sets": "Every item the check looked at, so the count can be redone by hand.",
    "Settings for this audit": "Start from the standard's values; the check reruns on every change.",
    # debug
    "Diagnostic": (
        "Blocks 1 to 9, 11 and 13 as CSV, and block 10 without its activity list when an export is "
        "loaded. With anonymous exports on, Task IDs, resource codes, WBS codes and project ids are "
        "renamed as in the anonymized XER extract; the tables hold no name or project name. Dates are "
        "left as they are."
    ),
    # earned_value
    "The last 4 weeks": (
        "Each week read on the update that opens it: what it had left to do by the next status date, and what the "
        "next update reports done. No baseline is read."
    ),
    "Earned Schedule": (
        "The schedule read in time: where the project stands on its plan, at what pace it moves, and "
        "whether it ends on the planned finish."
    ),
    "Who carries the variance": (
        "The SV above, shared out: which part of the WBS, discipline or contractor is behind plan, and by how much."
    ),
    "S-curve": (
        "Planned value from the baseline, earned value and actual hours per update, then the forecast of "
        "remaining hours."
    ),
    "Earned Schedule min-max": (
        "The Earned Schedule read task by task: where the most delayed and the most advanced paths stand "
        "on the baseline, and the finish each gives if what is left goes as planned."
    ),
    # export
    "Anonymized XER extract": (
        "Every loaded file, and the separate baseline file (each baseline of a P6 XML export, as an "
        "XER), with new Task IDs, WBS, project, resource and calendar names; no user, free text or cost. "
        "Dates, durations, units and logic are unchanged, so P6 and xerscope compute the same results on "
        "it. The new IDs match the anonymized lists of Schedule health."
    ),
    # forensics
    "Step by step": (
        "The earlier update rescheduled with this update's changes applied one kind at a time, in this "
        "order; each bar is what that kind did to the finish."
    ),
    "Slip by task code": (
        "Which discipline, contractor or area left the plan, and what each did to the finish on its own: "
        "the slip due to progress, read by value of a task code of the previous update."
    ),
    "Every update": (
        "Each update read against the one before it. A finish shown that holds still while the finish "
        "before replanning keeps slipping is a delay absorbed by replanning."
    ),
    # health
    "Results": (
        "One row per check, in the standard's order. Open a check below for its calculation and the tasks behind it."
    ),
    "Trend across updates": "The same check on every loaded update, against its target.",
    # messages
    "By message": "The same words from several files are one row; Rows sums what each file counts.",
    # milestones
    "Slippage": "Working days on each milestone's own calendar.",
    # overview
    "Forecast finish by update": (
        "Each point is one weekly XER: where its schedule puts the project finish. A rising line means "
        "the end date is slipping."
    ),
    # ppc
    "Not completed this week": (
        "What W−1 planned for the week and did not take place by this status date: finishes not completed, starts "
        "not started. A negative slip is a later date. Milestones are in their own section."
    ),
    "Lookahead reliability": (
        "How well the plans of the earlier updates saw this week coming (Hamzeh, Ballard & Tommelein "
        "2012). TA: share of this week's commitments the plan of n updates before already held for it. "
        "TMR: share of what that earlier plan held for this week that was done. The sources measure one "
        "and two weeks ahead; four and eight are this project's reading."
    ),
    "What the baseline asks for in the next four weeks": (
        "The starts and finishes the baseline dates in the 28 days after this status date, and those it dates "
        "before that are still open, beside P6's dates in this update. Milestones and LOE left out."
    ),
    "Progress by task": "Tasks whose % complete, earned or actual hours moved this week.",
    "Start and finish variance": (
        "Per task, working days of its calendar between its date in an earlier update and now (reference "
        "− current): negative = later than W−1 / W−2. Blank when either date is missing; milestones have "
        "only their own end. Tasks that moved shown; the CSV has every task."
    ),
    "Progress by WBS": "Points of % complete gained this week, weighted by labor hours.",
    "Unplanned work": (
        "Tasks absent from W−1 with an actual start on or before this status date: done outside W−1's "
        "plan, out of the PPC counts."
    ),
    # progress/pace
    "The whole project": (
        "The finishes this update forecasts in the next 4, 8 and 13 weeks, beside the actual and the baseline rates "
        "over as much working time. Milestones and level of effort left out."
    ),
    "By part of the work": (
        "The same comparison for each WBS level 1, or each value of the task code picked in Group by, over the weeks "
        "picked. The parts with the most tasks without float come first, then those with the lowest float."
    ),
    "Forecast against actual finishes": (
        "What each earlier update forecast for its next weeks, beside what the site then finished, for the weeks and "
        "the part picked. A finish reported late was forecast and is not counted as made since: it lowers the share."
    ),
    "How late past forecast finishes were": (
        "The time to keep after a date, as the earlier updates show it, by how far ahead they gave the date. Past "
        "updates only: no guarantee for the dates ahead."
    ),
    "Tasks forecast to finish": (
        "The tasks behind the number of forecast finishes, for the weeks picked and the whole project or one part of "
        "the table above, by finish: those already due come first."
    ),
    # report
    "1. Start from a layout": "Your comments are kept when you change layout.",
    "2. Choose the sections": "Tick what the report prints. Up and Down change the order.",
    "3. Read and comment": "Titles and comments are yours. The figures are calculated: they cannot be typed over.",
    "4. Download": "To get a PDF: open the report in your browser, then Print, then Save as PDF.",
    # site_items
    "Alerts": (
        "One line per item and task. An open item does not prove the task unfinished: each line asks for a check."
    ),
}


@dataclass(frozen=True)
class Reading:
    """Hold the text of a "How to read" popover: how a chart or table is drawn, what it means, what to conclude.

    ``source`` names a standard or a document, never a web address (docs/standards.md, Sources, holds them).
    A table's text is one paragraph, kept in ``how``.
    """

    how: str
    meaning: str = ""
    conclude: str = ""
    source: str = ""


# Figures by the key their builder sets (viz/charts.py ``reading``), tables by the key a page passes
# to ``ui.table``.

# Which baseline a page's figures are computed against, and why (the baseline each page reads).
CHECKS_BASELINE = (
    "Against the baseline assigned in this update, as P6 Check Schedule and the DCMA 14-Point Assessment define "
    "their items; the window's choice when the file holds none."
)
OWN_BASELINE = (
    "PV, EV, SPI and the Earned Schedule of an update are computed against its own baseline, the one in force at "
    "its status date, as P6 computes its Planned Value. A baseline is made again in the life of a project: two "
    "updates on two baselines are not one trend, and an update without a baseline at hand is left blank."
)

# What the page Completion rate does not say, one limit per line: the three to know first, then the others, folded.
PACE_LIMITS_IN_VIEW = (
    "A short task counts as much as a long one.",
    "Above the highest actual rate is often a normal ramp-up.",
    "The page does not know crews, materials or access.",
)
PACE_LIMITS = (
    '"Within the highest actual rate" is not "feasible": the busiest past weeks may be other work (design, '
    "procurement), a crew that has left, or many old finishes typed on one date.",
    '"Above the highest actual rate" is not "impossible": a second crew can finish what one crew could not. The page '
    "says what to prove, not what will happen.",
    '"Above the highest actual and baseline rates" by one finish is one finish: the two numbers stand side by side, no '
    "margin is applied.",
    "Work added, split finer or renumbered since the baseline adds finishes the baseline does not hold: the column Not "
    "in the baseline counts them.",
    "A baseline made again recently already plans the late work in the weeks to come: they then read as a planned "
    'ramp, "Above the highest actual rate".',
    "A WBS or a code value renamed since the baseline is another part: the baseline's tasks deleted since stay under "
    'the old name and count in no part shown. The part can then read "Above the highest actual and baseline rates" '
    "though the baseline had planned it: read the whole project too.",
    "The average runs from the first actual start: one task started long before the others lowers it.",
    "The past is read from the actual dates of the update shown: a date rewritten or a task deleted changes it.",
    "The weeks are measured on the project calendar; the dates are P6's, each on its task's own calendar. A finish "
    "dated in the time off right after the status date (a Saturday, after a Friday evening) is a forecast finish, but "
    "no period of equal working time that starts there includes it: with such finishes, even a plan kept to the day "
    'can read "Above the highest actual and baseline rates".',
    "The limits of ten finishes and of a history twice the weeks to come, and the words, are xerscope's: no source "
    "gives them.",
    "Nothing published shows that using this reading shortens a project.",
)

FUNNEL_READING = Reading(
    how=(
        "start, then one row per population step: its label, the text it follows, rows removed, rows left; last row "
        "= counted. The denominator is the last step's left."
    ),
    source=(
        "`populations.STEP_SOURCES` (docs/formulas.md §1.5: Oracle P6 help 101248 and 46282, R1, Ten Six, PAM "
        "200.1, DECM 8.0, xerscope)"
    ),
)

PPC_COMMITMENTS_READING = Reading(
    how=(
        "Per commitment: kind, kept, forecast at W−1, actual, forecast now, status now, in update. Milestones are "
        "shown but out of the PPC counts."
    ),
    source="Last Planner System (PPC); docs/formulas.md §4",
)

TASK_TABLES_READING = Reading(
    how=(
        "TASKRSRC rows (units budgeted / actual / remaining); predecessors then successors with type and lag; one "
        "row per update with status, dates, float, durations, % complete, critical."
    ),
    source="P6 Activity Details (Resources, Relationships)",
)

EXPORT_TABLES_READING = Reading(
    how="table, rows, columns of the star schema; the first 200 rows of fact_activity.",
    source="`export.export_tables`",
)

READINGS: dict[str, Reading] = {
    "scurve": Reading(
        how=(
            "x = calendar dates, y = labour hours or % of BAC (toggle). PV (baseline) is a line through every day "
            "of the plan; EV and AC are one point per update (circles, squares); the dashed line continues AC with "
            "the remaining hours to the EAC label; the BAC label ends the PV curve. A dashed vertical line marks "
            "the status date (`charts._mark_data_date`); at it a vertical mark joins PV and EV, "
            "labelled SV, green when EV ≥ PV, red when behind (`charts._add_schedule_variance`)."
        ),
        meaning=(
            "EV under PV at the status date is work planned and not earned; AC above EV is hours spent for less "
            "work; the forecast end above BAC is an overrun in hours."
        ),
        conclude=f"SV < 0 is behind plan in hours; the gap EV–PV read along x is the time behind. {OWN_BASELINE}",
        source=(
            "Oracle P6 glossary definitions quoted in docs/formulas.md §3 (PV, EV, BAC, SPI); EVMS EIA-748 / PMI "
            "Practice Standard for EVM for the names (explain.py `EVMS`)."
        ),
    ),
    "index_trend": Reading(
        how=(
            "x = status dates, y = a ratio; one line per index (SPI labour units, SPI 4 weeks, BEI DCMA, EV / AC, "
            "and SPI cost when costs are on); a grey line at 1.0, a red dotted line at 0.95; end labels "
            "give the last value (three decimals for SPI, `charts.build_index_trend`)."
        ),
        meaning=(
            "1.0 = on plan; SPI < 1 = less earned than planned to date; SPI (4 weeks) = the last month alone "
            f"(`SPI_WINDOW_READING`); BEI = tasks completed / tasks due. {OWN_BASELINE} "
            "The BEI, a check, is computed against the baseline assigned in each update."
        ),
        conclude=(
            "BEI < 0.95 is flagged by DCMA 14-Point (PAM 200.1 §3.1.2.4, DCMA-14 in `dcma.toml`) and by P6 Check "
            "Schedule (> 0.95, P6-13 in `p6.toml`); for SPI and EV / AC the 0.95 line is xerscope's alert "
            "(`charts.INDEX_ALERT`), no standard in the repository fixes it."
        ),
        source=(
            "DCMA 14-Point Assessment, item 14 (BEI); P6 Professional Check Schedule report (BEI); EVMS EIA-748 for "
            "SPI; docs/formulas.md §3."
        ),
    ),
    "mta": Reading(
        how=(
            "x = reporting (status) date, y = forecast date of the milestone, both axes over the same dates so the "
            "line forecast = status date is the diagonal; below it is the past (shaded). One line per milestone "
            "in its tag colour; a diamond where the update reports it complete, where the line meets the diagonal. "
            "The last point is bigger and red when the date is later than at the first update, green when earlier, "
            "grey when it did not move in the last update; "
            "the end label gives the code, that drift and the move in the last update, in wd."
        ),
        meaning=(
            "a horizontal line is a stable forecast; a rising line is a milestone slipping week after week; a line "
            "climbing parallel to the diagonal is a milestone that moves as fast as time passes."
        ),
        conclude=(
            "red up-arrows on several milestones in the same update mean the week's replanning moved the end dates; "
            "read the Slippage table for the wd on each milestone's calendar."
        ),
        source=(
            "docs/formulas.md §4 (MTA: `milestone_trend`, `milestone_slips`, `plotted_trend`); no external standard "
            "is named in the repository for the MTA."
        ),
    ),
    "activity_history": Reading(
        how=(
            "two plots on one status date axis. Above: the task's forecast start and finish, one line each. "
            'Below: its total float in working days, a red dotted line at 0 labelled "critical"; a neighbour '
            "picked in Show on the chart is drawn there too, dotted (predecessor) or dashed (successor), in the "
            "updates whose relationships link it, faded where its link does not drive, a diamond where it carries "
            "a constraint. Hovering a status date on either plot opens one box with both plots' values at that "
            "date, and that update's predecessors and successors: link type, driving (recalculated by the CPM: "
            "the XER does not export P6's Driving flag), total float and constraints."
        ),
        meaning=(
            "a finish rising from update to update is the task slipping; float is the delay the task can take "
            "without moving the project finish (or its Must Finish By), negative float = already late against "
            "it. A predecessor whose float falls with the task's is likely what pushes it."
        ),
        conclude=(
            "a slip with float falling to 0 puts the task on the critical path; ≤ 0 d is critical "
            "(`Settings.critical_float_days`; P6 Define critical activities, read by `explain.critical_definition`)."
        ),
        source="xerscope (`store.history`, `activity_trail.logic_by_update`); P6 TASK and TASKPRED of each update.",
    ),
    "activity_dates": Reading(
        how="x = status date, y = the task's forecast start and finish, one line each.",
        meaning=(
            "a finish rising from update to update is the task slipping; a flat start with a rising finish is a "
            "duration growing."
        ),
        conclude=(
            "compare with the Total float chart beside it: a slip with float falling to 0 puts the task on the "
            "critical path."
        ),
        source="xerscope (`store.history`); P6 fields Start / Finish as docs/architecture.md defines them.",
    ),
    "activity_float": Reading(
        how=(
            "x = status date, y = total float in working days of the task's calendar; a red dotted line at 0 "
            'labelled "critical". The hover of each point lists that update\'s predecessors and successors: link '
            "type, driving (recalculated by the CPM: the XER does not export P6's Driving flag), total float and "
            "constraints. A neighbour picked in Show on the chart is drawn too, dotted (predecessor) or dashed "
            "(successor), in the updates whose relationships link it; a faded point: its link does not drive "
            "there; a diamond: the activity carries a constraint."
        ),
        meaning=(
            "float is the delay the task can take without moving the project finish (or its Must Finish By); "
            "negative float = the project is already late against that date. A predecessor whose float falls "
            "with the task's is likely what pushes it."
        ),
        conclude=(
            "≤ 0 d is critical (`Settings.critical_float_days`; P6 Define critical activities, read by "
            "`explain.critical_definition`); > 44 wd is high float for DCMA 14-Point, item 6 (DCMA-06 in "
            "`dcma.toml`), and P6 Check Schedule Large Float (P6-06 in `p6.toml`)."
        ),
        source=(
            "DCMA 14-Point Assessment, items 6 and 7; P6 Professional Check Schedule report (Large Float, Negative "
            "Float); P6 TASKPRED of each update."
        ),
    ),
    "finish_trend": Reading(
        how=(
            "x = status date, y = the project's forecast finish, one point per weekly XER; the hover gives the file "
            "and the shift in wd against the previous update."
        ),
        meaning=(
            "a rising line is the end date slipping; the shift is working days on the newer update's project "
            "calendar, later = negative (`SnapshotStore.summary`, `finish_shift_wd`)."
        ),
        conclude=(
            'a finish that holds while the half-step "finish before replanning" slips (Delay analysis) is a delay '
            "absorbed by replanning."
        ),
        source="xerscope (`SnapshotStore.summary`, docs/formulas.md §4 Finish shift); P6 Latest Early Finish.",
    ),
    "ppc": Reading(
        how=(
            "x = week ending (status date, categorical), y = % 0–105; three lines: PPC Finish (Last Planner's PPC), "
            "PPC Start, PPC W/W−1 (both kinds together); a red dotted line at the target with its label in the "
            "right margin; an open marker = a week with a note (more than a week since the previous update, or Task "
            "IDs changed); a gap = a week with nothing committed."
        ),
        meaning=(
            "the share of what W−1 promised to start before W's status date, or finish by it, that W reports done "
            "(docs/formulas.md §4, PPC); milestones and LOE are left out."
        ),
        conclude=(
            "under the target line, commitments are not kept; the section Not completed this week names which. 80 % is "
            "xerscope's default target (`charts.PPC_TARGET`); the repository names no PPC threshold "
            "from the Last Planner System."
        ),
        source="Last Planner System (PPC); docs/formulas.md §4.",
    ),
    "metric_trend": Reading(
        how=(
            "x = status date, y = the check's value in its unit (%, count, ratio); the hover gives found / checked; "
            "a red dotted line at the target when the check has one (none for pass/fail)."
        ),
        meaning=f"the same check, same standard, on every loaded update. {CHECKS_BASELINE}",
        conclude=(
            "on the wrong side of the target line the check fails that week; the target and its direction are the "
            "TOML's (`standards/*.toml` `target`)."
        ),
        source=(
            "the check's own `source` field (P6 Professional Check Schedule help page ids; DCMA-EA PAM 200.1 §; "
            "DECM v8.0 metric ID; Oracle P6 EPPM 26 help, Schedule Project Log), shown by `show_method`."
        ),
    ),
    "half_step": Reading(
        how=(
            "x = the steps of the half-step reading in order (progress, scope, durations, logic, constraints, "
            "calendars and options), y = working days the project finish moved when that kind of change was applied "
            "to the earlier update; red bars = lost, green = gained; the hover gives the finish once applied and "
            "the number of changes."
        ),
        meaning=(
            "the earlier update is rescheduled with this update's changes one kind at a time "
            "(analysis/updates/forensics.py); each bar is what that kind did to the finish."
        ),
        conclude=(
            "a progress bar deeper than the period (warning `HalfStep.is_slip_beyond_period`) points to a revision "
            "hidden in the half-step or to a non-working stretch; a residual (`HalfStep.residual_wd`) means a change "
            "the changelog does not list moved the finish."
        ),
        source="AACE RP 29R-03 MIP 3.4 (observational, dynamic, contemporaneous, half-step; docs/formulas.md §5.1).",
    ),
    "slip_trend": Reading(
        how=(
            'x = status date, y = date; two lines: "Finish shown" (the recalculated finish of each update) and '
            "\"Finish before replanning\" (where the previous update's plan lands with this update's progress alone)."
        ),
        meaning="the gap between them, week after week, is the delay the replanning absorbs.",
        conclude=(
            'a flat "Finish shown" over a rising "Finish before replanning" is a schedule being re-planned to hold '
            "its date; read the series table for the wd of slip and replanning."
        ),
        source="AACE RP 29R-03 MIP 3.4; docs/formulas.md §5.1.",
    ),
    "gantt": Reading(
        how=(
            "a tree grid on the left (Task / WBS, total float, start, finish, % complete) and the timeline on the "
            "right, one row each, in P6 Activities-view order (WBS node, its tasks, its child nodes). Each fact has "
            "its own sign, so a bar reads without its colour: the full part of a bar = the % complete, the lighter "
            "part = what is left; an amber line under a bar, on a faint amber ground = the task is on the longest "
            "path; a hatched bar = complete; a red frame = negative total float; blue = the task picked with the "
            "chain that drives it and the chain it drives. Diamonds = milestones; a thin bar = WBS summary, the "
            "amber line under it where the longest path runs; a thin grey line under a bar = the same task in the "
            "comparison update or baseline; the figure after a bar = its finish variance against that update, in "
            "wd, negative when later; a dashed vertical line = status date. Relationships: the selector draws none, "
            "the longest path, the driving ones or the changed ones (those of the task picked are always drawn); "
            "solid = driving, dashed grey = not driving (recalculated by the CPM, the XER does not export it), amber "
            "= longest path; green = added, violet = type or lag changed, pink dashed with a cross = deleted, since "
            "the update compared with (the previous one when the baseline is). Δ after a name counts the "
            'relationships changed under the row; "entered LP" and "left LP" say the task came on or off the '
            "longest path. Full screen is a state of the page: the same button, or Esc, leaves it."
        ),
        meaning=(
            "slippage reads as the bar leaving the line of the update before; the amber line is the path that sets "
            "the finish; a red frame is a task that cannot meet a constraint or the finish date as scheduled. "
            f"The baseline line and the variance to BL: {CHECKS_BASELINE}"
        ),
        conclude=(
            "tasks on the amber line not started before the status date are the week's risk; the Float filter and "
            "the Ask field "
            "isolate them. Thresholds: critical = total float ≤ 0 d or the project's critical path type (P6 Define "
            "critical activities); near critical = 10 wd (xerscope setting, no standard). A finish that moves in the "
            "week a relationship of the longest path changed is a change of logic to explain, not only a delay; the "
            "list of changes names the DCMA 14-Point checks that look at it (leads, lags, types other than FS)."
        ),
        source=(
            "Oracle P6 Professional Activities view and Define critical activities (via "
            "`explain.critical_definition`); Oracle P6 Trace Logic (lines of the relationships); xerscope "
            "`config.Settings`, `changelog.links_compared`, `cpm.Schedule.links`, `longest_path.longest_path`."
        ),
    ),
    "overview_updates": Reading(
        how=(
            "One row per weekly XER: status date, file, forecast finish, finish shift (wd, later = negative), "
            "counts of tasks by status, critical, relationships, % complete by count. A finish shift < 0 week after "
            "week is a slipping project."
        ),
        source="xerscope `SnapshotStore.summary`",
    ),
    "messages": Reading(
        how=(
            "One row per message: what reading the files said, in the same words for every file, with its "
            "category, how many files said it and which, and the rows it counts summed over them (blank when it "
            "counts none). Categories: calendars, codes, dates, values, structure (keys, tables, projects) and "
            "limits, what xerscope reads differently from P6. The By file table gives each file's own line."
        ),
        source="xerscope `SnapshotStore.messages`",
    ),
    "messages_by_file": Reading(
        how="One row per file and message, in the order of the series: the message as that file said it, "
        "with its own row count.",
        source="xerscope `SnapshotStore.load_warnings`",
    ),
    "health_results": Reading(
        how=(
            "One row per check in the standard's order: status (pass red/green labels), id, group, check, result in "
            "its unit, found / checked, target, items listed, and for a check that reads a baseline the one it was "
            "measured against: name (Project ID) · kind. Only kind exact or in file is the baseline P6 measured "
            "against; probable is a copy found by its content. Fail = result on the wrong side of the target; info "
            f"and n/a are not scored. {CHECKS_BASELINE}"
        ),
        source="The standard's TOML `source` per check; `ui.SCORE_HELP` for the score",
    ),
    "check_parameters": Reading(
        how="parameter, value, set by (standard or default): the effective settings of the check.",
        source="the TOML",
    ),
    "check_flagged": Reading(
        how="The tasks or links the check lists, culprits first; a selected row brings a button to the Gantt. "
        f"{CHECKS_BASELINE}",
        source="the check's `source`",
    ),
    "health_trend": Reading(
        how=(
            "One row per check, one column per update (value, `%.2f`). Read a row left to right as the check's "
            f"history. {CHECKS_BASELINE}"
        ),
        source="the check's `source`",
    ),
    "health_report": Reading(
        how=(
            "Found / total typed from the P6 report beside xerscope's, Match ticked when equal. A mismatch names "
            "the population to audit."
        ),
        source="P6 Professional Check Schedule report",
    ),
    "sheet_settings": Reading(
        how="setting, now, default, accepts: the `[[metric]]` values to paste into a standard file.",
        source="`analysis/quality/audit.settings_table`",
    ),
    "check_sets": Reading(
        how=f"The three sets behind a count; nothing is recomputed (`audit.split`). {CHECKS_BASELINE}",
        source="the check's `source`",
    ),
    "funnel": FUNNEL_READING,
    "ask_funnel": FUNNEL_READING,
    "changelog_categories": Reading(
        how="category, total changes, kinds seen.",
        source="docs/formulas.md §5",
    ),
    "changelog_all": Reading(
        how=(
            "One row per change: task, category, change, field, before, after, Δ (wd for dates, later = negative; "
            "after − before otherwise)."
        ),
        source="docs/formulas.md §5",
    ),
    "changelog_weekly": Reading(
        how=(
            "(category, change) rows, one column per week: counts. A kind that repeats every week is a habit of the "
            "updating, not an event."
        ),
        source="`changelog.weekly_change_matrix`",
    ),
    "report_attention": Reading(
        how=(
            "One row per figure that crossed a threshold: PPC under its target, SPI under 0.95, a check that begins to "
            "fail, negative float, actual dates rewritten. No row: nothing crossed one."
        ),
        source="xerscope thresholds",
    ),
    "report_steps": Reading(
        how=(
            "What each kind of change did to the finish, in working days, days lost negative. The kinds that changed "
            "nothing are left out."
        ),
        source="AACE RP 29R-03 MIP 3.4",
    ),
    "report_code_values": Reading(
        how=(
            "Per value of the task code: tasks off plan by themselves, and the shift of the finish had only they left "
            "the plan. A value says who carries the task, not who answers for the delay."
        ),
        source="xerscope's reading of the AACE RP 29R-03 MIP 3.4 half-step; docs/formulas.md §5.4",
    ),
    "report_code_tasks": Reading(
        how=(
            "The tasks that left the plan by themselves: how far their own start and duration moved, in working days, "
            "days lost negative. A task only pushed by another is not listed."
        ),
        source="docs/formulas.md §5.4",
    ),
    "report_path": Reading(
        how=("Tasks that entered or left the longest path, the chain that sets the finish, since the previous update."),
        source="AACE RP 29R-03 3.4.E.9",
    ),
    "report_missed": Reading(
        how=("Starts and finishes the previous update announced for this period that did not take place."),
        source="Last Planner System",
    ),
    "report_ahead": Reading(
        how=("Starts and finishes still open, due within 14 calendar days of the status date, overdue ones first."),
        source="xerscope, dates of the update",
    ),
    "report_milestones": Reading(
        how=(
            "Milestones still open, by date: where they stand, how far they moved in this period and since the first "
            "update, in working days, days lost negative."
        ),
        source="docs/formulas.md §5",
    ),
    "report_quality": Reading(
        how=("One row per standard: criteria passed out of those evaluated, now and before, and what changed between."),
        source="P6 Check Schedule, DCMA 14-Point, DECM; docs/formulas.md §1.6",
    ),
    "report_weeks": Reading(
        how=(
            "One row per week, then the month. Slip: the finish moved because the plan was followed late. Replanning: "
            "it moved because the plan was changed. Days lost are negative. The weeks add up to the "
            "month unless the project calendar changed: Needs attention then says so."
        ),
        source="AACE RP 29R-03 MIP 3.4",
    ),
    "report_code_weeks": Reading(
        how=(
            "One row per value of the task code, one column per week: the shift of the finish had only that value left "
            "the plan. Not to be added up. A value says who carries the task, not who answers for the delay."
        ),
        source="xerscope's reading of the AACE RP 29R-03 MIP 3.4 half-step; docs/formulas.md §5.4",
    ),
    "report_month_milestones": Reading(
        how=(
            "Milestones still open, by date: in the baseline, at the start of the month and now, with the days "
            "gained or lost in the month and against the baseline."
        ),
        source="docs/formulas.md §5",
    ),
    "report_progress": Reading(
        how=("Per update: hours planned to date (PV), hours earned (EV), and their ratio (SPI). Under 1: late."),
        source="EIA-748 terms; docs/formulas.md §2",
    ),
    "report_month_ppc": Reading(
        how=("Commitments kept out of those made, week by week; the month counts them all."),
        source="Last Planner System",
    ),
    "report_month_missed": Reading(
        how=("Starts and finishes announced for a week of the month that did not take place, the most repeated first."),
        source="Last Planner System",
    ),
    "report_late": Reading(
        how=(
            "Starts and finishes whose late date, in the update that opens the month, has passed while they are still "
            "open: they had no float left."
        ),
        source="late dates stored by P6",
    ),
    "report_path_open": Reading(
        how=("Tasks still open on the longest path, the chain that sets the finish, by start."),
        source="AACE RP 29R-03 3.4.E.9",
    ),
    "report_next_float": Reading(
        how=("The open tasks outside the longest path with the least total float: the next that could set the finish."),
        source="total float stored by P6",
    ),
    "report_reasons": Reading(
        how=(
            "Every change made to the plan in the month: tasks, durations, links, constraints, calendars, resources, "
            "and actual dates rewritten. Type the reason of each: the report prints it beside the change."
        ),
        source="docs/formulas.md §5",
    ),
    "report_month_ahead": Reading(
        how=("Starts and finishes still open, due within 31 calendar days of the status date, overdue ones first."),
        source="xerscope, dates of the update",
    ),
    "report_changes": Reading(
        how=("Number of changes between the two updates, by category, with the kinds seen."),
        source="docs/formulas.md §5",
    ),
    "forensics_steps": Reading(
        how="step, finish once applied, shift (wd), changes applied: the table of the half-step bars.",
        source="AACE RP 29R-03 MIP 3.4",
    ),
    "forensics_code_values": Reading(
        how=(
            "One row per value of the task code: tasks off plan by themselves, and the shift of the finish had only "
            "they left the plan. A task pushed by a late predecessor is not listed: the predecessor is. Two "
            "values in parallel each show their shift, so the rows can add up to more than the slip (see Overlap). A "
            "value says who carries the task, not who answers for the delay."
        ),
        source="xerscope's reading of the AACE RP 29R-03 MIP 3.4 half-step; docs/formulas.md §5.4",
    ),
    "forensics_code_tasks": Reading(
        how=(
            "One row per task off plan by itself: how late it started beyond what its predecessors allowed, and "
            "what it lost once started, in days of its calendar (negative = lost). A task within its float is listed "
            "too, whether or not it moved the finish."
        ),
        source="docs/formulas.md §5.4",
    ),
    "forensics_series": Reading(
        how=(
            "One row per update: finish held by (last activity, Must Finish By, Mandatory Finish), finish shown, "
            "finish before replanning, slip, replanning, residual, period (wd), recalculated vs file (wd), longest "
            "path float (d), matched / added / deleted, note."
        ),
        source="AACE RP 29R-03 MIP 3.4; `forensics.CASE_TEXT` text (app/views/forensics.py)",
    ),
    "forensics_horizon": Reading(
        how=(
            "Per step after progress, then for all of them: revisions on tasks starting within the lookahead "
            "(work under way included), revisions beyond it, and the share beyond (%). The lookahead runs from "
            "the status date, 6 weeks unless set otherwise."
        ),
        source=(
            "AACE RP 29R-03 3.4.K.4 (what counts as a revision); Last Planner (the lookahead); the split is "
            "xerscope's reading, docs/formulas.md §5.1"
        ),
    ),
    "forensics_shortened": Reading(
        how=(
            "One row per task not started whose remaining duration is shorter than in the first update loaded that "
            "shows it, largest difference first: both durations, their difference in days of the task's calendar, and "
            "whether it is on the longest path of this update. Milestones and level of effort left out."
        ),
        conclude="start with the tasks on the longest path: ask which crews make the shorter durations possible.",
        source=(
            "The durations are P6's; the list is an xerscope indicator, in none of P6, DCMA 14-Point and DECM "
            "(docs/formulas.md §5.11)."
        ),
    ),
    "forensics_path": Reading(
        how=(
            "One row per open task on the longest path of either update: its change (stayed, entered, left: "
            "finished, left: still open, left: deleted), its total float in the earlier update, then the task as "
            "the later update holds it."
        ),
        source="AACE RP 29R-03 3.4.E.9 and SVP 2.3.B.6; docs/formulas.md §5.2",
    ),
    "forensics_path_commitments": Reading(
        how=(
            "The week's commitments made on the earlier update's longest path, read as on the PPC page: each "
            "task, what it committed and whether it was kept. A miss here moves the finish."
        ),
        source="Last Planner (PPC); restricted to the longest path, xerscope's reading, docs/formulas.md §5.2",
    ),
    "forensics_path_churn": Reading(
        how=(
            "Per update after the first: tasks on the longest path, stayed, entered, left finished, left still "
            "open, left deleted, stability = stayed / (stayed + left still open), where the path was read, then "
            "the week's PPC over every commitment and over those on the path."
        ),
        source="AACE RP 29R-03 SVP 2.3.B.6; docs/formulas.md §5.2",
    ),
    "ev_last_weeks": Reading(
        how=(
            "One row per week, oldest first, from the status date that opens it to the next: the hours its opening "
            "update had left to do in the week, those the next update reports done, and their ratio."
        ),
        meaning="Each update is true until the next one: a week is judged on its own schedule, not on a baseline.",
        conclude="the week with the largest gap in hours is the one to look at; one asked few hours weighs little.",
        source="xerscope, on P6's budgeted labor units, dates and Performance % (docs/formulas.md §3).",
    ),
    "ev_changed_tasks": Reading(
        how=(
            "One row per task added, deleted or given another budget between the two schedules, the most hours at "
            "stake first: its budget and % complete before and now, its PV and EV as P6 reads them, and its EV at the "
            "new budget."
        ),
        meaning=(
            "P6 keeps the hours of the plan compared against. The confidence is the share of the hours planned or "
            "earned on tasks that did not change; it is not a probability."
        ),
        conclude="ask for the reason of the first rows: scope added, or hours estimated again.",
        source="xerscope, on P6's budgeted labor units and Performance % (docs/formulas.md §3).",
    ),
    "ev_window_weeks": Reading(
        how=(
            "One row per week of the pace (4 weeks), oldest first: the plan days gained and elapsed, and whether the "
            "baseline changed at the week's end."
        ),
        meaning="The pace is the sum of the plan days gained over the sum of the plan days elapsed.",
        conclude="the week with the largest gap is the one to look at.",
        source="xerscope (docs/formulas.md, Earned Schedule): weekly gains, each week read on the plan in force.",
    ),
    "ev_variance": Reading(
        how=(
            "One row per value of the group picked, the furthest behind first: the baseline tasks it holds, those that "
            "earned less than planned, BAC, PV, EV, SV, SPI, the lowest total float of the tasks behind, and the task "
            "with the most hours missing. The SV of the rows adds up to the page's."
        ),
        meaning="A total SV says how many hours are missing, not where: a group ahead hides another behind.",
        conclude=(
            "call the first row's owner first, starting with the task named; a group whose tasks behind have no float "
            "left threatens the finish even with fewer hours missing."
        ),
        source="docs/formulas.md §3 (EV, PV); the split is xerscope's.",
    ),
    "bl_compared": Reading(
        how=(
            "One row per plan at hand, the oldest first: the earlier updates, the baseline held by the latest file, "
            "the separate file picked (each baseline of a P6 XML export). Whether the latest update names it in P6, "
            "its status date and planned finish, the tasks of that update it holds, then its BAC, PV, EV and SPI on it."
        ),
        meaning="The work done is the same on every row: only the plan it is compared with changes.",
        conclude=(
            "SPIs, finishes and BAC close together: the choice matters little. Far apart: check in P6, or in the "
            "contract, which one was in force at the status date. A plan made again late reads better because "
            "it took the delay in."
        ),
        source="docs/formulas.md §3; the comparison is xerscope's.",
    ),
    "bl_candidates": Reading(
        how=(
            "One row per baseline the update may have: its id, status date and tasks, the version of the export "
            "holding it, and the evidence. With the comparison on: tasks of the update it holds, BAC, PV, EV, SPI."
        ),
        meaning=(
            "suggested = a version of the export has the update's status date, was added after its project and "
            "holds this baseline: a likely copy of the project, which carries the baseline then in force."
        ),
        conclude="close SPIs: the choice matters little; far apart: ask the planner which baseline was in force.",
        source="xerscope, from the P6 help, Copy Project Options (Baselines); docs/architecture.md.",
    ),
    "ev_anomalies": Reading(
        how=(
            "One row per anomaly of an update: what does not add up, then the hours earned and spent since the "
            "previous update (ev_gain_hr, ac_gain_hr); the first update is read from the start of the project."
        ),
        meaning=(
            "hours that fall were corrected or lost; hours earned without any spent, or the reverse, are progress "
            "and actuals entered in different weeks, or work outside the baseline."
        ),
        conclude="check the actuals of that week in P6 before reading a CPI or an EV / AC that includes it.",
        source="docs/formulas.md §3: GAO-20-195G, chapter 19, Validate the Data; DOE EVMSIH 2.0, 16.A.3.",
    ),
    "ev_calculation": Reading(
        how=(
            "measure, P6 column, formula, value this update: each EV figure with its P6 name and the numbers behind "
            f"it. {OWN_BASELINE}"
        ),
        source="Oracle P6 glossary (docs/formulas.md §3); EVMS EIA-748 names",
    ),
    "ev_updates": Reading(
        how=(
            "One row per update: PV, EV, AC, SV, SPI, SPI 4 weeks, BEI P6 / DCMA, CPI, EV / AC baselined; indices "
            f"written as text with a dash on the first update. {OWN_BASELINE}"
        ),
        source="docs/formulas.md §3; DCMA 14-Point item 14 (BEI)",
    ),
    "ev_tasks": Reading(
        how=(
            "Per baseline task present in the update: EV budget, schedule %, PV, technique, performance %, EV, "
            f"actual hours, EV finish. {OWN_BASELINE}"
        ),
        source="docs/formulas.md §3",
    ),
    "ev_es_min_max": Reading(
        how=(
            "Per baseline task present in the update, with a baseline start and duration: the baseline date its "
            "% complete reaches (ES_i = SD_i + PC_i × d_i), the same with its baseline total float added, and the "
            f"position of both from the plan start. {ES_MIN_MAX_CLOCK} ESmin is the lowest late position among "
            "the tasks below 100 %, ESmax the highest earned position among those above 0 %."
        ),
        source="Ballesteros-Pérez et al., Automation in Construction 103 (2019) 279-290; docs/formulas.md §3.1",
    ),
    "mta_slips": Reading(
        how=(
            "Per milestone: first and latest forecast, slip since first (wd), last update (wd), on its own "
            "calendar; later = negative. With a baseline: its date there and the working days from it, then the "
            "same against the plan in force before, when the baseline changed."
        ),
        conclude=(
            "a small gap to the baseline beside a large one to the plan before: the new plan took the delay in, "
            "the milestone did not get closer."
        ),
        source="docs/formulas.md §4 MTA",
    ),
    "mta_trend": Reading(
        how="The long frame of the chart: one row per milestone and update.",
        source="docs/formulas.md §4 MTA",
    ),
    "ppc_weeks": Reading(
        how="Per week: starts / finishes kept and committed, the three PPC, kept and committed together, note.",
        source="Last Planner System (PPC); docs/formulas.md §4",
    ),
    "ppc_not_completed": Reading(
        how="One row per commitment missed, the lowest total float first: the date W−1 forecast, the date now, the "
        "working days between them (negative = later), the task's % complete and total float in W. The float is blank, "
        "not 0, when the task is complete or the file holds none.",
        conclude="ask a recovery date first for the tasks with a float of 0 or less.",
        source="Last Planner System (PPC); Oracle, P6 help, View activity float values; docs/formulas.md §4",
    ),
    "ppc_commitments": Reading(
        how="Per commitment kept, or of a task deleted since (listed first, not counted): total float of the task in "
        "W, kind, kept, forecast at W−1, actual, forecast now, status now, in update.",
        source="Last Planner System (PPC); docs/formulas.md §4",
    ),
    "ppc_milestones": PPC_COMMITMENTS_READING,
    "ppc_wbs": Reading(
        how="Per WBS level 1: progress points, earned and actual hours this week, budget, tasks progressed.",
        source="docs/formulas.md §4 Roll-up",
    ),
    "site_alerts": Reading(
        how="Open Dalux items whose every candidate task is complete (DX-01), or not complete and on the longest "
        "path, with an item older than the limit (DX-02). One line per item and task.",
        source="docs/adr/0037",
    ),
    "site_not_judged": Reading(
        how="Items with a task but no verdict; the note says what is missing. Not the same as an item without alert.",
        source="docs/adr/0037",
    ),
    "site_unlinked": Reading(
        how="Rooms and lots of the export no task carries, most items first: names to add to the column file.",
        source="docs/adr/0036",
    ),
    "ppc_unplanned": Reading(
        how="Tasks absent from W−1 with an actual start by W's status date: work done outside W−1's plan.",
        source="docs/formulas.md §4",
    ),
    "ppc_lookahead": Reading(
        how=(
            "Per week and horizon (updates ahead): the plan read, the week's commitments, those that plan already "
            "held for the week (TA %), what that plan held for the week and how much of it was done (TMR %)."
        ),
        source=(
            "Last Planner: Hamzeh, Ballard & Tommelein 2012 (TA and TMR one and two weeks ahead; four and eight "
            "are xerscope's reading); docs/formulas.md §4"
        ),
    ),
    "ppc_asked": Reading(
        how=(
            "One row per start or finish the baseline dates by the end of the four weeks that the schedule gives late, "
            "does not date or no longer holds, or that is overdue: the baseline's date, P6's in this update, the "
            "working days between them (late negative), what the schedule gives and the total float. "
            "The CSV also has those done and on time."
        ),
        meaning="The delay to come: what the plan still counts on and the schedule has already moved.",
        conclude=(
            "act first on the rows with no float left; a row with float left does not move the finish yet. A task "
            '"Not in the update" was deleted: ask why, the baseline still counts its hours.'
        ),
        source="docs/formulas.md §4; the dates are P6's, the list is xerscope's.",
    ),
    "pace_windows": Reading(
        how=(
            "One row per number of weeks to come. Forecast finishes: every open task this update forecasts to finish "
            "by then, whatever its baseline date. The actual rates are the finishes made in as much working time of "
            "the project calendar, so a shutdown to come shortens the past periods too. Highest rate planned in "
            "the baseline: the busiest period of the whole baseline."
        ),
        meaning=(
            "Within the highest actual rate: the site already finished as many. Above the highest actual rate: more "
            "than it ever did, no more than the baseline planned at its busiest, often a normal ramp-up. Above the "
            "highest actual and baseline rates: more than both. Not enough history: the site started less than twice "
            "these weeks ago. Fewer than 10 finishes were forecast or made: too few to compare."
        ),
        conclude=(
            "when the forecast is much higher than the actual rates, look at the tasks it holds, then ask what will be "
            "different: a second crew, another sequence, a later date. Above the baseline rate too, look first at the "
            "finishes that are not in the baseline."
        ),
        source=(
            "An xerscope indicator, in none of P6, DCMA 14-Point and DECM. The dates are P6's; the rates, "
            "the limits of ten finishes and of twice the weeks, and the words are xerscope's (docs/formulas.md §4)."
        ),
    ),
    "pace_parts": Reading(
        how=(
            "One row per part of the work, each compared with its own past and its own share of the baseline, over the "
            "weeks picked. A task of the baseline counts in the part it has in this update, or in the baseline's file "
            "when it was deleted since. The parts with the most tasks at a total float of 0 or less come first, then "
            "those with the lowest total float, blank last. The parts whose history is under twice the weeks picked "
            "and that forecast more than they ever finished are named under the table, with their forecast finishes."
        ),
        meaning=(
            "The first rows are where a late finish may move the project's; the order does not say who will be late. "
            "The words are those of the table above. The highest rates of the parts need not be in the same weeks, so "
            "they do not add up to the project's."
        ),
        conclude=(
            "pick one of the first rows in Part of the work and read its tasks by total float. Where it is above its "
            "highest actual rate, read Not in the baseline too: work added since may explain the gap."
        ),
        source=(
            "An xerscope indicator, in none of P6, DCMA 14-Point and DECM. The total float is P6's; the "
            "parts, their order and the words are xerscope's (docs/formulas.md §4)."
        ),
    ),
    "pace_promises": Reading(
        how=(
            "The thick line adds up the finishes made. Each thin line is what one earlier update forecast, from its "
            "status date to the end of its weeks: it starts on the finishes made then, and those already due stand at "
            "that date. Dashed: what this update forecasts. Dotted: the baseline. At most eight earlier updates are "
            "drawn, the first and the latest among them; the table under the chart has them all."
        ),
        meaning=(
            "A thin line above the thick one forecast more than the site then finished. When the thin lines leave the "
            "line of the finishes with the same slope each month, no forecast was met."
        ),
        conclude="when the dashed line climbs as the thin ones did, ask what is different before you accept it.",
        source=(
            "An xerscope indicator, in none of P6, DCMA 14-Point and DECM. The dates are P6's; the lines and "
            "the share are xerscope's (docs/formulas.md §4)."
        ),
    ),
    "pace_promises_table": Reading(
        how=(
            "One row per earlier update, oldest first. Forecast finishes: the open tasks it forecast to finish by the "
            "end of its weeks. Actual finishes: the tasks this update says finished in those weeks, blank while they "
            "are not over. The forecast is blank when that update did not have the code of the part picked. A WBS or "
            "a code value renamed since that update is another part: the update then reads 0 forecast under the new "
            "name, whatever it forecast under the old one."
        ),
        meaning=(
            "Actual / forecast compares two counts, so it can pass 100 %: every finish counts, forecast or not. It is "
            "not the BEI of the DCMA 14-Point (DCMA-14), which counts the finishes against the baseline, nor a PPC, "
            "which follows the commitments one by one."
        ),
        conclude="when a share is low, look first for finishes reported late, then ask what delayed the others.",
        source="An xerscope indicator, in none of P6, DCMA 14-Point and DECM (docs/formulas.md §4).",
    ),
    "pace_lead_times": Reading(
        how=(
            "One row per lead time: the calendar days from the status date of a past update to the finish it forecast. "
            "Each past update counts its open tasks, so one task can count several times; Tasks counts it once. The "
            "percentages are cumulative: made by the day forecast, then at most 7, 14 and 28 days later. A task still "
            "open is late in every column. Milestones and level of effort left out. The weeks picked change nothing "
            "here."
        ),
        meaning=(
            "How long after its date a finish was made, in the updates loaded. The next dates may be held "
            "better or worse. It is not the BEI of the DCMA 14-Point (DCMA-14), which reads the baseline's dates."
        ),
        conclude=(
            "read the row of your date and keep that time after it when you book a crane, a delivery or the next "
            "trade, or ask why the dates move."
        ),
        source=(
            "An xerscope indicator, in none of P6, DCMA 14-Point and DECM. The dates are P6's; the lead times, the 28 "
            "days and the limit of ten tasks are xerscope's (docs/formulas.md §4)."
        ),
    ),
    "pace_asked": Reading(
        how=(
            "One row per open task this update forecasts to finish by the end of the weeks picked, milestones and "
            "level of effort left out: as many rows as Forecast finishes in the tables above. Already due: the finish "
            "is on or before the status date. Population, step by step says what was left out, and opens the tasks in "
            "the Gantt."
        ),
        conclude=(
            "go through the list with the trade, the tasks already due first: they are open and need a new date. Then "
            "act on those with no float left; a delay on a task with float does not move the finish yet."
        ),
        source=(
            "The dates are P6's; milestones and level of effort are left out, as in BEI (DCMA-14); the list is "
            "xerscope's (docs/formulas.md §4)."
        ),
    ),
    "ppc_progress": Reading(
        how=(
            "Tasks whose % complete, earned or actual hours moved: % previous, % now, Δ, earned and actual hours "
            "this week."
        ),
        source="docs/formulas.md §4 Progress delta",
    ),
    "ppc_variances": Reading(
        how=(
            "Per task, wd of its calendar between its date in W−1 / W−2 and now (reference − current): negative = "
            "later."
        ),
        source="xerscope (`analysis/updates/progress.py`)",
    ),
    "gantt_tasks": Reading(
        how=(
            "The bars as rows: task, WBS, status, float category, dates, total float and remaining (wd, dash when "
            f"complete), % complete, budget hours, constraint. {CHECKS_BASELINE}"
        ),
        source=(
            "Oracle P6 Professional Activities view and Define critical activities (via "
            "`explain.critical_definition`); xerscope `config.Settings`."
        ),
    ),
    "task_resources": TASK_TABLES_READING,
    "task_logic": TASK_TABLES_READING,
    "longer_task": Reading(
        how=(
            "one row per open task or milestone that finishes later by 1 working day or more of its own calendar, the "
            "soonest start first; level of effort left out. Before: the plan recalculated as it is. After: the same "
            "with the working days asked added to the Remaining Duration of the task shown, and to no other. Total "
            "float: what the task has before. Immediate successor: a relationship goes straight from the "
            "task shown to this one."
        ),
        conclude="warn the immediate successors first, the soonest start at the top; then look at the project finish.",
        source=(
            "xerscope CPM (`longer_task.recalculate_longer`), on the scheduling options of the file; the 1 working day "
            "is xerscope's (docs/formulas.md §5.6)."
        ),
    ),
    "tasks_table": Reading(
        how=(
            "P6's Activities view without its bars: the WBS tree, each node followed by its tasks, in P6's WBS "
            "order; a WBS row folds open and closed (▸ / ▾, Collapse all, Expand all, Level), its band shaded by "
            "its level, the top darkest. Columns: original and remaining duration in working days, % complete, "
            "start, finish, total float in working days; a WBS row carries the roll-up of the tasks under it "
            "(% complete weighted by hours, else duration; earliest start, latest finish, lowest total float) and "
            "no duration. A click on a task shows its details below; Previous task and Next task step through the "
            "tree's tasks."
        ),
        source="P6 TASK and PROJWBS of the update; roll-up: xerscope (`wbs.rollup`)",
    ),
    "logic_graph": Reading(
        how=(
            "opened over the page by Open Trace Logic in the task's sheet, or by a long press on a task of the "
            "Gantt; Back to the Gantt or Esc closes it. The task stands in the middle, "
            "one box per level of predecessors on the left and of successors on the right, every one of them, as "
            "far as the two Levels counters ask. The graph holds the logic of both updates, so a deleted link or task "
            "is still drawn. A card gives the task's total float, start and finish, remaining duration, % complete "
            "and first WBS level in the update shown, an amber line when it is on the longest path, and a strip "
            "of one cell per update of the series: full where a date, the remaining duration, the total float, "
            "the criticality or a relationship of the task changed against the update before. A link carries its "
            "type and lag, + when added, − when deleted, before → after when its type or lag changed; it is thick "
            "when it drives (recalculated by the CPM, the XER does not export it). Hover a card, a link's label or "
            "a row heading, or reach it with the Tab key, for what it means and every change. A click on a card "
            "traces that task, Previous task comes back, and the Gantt follows. Under History, the task from "
            "update to update: finish, finish variance against the update before (wd, negative when later), "
            "remaining duration, total float, path, and relationships added, deleted or changed (type or lag), one "
            "per pair of tasks; a click on a count lists them. Past 12 tasks, "
            "a level is folded into columns, the changed ones nearest the task, then the lowest total float; "
            "the heading counts them all."
        ),
        source="P6 TASK and TASKPRED of the two updates; changes: xerscope Changelog (`changelog.changelog`, "
        "`changelog.links_compared`); by update: `logic_history`; driving: xerscope CPM (`cpm.Schedule.links`)",
    ),
    "task_trail": Reading(
        how=(
            "one row per task opened from this panel, in the order they were opened (the one shown last), then "
            "one per predecessor and successor of the task shown, as far as Levels asks (1: its direct ones; 2: "
            "theirs too; the Level column says how far, Driving links only keeps the chain that drives the task); "
            "one column per update: the link (toward the task) as that update holds it (type, and driving when "
            "it sets the successor's date: recalculated by the CPM, the XER does not export it), P6's total "
            "float (TF) and free float (FF) in working days, then the primary / "
            "secondary constraint with its date. A blank cell: not in that update, or not linked to the task "
            "there. Select a row: a button then opens that task in the Gantt."
        ),
        source="P6 TASK (total_float_hr_cnt, free_float_hr_cnt, cstr_type, cstr_date, cstr_type2, cstr_date2) and "
        "TASKPRED of each update; driving: xerscope CPM (`cpm.Schedule.links`)",
    ),
    "task_constraints": Reading(
        how=(
            "each constraint added, removed or changed on the task between two consecutive updates, dated by the "
            "later update's status date: the Constraints rows of the changelog."
        ),
        source="xerscope changelog (`changelog.constraint_changes`)",
    ),
    "task_history": TASK_TABLES_READING,
    "export_tables": EXPORT_TABLES_READING,
    "export_fact_activity": EXPORT_TABLES_READING,
    "debug": Reading(
        how=("Raw readings for comparison with P6; no reading beyond each block's caption (`app/views/debug.py`)."),
        source="Oracle P6 EPPM 26 help, Schedule Project Log; P6 XER data map",
    ),
}


TSPI_HOLDS, TSPI_CATCH_UP = 1.00, 1.10  # Lipke: up to 1.00 the date holds; above 1.10 it is rarely caught up


SHORT_PACE_DAYS = 28  # the window of the recent pace (``evm.moving_window``)


def schedule_reading(
    gap_d: float | None,
    plan_reached: str,
    pace_4w: float | None,
    pace_all: float | None,
    finish_4w: str,
    finish_all: str,
    plan_finish: str,
    tspi: float | None,
    against_p6: str = "",
) -> str:
    """Put the Earned Schedule figures of an update into one paragraph, in the order a reader asks.

    Where the project stands, at what pace, whether it ends on the planned finish. Dates come formatted; a
    figure missing leaves its sentence out. ``against_p6`` (``p6_finish_reading``) takes the place of the
    finishes at the recent and overall paces: one finish at a pace in the text, the others on their cards.
    The only judgement is Lipke's TSPI band, which the TSPI help cites.
    """
    sentences = [
        _standing(gap_d, plan_reached),
        _pace(pace_4w, pace_all),
        against_p6 or _forecasts(finish_4w, finish_all),
        _tspi(tspi, plan_finish),
    ]
    return " ".join(sentence for sentence in sentences if sentence)


def p6_finish_reading(
    p6_finish: pd.Timestamp | None,
    at_pace: pd.Timestamp | None,
    pace: float | None,
    days: int,
    baseline_date: pd.Timestamp | None = None,
) -> str:
    """P6's forecast finish set against the date the plan ends at the pace held so far; empty without either.

    ``days``: the calendar days that pace covers, from ``baseline_date`` when it does not start with the plan. Under
    four weeks, the window of the other paces, the two dates are given and not compared.
    """
    if p6_finish is None or at_pace is None or pace is None or pd.isna(p6_finish):
        return ""
    held = "so far" if baseline_date is None else f"since the baseline of {baseline_date:%d %b %Y}"
    return (
        f"P6 forecasts the finish on {p6_finish:%d %b %Y}. At the pace held {held} ({pace:.2f} over {days} days) the "
        f"plan ends on {at_pace:%d %b %Y}{_against_p6(p6_finish, at_pace, days)}."
    )


def _against_p6(p6_finish: pd.Timestamp, at_pace: pd.Timestamp, days_covered: int) -> str:
    """How far the date of the pace held is from P6's; under four weeks, why that is not told."""
    if days_covered < SHORT_PACE_DAYS:
        return ": too few days to judge P6's date by, read it again after four weeks"
    days = (at_pace.normalize() - p6_finish.normalize()).days
    if days == 0:
        return ", the date P6 forecasts"
    return f", {abs(days)} calendar days {'later' if days > 0 else 'earlier'} than P6's forecast"


def baseline_change_text(change: pd.Series) -> str:
    """One row of ``evm.baseline_changes`` in words: the hours, the tasks and the lag on each of the two plans."""
    old_hours, new_hours = change["bac_old_hr"], change["bac_new_hr"]
    hours = f"BAC {new_hours:,.0f} h in both"
    if round(old_hours) != round(new_hours):
        hours = f"BAC {old_hours:,.0f} → {new_hours:,.0f} h"
    scope = f"tasks: {change['added']} added, {change['removed']} removed"
    lag = _lag_on_each_plan(change["gap_old_d"], change["gap_new_d"])
    return f"{change['data_date']:%d %b %Y}: new baseline. {hours}; {scope}.{lag}"


def _lag_on_each_plan(old_d: float, new_d: float) -> str:
    """Where the update stands on the plan it leaves and on the one it takes; empty when it stands the same."""
    if pd.isna(old_d) or pd.isna(new_d) or round(old_d) == round(new_d):
        return ""
    return f" The update is {_gap_text(old_d)} on the plan before and {_gap_text(new_d)} on the new one."


def _gap_text(gap_d: float) -> str:
    """Put a time gap in words: calendar days behind when negative, ahead when positive."""
    if round(gap_d) == 0:
        return "on time"
    return f"{abs(gap_d):.0f} calendar days {'behind' if gap_d < 0 else 'ahead'}"


def _standing(gap_d: float | None, plan_reached: str) -> str:
    """Where the project stands on its plan, from the time gap in calendar days."""
    if gap_d is None:
        return "Every planned hour is earned."
    if round(gap_d) == 0:
        return f"On plan: the plan reached is the status date ({plan_reached})."
    side = "behind" if gap_d < 0 else "ahead of"
    return f"{abs(gap_d):.0f} calendar days {side} the plan: the work done was planned for {plan_reached}."


def _pace(pace_4w: float | None, pace_all: float | None) -> str:
    """Compare the pace of the last four weeks with the pace since the first update; empty without both."""
    if pace_4w is None or pace_all is None:
        return ""
    trend = "slower than" if pace_4w < pace_all else "faster than" if pace_4w > pace_all else "the same as"
    return f"Pace over the last 4 weeks {pace_4w:.2f}, {trend} since the first update ({pace_all:.2f})."


def _forecasts(finish_4w: str, finish_all: str) -> str:
    """When the plan ends at each pace; empty without either forecast."""
    forecasts = [
        f"at the recent pace on {finish_4w}" if finish_4w else "",
        f"at the overall pace on {finish_all}" if finish_all else "",
    ]
    forecasts = [text for text in forecasts if text]
    return "The plan ends " + " and ".join(forecasts) + "." if forecasts else ""


def _tspi(tspi: float | None, plan_finish: str) -> str:
    """Read the pace the planned finish needs on Lipke's band; empty once the planned finish is passed."""
    if tspi is None:
        return ""
    if tspi <= TSPI_HOLDS:
        verdict = "the date holds"
    elif tspi <= TSPI_CATCH_UP:
        verdict = "it can be caught up"
    else:
        verdict = "it is rarely caught up (Lipke)"
    return f"Ending on the planned finish ({plan_finish}) needs a pace of {tspi:.2f}: {verdict}."


NO_ES_MIN = "No ESmin: no task below 100 % holds a baseline total float."
NO_ES_MAX = "No ESmax: no task is above 0 %."


def es_min_max_reading(
    es_min_wd: float | None,
    es_min_task: str,
    finish_at_es_min: str,
    es_max_wd: float | None,
    es_max_task: str,
    finish_at_es_max: str,
    is_es_min_finish_earlier: bool = False,
) -> str:
    """Put ESmin, ESmax and their finishes into one paragraph: the most delayed path, then the most advanced.

    Dates and task names come formatted; a finish not forecast comes empty, a figure not computed None.
    The bounds are the article's words (Ballesteros-Pérez et al. 2019), given only with both finishes.
    """
    sentences = [
        _path("most delayed", es_min_wd, es_min_task, finish_at_es_min, NO_ES_MIN),
        _path("most advanced", es_max_wd, es_max_task, finish_at_es_max, NO_ES_MAX),
    ]
    if finish_at_es_min and finish_at_es_max:
        sentences.append(
            "In the article the first finish is on average an upper bound of the project duration, the second a "
            "lower bound."
        )
        if is_es_min_finish_earlier:
            sentences.append("Here the first is the earlier of the two.")
    return " ".join(sentences)


def _path(name: str, position_wd: float | None, task: str, finish: str, missing: str) -> str:
    """Where one path stands on the baseline and the finish it forecasts; ``missing`` without a position."""
    if position_wd is None:
        return missing
    standing = f"The {name} path, set by {task}, stands at {position_wd:.1f} wd on the baseline"
    if not finish:
        return f"{standing}, at or past the plan finish: it forecasts no finish."
    return f"{standing}: if what is left goes as planned, the plan ends on {finish}."
