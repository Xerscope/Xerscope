"""The Ask field of a page: a sentence, a list per word of what it may mean, and the tasks they give together.

    sentence = ask_sentence(column, "gantt")                                   # among the page's controls
    funnel = asked_funnel(sentence, "gantt", tasks, snapshot, nodes, baseline)  # once the page's tasks are known

Nothing is filtered before the reader shows the tasks: the lists open on the likeliest readings, each reading
with the number of tasks it gives (``analysis.ask.proposals``; the grammar, the file's own words, no model).
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from xerscope.analysis import query
from xerscope.analysis.ask.vocab import Vocabulary
from xerscope.analysis.schedule.baseline import Baseline
from xerscope.analysis.schedule.populations import Funnel
from xerscope.analysis.schedule.wbs import tree
from xerscope.app.base import ui
from xerscope.app.files.loading import file_variants, lexicon, refusals
from xerscope.app.page.cache import memo
from xerscope.viz import categorise
from xerscope.xer import Snapshot

PER_ROW = 3  # lists side by side
LEFT_OUT = "(left out)"  # the option of a word that filters nothing
NO_TASK_IN_PERIOD = "No task falls in these dates with the other filters: the dates are left out."
NONE_OUTSIDE_PERIOD = "With the other filters, excluding these dates leaves no task: the dates are left out."


def ask_sentence(column, page: str) -> str:
    """Draw the field in ``column`` and return the sentence typed; ``page`` keeps its state apart."""
    return column.text_input(
        "Ask the schedule",
        placeholder='"commissioning in May", "critical not started in civil works", "jalons en retard"…',
        **ui.kept(_field_key(page)),
        icon=":material/search:",
        max_chars=query.MAX_CHARS,
        help='A sentence in English or French ("commissioning in May", "jalons en retard"). Each word '
        "opens a list of the filters it may mean in this schedule, each with the tasks it gives. No model reads "
        "the schedule.",
    )[: query.MAX_CHARS]


def asked_of_update(page: str, snapshot: Snapshot, baseline: Baseline | None) -> Funnel | None:
    """Draw the field and its lists over every task of the update; return the funnel applied, None without one."""
    nodes = memo(("wbs_tree", snapshot.source), tree, snapshot, baseline=False)
    return asked_funnel(ask_sentence(st, page), page, snapshot.activities, snapshot, nodes, baseline)


def asks_for_level_of_effort(sentence: str, snapshot: Snapshot, nodes: pd.DataFrame) -> bool:
    """Return whether the sentence names level-of-effort tasks, for a page that hides them."""
    return bool(sentence) and query.names_level_of_effort(sentence, _vocabulary(snapshot, nodes))


def asked_funnel(
    sentence: str,
    page: str,
    tasks: pd.DataFrame,
    snapshot: Snapshot,
    nodes: pd.DataFrame,
    baseline: Baseline | None,
) -> Funnel | None:
    """Draw what the sentence may mean and return the funnel of the readings picked, None until it is applied."""
    if not sentence:
        return None
    # "critical" and "near critical" read the category the Gantt draws, on every page
    tasks = tasks.assign(category=categorise(tasks))
    population = query.Population(tasks, snapshot, nodes, baseline, _vocabulary(snapshot, nodes))
    held = _held(page, sentence, snapshot)
    try:
        asked = query.propose(sentence, population.vocab, nodes)
        if held["picks"] is None:
            held["picks"] = query.likeliest(asked, population)
    except RecursionError:  # parentheses nested past the recursive parser: said, never echoed
        st.warning("This sentence nests too many parentheses to be read.")
        return None
    _show_unread(asked.unread)
    if not asked.slots:
        st.markdown("No filter read in this sentence.")
        return None
    _show_slots(asked, held, population, page)
    funnel = query.funnel_of(asked, held["picks"], population)
    _show_outcome(funnel, held, page)
    return funnel if held["applied"] and funnel.steps else None


def _field_key(page: str) -> str:
    return f"{page}_ask"


def _held(page: str, sentence: str, snapshot: Snapshot) -> dict:
    """Return the reader's picks for this sentence on this update; another one starts afresh."""
    key = ui.kept(f"{page}_ask_held")["key"]  # the picks of the lists, forgotten with the sentence
    about = (sentence, snapshot.source)
    if st.session_state.get(key, {}).get("about") != about:
        st.session_state[key] = {"about": about, "picks": None, "applied": False}
    return st.session_state[key]


def _vocabulary(snapshot: Snapshot, nodes: pd.DataFrame) -> Vocabulary:
    """Return the words of the update shown and the server's own trade words, read once per update."""
    return memo(
        ("ask_vocabulary", snapshot.source),
        query.vocabulary,
        snapshot,
        nodes,
        lexicon(),
        query.lexicons(query.refuse(query.variants([snapshot]), refusals()), file_variants()),
        baseline=False,
    )


# --- what is drawn ------------------------------------------------------------------------------


def _show_unread(unread: tuple[str, ...]) -> None:
    if unread:
        named = ", ".join(f"**{ui.md_text(word)}**" for word in unread)
        st.markdown(f"Not found in this schedule, left out: {named}.")


def _show_slots(asked: query.Asked, held: dict, population: query.Population, page: str) -> None:
    """Draw a list per word of the sentence, ``PER_ROW`` side by side."""
    for start in range(0, len(asked.slots), PER_ROW):
        columns = st.columns(PER_ROW)
        for column, slot in zip(columns, asked.slots[start : start + PER_ROW], strict=False):
            _show_slot(column, asked, slot, held["picks"], population, page)


def _show_slot(
    column, asked: query.Asked, slot: query.Slot, picks: dict, population: query.Population, page: str
) -> None:
    """Draw the readings of one word, each with the tasks it gives, those that give none last."""
    counts = query.counts(asked, slot, picks, population)
    readings = sorted((reading.label for reading in slot.readings), key=lambda label: counts[label] == 0)
    options = [*readings, LEFT_OUT]
    key = f"{page}_ask_slot:{slot.at}"

    def keep_pick() -> None:
        chosen = st.session_state[key]
        picks[slot.at] = None if chosen == LEFT_OUT else chosen

    st.session_state[key] = picks[slot.at] or LEFT_OUT
    word = ui.label_text(slot.word)
    # written before the list is drawn: Streamlit keeps format_func in the session, so it must not hold the
    # population, which carries the tasks of this run
    written = {label: f"{query.said_in_list(slot, label, population.vocab)} · {counts[label]:,}" for label in readings}
    written[LEFT_OUT] = f"{LEFT_OUT} · {counts[None]:,}"
    column.selectbox(
        f"Not found: “{word}”. Did you mean" if slot.is_guess else word,
        options,
        **ui.kept(key),
        format_func=written.__getitem__,
        on_change=keep_pick,
        help="What this word may mean in this schedule, with the tasks shown if you pick it. Type to search the list.",
    )
    if query.is_period(slot) and picks[slot.at] is None and not any(counts[label] for label in readings):
        column.caption(NONE_OUTSIDE_PERIOD if slot.is_negated else NO_TASK_IN_PERIOD)


def _show_outcome(funnel: Funnel, held: dict, page: str) -> None:
    """Draw the funnel of the picks, and the button that applies them or takes them off."""
    count = len(funnel.rows)
    with st.container(horizontal=True, gap="small", vertical_alignment="center", key=f"{page}_ask_outcome"):
        if not held["applied"]:
            st.button(
                f"Show {count:,} {'task' if count == 1 else 'tasks'}",
                key=f"{page}_ask_apply",
                type="primary",
                disabled=not count or not funnel.steps,
                help="Applies these filters to the page. The lists stay open: a change then applies at once.",
                on_click=held.update,
                kwargs={"applied": True},
            )
        else:
            st.button(
                "Show all",
                key=f"{page}_ask_clear",
                icon=":material/close:",
                help="Empties the Ask field and its filters.",
                on_click=st.session_state.__setitem__,
                args=(_field_key(page), ""),
            )
        st.caption(ui.md_text(query.funnel_line(funnel)) if funnel.steps else "No filter picked: nothing to apply.")
