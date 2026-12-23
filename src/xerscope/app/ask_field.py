"""The Ask field of a page: a sentence, the sets of filters it may mean, and the one the reader picks.

    sentence = ask_sentence(column, "gantt")                      # the field, among the page's controls
    funnel = asked_funnel(sentence, "gantt", tasks, snapshot, nodes, baseline)  # once the page's tasks are known

Nothing is filtered before a pick: the field offers sets of filters, each with the tasks it gives
(``analysis.ask.proposals``; the grammar, the file's own words, no model).
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from xerscope.analysis import query
from xerscope.analysis.ask.vocab import Vocabulary
from xerscope.analysis.baseline import Baseline
from xerscope.app import ui
from xerscope.app.cache import memo
from xerscope.app.loading import file_variants, lexicon
from xerscope.xer import Snapshot

SPELLING_HELP = "Reads the word you typed as this one, for this sentence."


def ask_sentence(column, page: str) -> str:
    """Draw the field in ``column`` and return the sentence typed; ``page`` keeps its state apart."""
    return column.text_input(
        "Ask the schedule",
        placeholder='"commissioning in May", "critical not started in civil works", "jalons en retard"…',
        key=_field_key(page),
        icon=":material/search:",
        max_chars=query.MAX_CHARS,
        help='A sentence in English or French ("commissioning in May", "jalons en retard"). It offers sets of '
        "filters made from the file's own words, each with the tasks it gives: pick one. No model reads the "
        "schedule.",
    )[: query.MAX_CHARS]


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
) -> query.Funnel | None:
    """Draw what the sentence may mean and return the funnel of the set picked, None before a pick."""
    if not sentence:
        return None
    held = _held(page, sentence)
    vocabulary = _vocabulary(snapshot, nodes)
    try:
        asked = query.propose(sentence, vocabulary, tasks, snapshot, nodes, baseline, held["answers"])
    except RecursionError:  # parentheses nested past the recursive parser: said, never echoed
        st.warning("This sentence nests too many parentheses to be read.")
        return None
    picked = next((offer for offer in asked.offers if offer.labels == held["picked"]), None)
    if picked is None:
        _show_unread(asked.unread, asked.question)
        _show_question(asked.question, held)
        if not asked.unread:
            _show_offers(asked.offers, held)
        return None
    funnel = query.kept(picked, held["dropped"], tasks, snapshot, nodes, baseline)
    _show_picked(funnel, held, page)
    return funnel


def _field_key(page: str) -> str:
    return f"{page}_ask"


def _held(page: str, sentence: str) -> dict:
    """Return what the reader chose for this sentence; another sentence starts afresh."""
    key = f"{page}_ask_held"
    if st.session_state.get(key, {}).get("sentence") != sentence:
        st.session_state[key] = {"sentence": sentence, "answers": {}, "picked": None, "dropped": set()}
    return st.session_state[key]


def _vocabulary(snapshot: Snapshot, nodes: pd.DataFrame) -> Vocabulary:
    """Return the words of the update shown and the server's own trade words, read once per update."""
    return memo(
        ("ask_vocabulary", snapshot.source),
        query.vocabulary,
        snapshot,
        nodes,
        lexicon(),
        (),
        query.lexicons(file_variants()),
        baseline=False,
    )


# --- what is drawn ------------------------------------------------------------------------------


def _show_unread(unread: tuple[str, ...], question: query.Question | None) -> None:
    """Name the words the file does not hold, but the one the question is about."""
    words = [word for word in unread if question is None or word != question.word]
    if words:
        named = ", ".join(f"**{ui.md_text(word)}**" for word in words)
        st.markdown(f"Not found in this schedule: {named}. Nothing is filtered: try another word.")


def _show_question(question: query.Question | None, held: dict) -> None:
    """Ask which of its options a word meant, a button each."""
    if question is None:
        return
    with st.container(horizontal=True, gap="small", vertical_alignment="center", key="ask_question"):
        st.markdown(f"Which **{ui.md_text(question.word)}**?")
        for option in question.options:
            st.button(
                ui.md_text(option),
                key=f"ask_answer:{option}",
                type="tertiary",
                help=SPELLING_HELP,
                on_click=held["answers"].__setitem__,
                args=(question.word, option),
            )


def _show_offers(offers: tuple[query.Offer, ...], held: dict) -> None:
    """List the sets of filters, a button each, with the number of tasks each gives."""
    if not offers:
        st.caption("No task matches: nothing is filtered.")
        return
    st.caption("Pick a set of filters. Nothing is filtered yet.")
    with st.container(horizontal=True, gap="small", key="ask_offers"):
        for offer in offers:
            count = len(offer.funnel.rows)
            st.button(
                f"{' + '.join(ui.md_text(label) for label in offer.labels)} — {count} {_tasks(count)}",
                key=f"ask_pick:{' + '.join(offer.labels)}",
                help="Applies these filters. Each can be taken off afterwards.",
                on_click=held.update,
                kwargs={"picked": offer.labels, "dropped": set()},
            )


def _show_picked(funnel: query.Funnel, held: dict, page: str) -> None:
    """Draw the filters applied, a × each, their funnel, and the ways back."""
    with st.container(horizontal=True, gap="small", vertical_alignment="center", key="ask_filters"):
        for step in funnel.steps:
            st.button(
                f"{ui.md_text(step.label)} ×",
                key=f"ask_drop:{step.label}",
                help="Takes this filter off and keeps the others.",
                on_click=held["dropped"].add,
                args=(step.label,),
            )
        st.button(
            "Other filters",
            key="ask_back",
            type="tertiary",
            help="Goes back to the sets of filters offered for this sentence.",
            on_click=held.update,
            kwargs={"picked": None},
        )
        st.button(
            "Show all",
            key="ask_clear",
            type="tertiary",
            icon=":material/close:",
            help="Empties the Ask field and its filters.",
            on_click=st.session_state.__setitem__,
            args=(_field_key(page), ""),
        )
    st.caption(ui.md_text(query.funnel_line(funnel)) if funnel.steps else "No filter left: every task is shown.")


def _tasks(count: int) -> str:
    return "task" if count == 1 else "tasks"
