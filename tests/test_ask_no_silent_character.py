"""Nothing typed is dropped without a word: a character alone, and a word in an alphabet other than a to z.

WBS: Commissioning, code B; Third zone, code 3. Eight critical tasks: T3 "Check" under the first; under the second T1
"Pour level 3", T2 "Rack level 4", T4 "Заливка бетон", T5 "Στέγη", T6 "混凝土", T7 "हिन्दी" and T8 "พื้น", whose vowel
signs are combining marks, not letters. Expected sets read by hand.
"""

import pytest
from askkit import funnel, kept, read
from hypothesis import given
from hypothesis import strategies as st
from xerkit import ROOT_WBS, snap, todo

from xerscope.analysis import query
from xerscope.analysis.ask import proposals
from xerscope.analysis.ask.grammar import TABLE
from xerscope.analysis.ask.text import STOP, words_of
from xerscope.analysis.schedule.wbs import tree

pytestmark = pytest.mark.oracle("property")


def _node(wbs_id, code, name):
    return {
        "wbs_id": wbs_id,
        "proj_id": "1",
        "parent_wbs_id": "10",
        "wbs_short_name": code,
        "wbs_name": name,
        "proj_node_flag": "N",
    }


NODES = [*ROOT_WBS, _node("20", "B", "Commissioning"), _node("30", "3", "Third zone")]
TASKS = [
    todo(code, wbs_id=wbs_id, task_name=name)
    for code, wbs_id, name in (
        ("T3", "20", "Check"),
        ("T1", "30", "Pour level 3"),
        ("T2", "30", "Rack level 4"),
        ("T4", "30", "Заливка бетон"),
        ("T5", "30", "Στέγη"),
        ("T6", "30", "混凝土"),
        ("T7", "30", "हिन्दी"),
        ("T8", "30", "พื้น"),
    )
]
EVERY = {task["task_code"] for task in TASKS}


@pytest.fixture(scope="module")
def update():
    return snap(TASKS, wbs=NODES)


@pytest.mark.parametrize(
    ("sentence", "tasks", "named"),
    [
        ("level 3", {"T1", "T2"}, ("3",)),
        ("critical 3", EVERY, ("3",)),
        ("critical B", {"T3"}, ()),
        ("critical a", EVERY, ()),
        ("level 42", {"T1", "T2"}, ("42",)),
        ("what's critical", EVERY, ()),
        ("float > -5 d", EVERY, ()),
        ("бетон", {"T4"}, ()),
        ("critical бетон", {"T4"}, ()),
        ("critical кран", EVERY, ("кран",)),
        ("στέγη", {"T5"}, ()),
        ("ΣΤΕΓΗ", {"T5"}, ()),
        ("混凝土", {"T6"}, ()),
        ("critical 混凝", EVERY, ("混凝",)),
        ("हिन्दी", {"T7"}, ()),
        ("พื้น", {"T8"}, ()),
        ("critical काम", EVERY, ("काम",)),
    ],
)
def test_a_character_or_another_alphabet_filters_or_is_named(update, sentence, tasks, named):
    rows = update.activities.assign(category="Critical", total_float_hr_cnt=0.0)
    assert set(funnel(sentence, update, tasks=rows).rows["task_code"]) == tasks
    vocabulary = query.vocabulary(update, tree(update))
    assert read(sentence, vocabulary, tree(update)).unread == named


GRAMMAR = {word for phrase in TABLE for word in phrase}
ALPHABETS = "bqz7бжщξψ水火"  # Latin, Cyrillic, Greek, Chinese


@given(st.lists(st.text(alphabet=ALPHABETS, min_size=1, max_size=4), min_size=1, max_size=5))
def test_every_word_of_a_sentence_on_an_empty_schedule_is_named_or_filters_nothing_by_design(words):
    sentence = " ".join(words)
    named = " ".join(read(sentence, query.Vocabulary(wbs={})).unread).split()
    silent = [word for word in words_of(sentence) if word not in named]
    assert all(word in STOP | proposals.FILLER | GRAMMAR for word in silent), sentence


SIZES = {
    "P1": "Pipe Ø200 install",
    "P2": "Pipe Ø300 install",
    "P3": "Cable 200A",
    "P4": "Drain ø 110",
    "P5": "Pipe DN200",
    "P6": "Rør 200Ø",
}


@pytest.mark.parametrize(
    ("sentence", "tasks"),
    [
        ("200", {"P1", "P6"}),  # a whole word: not "200A" nor "DN200"
        ("ø200", {"P1", "P6"}),
        ("pipe 200", {"P1"}),
        ("pipe Ø300", {"P2"}),
        ("Φ300", {"P2"}),
        ("pipe φ200", {"P1"}),
        ("ø 110", {"P4"}),
        ("110", {"P4"}),
        ("rør", {"P6"}),
    ],
)
def test_the_diameter_sign_is_not_a_letter_of_the_size_it_marks(sentence, tasks):
    """By Unicode, U+00D8 is a letter; before or after a number it is written for a diameter."""
    update = snap([todo(code, task_name=name) for code, name in SIZES.items()])
    assert kept(sentence, update) == tasks
    assert read(sentence, query.vocabulary(update, tree(update)), tree(update)).unread == ()


MIXED = {"J": "泵P101安装", "F": "Rebar Φ200 slab", "R": "Труба 300мм", "C": "Cable tray"}


@pytest.mark.parametrize(
    ("sentence", "tasks"),
    [
        ("P101", {"J"}),
        ("泵P101安装", {"J"}),
        ("泵", {"J"}),
        ("P101安装", {"J"}),
        ("200", {"F"}),
        ("rebar 200", {"F"}),
        ("300", {"R"}),
        ("300мм", {"R"}),
    ],
)
def test_letters_of_another_script_are_words_apart_from_the_latin_and_digits_they_touch(sentence, tasks):
    update = snap([todo(code, task_name=name) for code, name in MIXED.items()])
    assert kept(sentence, update) == tasks
    assert read(sentence, query.vocabulary(update, tree(update)), tree(update)).unread == ()


@pytest.mark.parametrize("sentence", ["y a-t-il des tâches critiques", "existe-t-il des tâches critiques"])
@pytest.mark.parametrize("codes", [("T",), ("T", "Y")])
def test_the_letters_french_puts_in_a_question_name_no_branch(sentence, codes):
    """In "y a-t-il", "y" is a pronoun and the "t" between hyphens is there for the sound only."""
    nodes = [*ROOT_WBS, *(_node(code, code, f"Yard {code}") for code in codes)]
    update = snap([todo("A", wbs_id=codes[0]), todo("B")], wbs=nodes)
    rows = update.activities.assign(category="Critical", total_float_hr_cnt=0.0)
    assert set(funnel(sentence, update, tasks=rows).rows["task_code"]) == {"A", "B"}
    unread = read(sentence, query.vocabulary(update, tree(update)), tree(update)).unread
    assert not {"y", "t"} & set(unread)


@pytest.mark.parametrize("letter", ["T", "Y"])
def test_a_branch_coded_with_one_letter_is_still_found_by_it(letter):
    update = snap([todo("A", wbs_id=letter), todo("B")], wbs=[*ROOT_WBS, _node(letter, letter, "Tertiary works")])
    assert kept(f"wbs {letter}", update) == {"A"}
    assert kept(f"sans {letter}", update) == {"B"}


@pytest.mark.parametrize(
    "sentence",
    ["il y a", "y-a-t-il", "qu'y a-t-il", "qu’y a-t-il", "y en a-t-il", "y aura-t-il", "n'y a-t-il", "j'y vois"],
)
def test_the_french_there_is_names_no_branch_and_leaves_a_later_letter_alone(sentence):
    """French "il y a": there is. The "Y" said of the block after it is the block."""
    nodes = [*ROOT_WBS, _node("Y", "Y", "Yard")]
    update = snap([todo("A", wbs_id="Y"), todo("B")], wbs=nodes)
    vocabulary = query.vocabulary(update, tree(update))
    assert "y" not in read(sentence, vocabulary, tree(update)).unread
    assert not any("Yard" in label for label in read(sentence, vocabulary, tree(update)).labels)
    assert kept(f"{sentence} des tâches dans wbs Y", update) == {"A"}


NORDIC = {"A": "Sone SØ1 graving", "B": "Sone SØ2 graving", "C": "Sone NØ2 graving", "D": "Armering 4xØ16"}


@pytest.mark.parametrize(
    ("sentence", "tasks"),
    [("SØ1", {"A"}), ("sone SØ1", {"A"}), ("sø2", {"B"}), ("NØ2", {"C"}), ("Ø16", {"D"})],
)
def test_the_norwegian_letter_before_a_digit_stays_in_its_code(sentence, tasks):
    """After a letter Ø is a letter of the word; after "4x", times, it is the diameter sign."""
    update = snap([todo(code, task_name=name) for code, name in NORDIC.items()])
    assert kept(sentence, update) == tasks
    assert read(sentence, query.vocabulary(update, tree(update)), tree(update)).unread == ()


WHOLE = {
    "O": "Resistor 10Ω",
    "V": "Trafo 10kV",
    "K1": "КЖ1 бетон",
    "K2": "КЖ2 бетон",
    "H1": "1号楼结构",
    "H3": "3号楼结构",
    "M": "Coating 300µm",
    "D": "Δt control loop",
}


@pytest.mark.parametrize(
    ("sentence", "tasks"),
    [
        ("10Ω", {"O"}),
        ("КЖ1", {"K1"}),
        ("КЖ", {"K1", "K2"}),
        ("3号楼结构", {"H3"}),
        ("300µm", {"M"}),
        ("Δt", {"D"}),
        ("Δt control", {"D"}),
    ],
)
def test_a_word_the_file_writes_across_two_alphabets_is_read_whole(sentence, tasks):
    """A unit sign, a drawing mark or a building number is one word as the file writes it, whatever its WBS codes."""
    nodes = [*ROOT_WBS, _node("T", "T", "Tower")]
    update = snap(
        [todo(code, task_name=name, wbs_id="T" if code == "D" else "10") for code, name in WHOLE.items()], wbs=nodes
    )
    assert kept(sentence, update) == tasks
    assert read(sentence, query.vocabulary(update, tree(update)), tree(update)).unread == ()


def test_a_wbs_name_is_found_by_the_part_of_a_word_that_is_in_one_alphabet():
    update = snap([todo("A", wbs_id="P"), todo("B")], wbs=[*ROOT_WBS, _node("P", "PR", "泵房P101")])
    assert kept("P101", update) == {"A"}


LETTERED = {"P1": ("L", "H-pile driving"), "P3": ("L", "Grid line B footing"), "P4": ("H", "Handover pile")}


@pytest.mark.parametrize(
    ("sentence", "tasks"),
    [("H-pile", {"P1"}), ("grid line B", {"P3"}), ("Grid line B footing", {"P3"}), ("the H-pile", {"P1"})],
)
def test_a_letter_of_a_name_as_the_task_names_write_it_is_no_wbs_code(sentence, tasks):
    nodes = [*ROOT_WBS, _node("H", "H", "Handover"), _node("L", "L", "Lower"), _node("B", "B", "Basement")]
    update = snap([todo(code, wbs_id=wbs_id, task_name=name) for code, (wbs_id, name) in LETTERED.items()], wbs=nodes)
    assert kept(sentence, update) == tasks
