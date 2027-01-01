"""Overview page: where the project finishes, how it performs, and what to look at first."""

import streamlit as st

from xerscope.analysis import standard_score
from xerscope.analysis.quality.explain import critical_definition
from xerscope.analysis.readings import KPI_FORMULAS, OVERVIEW_KPI_HELP
from xerscope.analysis.updates.progress import finish_shift_since_first
from xerscope.app.access import sign_in
from xerscope.app.base import ui
from xerscope.app.base.session import counted
from xerscope.app.baseline.baselines import baseline_for
from xerscope.app.files.loading import background_jobs
from xerscope.app.page.cache import (
    ppc_by_week,
    project_point,
    score_errors,
    score_job,
    standard_results,
    standard_results_held,
)
from xerscope.app.page.state import page_header, partial_share, require_store, standards
from xerscope.config import DEFAULT_SETTINGS
from xerscope.report.sections import SMALLEST_WD, in_words, performance_alerts
from xerscope.viz import build_finish_trend
from xerscope.xer.load_warnings import LIMITS

# the page that explains each subject of the "To look at" list
PAGE_OF_SUBJECT = {
    "Finish": ("forensics", "Delay analysis"),
    "Commitments": ("ppc", "PPC & progress"),
    "Earned value": ("earned_value", "Earned value"),
    "Schedule quality": ("health", "Schedule health"),
}

NOTHING_CROSSED = "No figure crossed a threshold in this update."
SPI_NOT_MEASURED = "The SPI is not measured on this baseline; no other figure crossed a threshold in this update."

store = require_store()
latest = store.latest
summary = store.summary
last = summary.iloc[-1]
before = summary.iloc[-2] if len(summary) > 1 else None
point = project_point(latest)
spi = None if point is None else point.spi


def headline() -> str:
    """The forecast finish and what it moved by since the first update, in one sentence."""
    if latest.finish_date is None:
        return "The latest update has no forecast finish"
    sentence = f"The project finishes on {ui.fmt_date(latest.finish_date)}"
    if before is None:
        return sentence
    return f"{sentence}: {in_words(finish_shift_since_first(store))} since the first update"


def lead() -> str:
    """The move of the last update, then what was read."""
    read = (
        f"{counted(len(store), 'update')} read, {ui.fmt_date(store.first.data_date)} → {ui.fmt_date(latest.data_date)}."
    )
    return read if before is None else f"This update: {in_words(last['finish_shift_wd'])}. {read}"


def change_since_previous(column: str) -> str | None:
    """The count of ``column`` against the previous update's, None with one update."""
    return None if before is None else f"{int(last[column] - before[column]):+d} since the previous update"


def show_figures() -> None:
    """How much is done, against the plan, and how much is critical."""
    percents = {} if point is None else point.as_row()
    ui.kpis(
        [
            (
                "Percent complete",
                ui.fmt_number(percents.get("ev_pct"), "{:.1f} %"),
                None if point is None else f"{ui.fmt_number(percents['pv_pct'], '{:.1f} %')} planned",
                None,
                "off",
            ),
            ("SPI (labor units)", ui.fmt_number(spi, "{:.2f}")),
            (
                "Tasks complete",
                f"{int(last['complete'])} / {int(last['activities'])}",
                change_since_previous("complete"),
            ),
            (
                "Critical tasks",
                int(last["critical"]),
                change_since_previous("critical"),
                critical_definition(latest, DEFAULT_SETTINGS.critical_float_days),
                "inverse",
            ),
        ],
        helps=OVERVIEW_KPI_HELP,
    )
    figures = ("Forecast finish", "Shift since first update", "Percent complete", "SPI (labor units)")
    ui.formulas_popover((*figures, "Tasks complete", "Critical tasks"), KPI_FORMULAS)


available = standards()  # the built-in ones, the XERSCOPE_STANDARDS folder and this session's uploads
loading = st.session_state.get("_load_job") is not None  # the series is still being read


def score_section(polling: bool) -> None:
    """The score cards. ``polling``: the scores are computed in a thread (``score_job``); this runs
    as a fragment every second and fills each card as its standard finishes, the rest of the page
    not drawn again (``poll_scores``)."""
    held = {key: standard_results_held(standard, latest) for key, standard in available.items()}
    missing = [key for key, results in held.items() if results is None]
    for message in score_errors(latest, available).values():
        st.error(message, icon=":material/error:")
    if missing and polling:
        job = score_job(latest, store, available)
        held = {key: standard_results_held(standard, latest) for key, standard in available.items()}
        if not job.done:
            st.caption(f"Computing the scores · {len(job.held)}/{len(available)} standards")
    elif (
        missing
        and not loading
        and st.button(
            "Compute scores",
            icon=":material/calculate:",
            key="overview_scores",
            help="Runs every built-in standard on the latest update and fills the score cards; Schedule health "
            'reuses the results. Use it when the cards read "not computed yet"; it takes several seconds on a '
            "large file.",
        )
    ):
        held = {key: standard_results(standard, latest, store) for key, standard in available.items()}
    ui.score_cards(
        {available[key].name: None if results is None else standard_score(results) for key, results in held.items()}
    )


def is_a_score_missing() -> bool:
    """Whether a listed standard has a check that is not computed yet.

    A standard the score job settled in error is not missing: nothing more will come for it.
    """
    settled = score_errors(latest, available)
    return any(
        key not in settled and standard_results_held(standard, latest) is None for key, standard in available.items()
    )


def poll_scores() -> None:
    """Draw the score cards, as the fragment does every second, or end the polling. The timer of a
    fragment only goes with a full run of the page: a poll that finds every score asks for one, and
    the page then draws the cards without a fragment. Left to its timer, it read every check again
    each second for as long as the page stayed open."""
    if not is_a_score_missing():
        st.rerun(scope="app")
    score_section(polling=True)


def failing_checks() -> list[tuple[str, str]]:
    """The P6 checks that fail, once Schedule health or the scores have computed them."""
    results = standard_results_held(available["P6"], latest)
    if results is None:
        return []
    score = standard_score(results)
    failed = len(score.failed_ids)
    return [("Schedule quality", f"{failed} of the {score.evaluated} P6 criteria evaluated fail.")] if failed else []


def week_alerts() -> list[tuple[str, str]]:
    """What the last week says to look at, the PPC and SPI in the words of the report; nothing with one update.

    The finish only as the files give it: what moved it takes a recalculation, left to Delay analysis.
    """
    if before is None:
        return []
    shift_wd = last["finish_shift_wd"]
    is_later = shift_wd is not None and shift_wd < -SMALLEST_WD  # never of a missing shift (NaN)
    moved = [("Finish", f"The finish went later in this update: {in_words(shift_wd)}.")] if is_later else []
    return moved + performance_alerts(ppc_by_week(store)["ppc_week"], spi)


def coverage_alerts(share: str) -> list[tuple[str, str]]:
    """The SPI is partial when the baseline finds only part of the tasks (``share``, "" when it finds enough)."""
    return [("Earned value", f"Only {share} of tasks are in the baseline: the SPI is partial.")] if share else []


def show_to_look_at() -> None:
    """One line per thing to look at, with the page that explains it, then the messages of the reading."""
    ui.section("To look at")
    baseline = baseline_for(latest)
    share = "" if baseline is None else partial_share(latest, baseline)
    alerts = week_alerts() + coverage_alerts(share) + failing_checks()
    for subject, sentence in alerts:
        page, title = PAGE_OF_SUBJECT[subject]
        st.markdown(f"**{subject}**  \n{ui.md_text(sentence)}")
        st.page_link(f"views/{page}.py", label=f"See {title}")
    if not alerts:
        # an SPI the baseline in use cannot give is not within its threshold; one update reports nothing either way
        is_spi_unmeasured = before is not None and baseline is not None and spi is None
        st.caption(SPI_NOT_MEASURED if is_spi_unmeasured else NOTHING_CROSSED)
    if store.messages:
        to_check = sum(message.category == LIMITS for message in store.messages)
        st.page_link(
            "views/messages.py",
            label=f"{counted(len(store.messages), 'message')} while reading the files, {to_check} to check → Messages",
            icon=":material/info:",
            help="What reading the files said, one row per message with the files it comes from. To check: the limits, "
            "what these files hold that xerscope reads differently from P6.",
        )


page_header(headline(), store, latest, lead=lead())
show_figures()
trend, to_look_at = st.columns([3, 2], gap="large")
with trend:
    ui.section("Forecast finish by update")
    ui.chart(build_finish_trend(summary))
with st.expander("Score by standard"):
    st.caption(
        "Criteria in pass over criteria evaluated, on the latest update, against the baseline its file holds, else "
        "the one chosen on the sidebar's Baseline line. "
        "Shown once Schedule health or the button has computed them: the standards take several seconds "
        "on a large file."
    )
    if background_jobs() and not loading and is_a_score_missing():
        st.fragment(sign_in.polled(poll_scores), run_every=1.0)()
    else:
        score_section(polling=False)
with st.expander("Updates loaded"):
    ui.table(summary.drop(columns=["snapshot_idx", "project"]), key="overview_updates", reading="overview_updates")
with to_look_at.container(key="to_look_at"):
    show_to_look_at()
