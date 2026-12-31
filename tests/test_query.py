"""analysis/query.py: a sentence read by the grammar, on the first reading of each word (tests/askkit.py)."""

import json
from pathlib import Path

import pandas as pd
import pytest
from askkit import funnel, kept, read
from asklex import LEXICON
from xerkit import SM, active, done, snap, todo

from xerscope.analysis import query
from xerscope.analysis.ask.grammar import CATEGORY_PHRASES, TABLE, Atom, Or
from xerscope.analysis.query import Vocabulary
from xerscope.analysis.schedule import wbs
from xerscope.viz import categorise
from xerscope.viz.gantt import CATEGORY_ORDER
from xerscope.xer.model import STATUS

SENTENCES = json.loads((Path(__file__).parent / "golden" / "ask.json").read_text(encoding="utf-8"))


@pytest.mark.oracle("property")
def test_the_grammar_names_the_values_the_page_filters_on():
    statuses = {value.value for kind, value in TABLE.values() if kind == "x" and getattr(value, "kind", "") == "status"}
    assert statuses == set(STATUS.values())
    assert {*CATEGORY_PHRASES, "Complete"} == set(CATEGORY_ORDER)


@pytest.mark.oracle("characterization")
def test_the_sentences_of_the_golden_file_give_the_same_filters(store):
    """tests/golden/ask.json: sentence -> the filters of its likeliest readings, each with the tasks left, on the
    demo series; compared one by one with the grammar this one replaced (2026-12-23), the differences read by hand."""
    snapshot, nodes, tasks, vocab = _demo(store)
    given = {}
    for text in SENTENCES:
        steps = funnel(text, snapshot, tasks=tasks, nodes=nodes, vocab=vocab).steps
        given[text] = [f"{step.label} -> {step.left}" for step in steps]
    assert {text: steps for text, steps in given.items() if steps != SENTENCES[text]} == {}


@pytest.mark.oracle("property")
def test_vocabulary_from_the_demo(store):
    snapshot = store.latest
    vocab = query.vocabulary(snapshot, wbs.tree(snapshot), LEXICON)
    assert vocab.wbs["7003"] == "CIV · Civil works" and "7000" not in vocab.wbs  # project node left out
    assert query.vocabulary(snapshot).wbs == vocab.wbs  # same names straight from snapshot.wbs
    assert vocab.resources["5001"] == ("CREW", "Site crew")
    assert {"earthworks", "design", "c3020"} <= vocab.words
    assert query.fold(float("nan")) == "" and query.fold("Béton Armé") == "beton arme"


@pytest.mark.oracle("property")
def test_lexicon_is_data_the_user_extends(tmp_path):
    assert query.load_lexicon() == ({}, [])  # no lexicon ships with the package
    (tmp_path / "acme.toml").write_text(
        '[[group]]\nwords = ["CVC", "HVAC", "chauffage ventilation"]\n', encoding="utf-8"
    )
    (tmp_path / "bad.toml").write_text("[[group]\n", encoding="utf-8")
    mine, errors = query.load_lexicon(tmp_path)
    assert errors and errors[0].startswith("bad.toml:")
    assert mine["cvc"] == ("hvac", "chauffage ventilation") and "mecanique" not in mine
    lexicon = Vocabulary(wbs={"h": "HVAC · HVAC"}, lexicon=mine)
    assert read("CVC en cours", lexicon).labels == ("WBS: HVAC", "In progress")  # the company's word finds its node
    assert read("CVC en cours", Vocabulary(wbs=lexicon.wbs)).unread == ("cvc",)


def test_no_lexicon_file_is_packaged_or_tracked_under_src():
    import subprocess
    from pathlib import Path

    import xerscope

    package = Path(xerscope.__file__).parent
    assert not [p for p in package.rglob("*.toml") if "lexicon" in p.parts or p.parent.name == "lexicon"]
    root = package.parent.parent
    tracked = subprocess.run(
        ["git", "ls-files", "src"], cwd=root, capture_output=True, text=True, check=False
    ).stdout.split()
    assert not [p for p in tracked if "lexicon" in p and p.endswith(".toml")], tracked


def _demo(store):
    snapshot = store.latest
    nodes = wbs.tree(snapshot)
    tasks = snapshot.activities.assign(category=categorise(snapshot.activities))
    return snapshot, nodes, tasks, query.vocabulary(snapshot, nodes, LEXICON)


def _rows(text, store) -> set[str]:
    snapshot, nodes, tasks, vocab = _demo(store)
    return kept(text, snapshot, tasks=tasks, nodes=nodes, vocab=vocab)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("text", "complement_of"),
    [
        ("not critical", "critical"),
        ("non critique", "critique"),
        ("pas critique", "critique"),
        ("not complete", "complete"),
        ("non terminées", "terminées"),
        ("not in progress", "in progress"),
        ("not normal", "normal"),
        ("sauf jalons", "jalons"),
    ],
)
def test_a_negation_is_the_complement_in_the_page_population(store, text, complement_of):
    _, _, tasks, _ = _demo(store)
    asked, positive = _rows(text, store), _rows(complement_of, store)
    assert positive and asked == set(tasks["task_code"]) - positive


@pytest.mark.oracle("property")
def test_or_is_a_union_across_facets_and_binds_tighter_than_and(store):
    _, _, tasks, _ = _demo(store)
    critical = set(tasks.loc[tasks["category"] == "Critical", "task_code"])
    complete = set(tasks.loc[tasks["status"] == "Complete", "task_code"])
    assert _rows("critique ou terminé", store) == critical | complete and critical and complete
    civ = set(tasks.loc[tasks["wbs_code"] == "CIV", "task_code"])
    assert _rows("critique ou terminé en génie civil", store) == (critical | complete) & civ
    assert _rows("non critique ou terminé", store) == (set(tasks["task_code"]) - critical) | complete
    assert _rows("pas non critique", store) == critical  # double negation


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("text", "column", "check"),
    [
        ("float < 10", "total_float_d", lambda tf: tf < 10),  # a number without unit: working days
        ("marge totale au moins 15 jours", "total_float_d", lambda tf: tf >= 15),
        ("float zero", "total_float_d", lambda tf: tf == 0),
        ("float < 80h", "total_float_hr_cnt", lambda tf: tf < 80),
        ("durée supérieure à 20 jours", "original_d", lambda od: od > 20),
        ("avancement > 50%", "pct_complete", lambda pct: pct > 50),
    ],
)
def test_a_comparison_reads_the_column_in_its_unit(store, text, column, check):
    _, _, tasks, _ = _demo(store)
    open_float = column.startswith("total_float")
    population = tasks[~tasks["is_complete"]] if open_float else tasks
    expected = set(population.loc[check(population[column]).fillna(False), "task_code"])
    assert expected and _rows(text, store) == expected


@pytest.mark.oracle("property")
def test_long_durations_are_the_p6_check_schedule_set(store):
    """P6 Check Schedule "Long Durations" (101248): remaining duration over x = 352 h."""
    _, _, tasks, _ = _demo(store)
    assert _rows("long durations", store) == set(tasks.loc[tasks["remain_drtn_hr_cnt"] > 352, "task_code"])


@pytest.mark.oracle("property")
def test_constraints_open_ends_and_longest_path(store):
    from xerscope.analysis.quality.p6.check_schedule import P6_HARD_CONSTRAINTS, SOFT_CONSTRAINTS
    from xerscope.analysis.schedule.populations import (
        constrained_by,
        has_predecessor_in_project,
        has_successor_in_project,
    )

    snapshot, _, tasks, _ = _demo(store)
    soft = set(tasks.loc[constrained_by(tasks, SOFT_CONSTRAINTS, ignore_started_starts=True), "task_code"])
    hard = set(tasks.loc[constrained_by(tasks, P6_HARD_CONSTRAINTS, ignore_started_starts=True), "task_code"])
    assert soft == {"P2040", "X4050"} and _rows("soft constraints", store) == soft
    assert _rows("hard constraints", store) == hard and _rows("contraintes", store) >= soft
    no_pred = set(tasks.loc[~has_predecessor_in_project(snapshot, tasks) & ~tasks["has_external_pred"], "task_code"])
    no_succ = set(tasks.loc[~has_successor_in_project(snapshot, tasks) & ~tasks["has_external_succ"], "task_code"])
    assert no_pred and _rows("sans prédécesseur", store) == no_pred and _rows("sans successeur", store) == no_succ
    assert _rows("open ends", store) == no_pred | no_succ
    driving = set(tasks.loc[tasks["on_longest_path"] & ~tasks["is_complete"], "task_code"])
    for sentence in ("longest path", "driving", "driving tasks", "chemin directeur"):
        assert _rows(sentence, store) == driving, sentence


@pytest.mark.oracle("property")
def test_an_activity_id_is_that_activity_exactly(store):
    assert _rows("C3020", store) == {"C3020"}
    assert _rows("c3020 ou c3030", store) == _rows("c3020 c3030", store) == {"C3020", "C3030"}


@pytest.mark.oracle("property")
def test_search_words_are_each_found_in_any_order(store):
    """ "installation piping" finds "Piping installation": each word, not one phrase."""
    assert _rows("installation piping", store) == _rows("piping installation", store) == {"X4020"}


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("text", "same_as"),
    [
        ("pas xyzzy critique", "critique"),  # the NOT is said of the unread word, never of the next one
        ("critique ou xyzzy", "critique"),
        ("not (xyzzy or critical)", "not critical"),
        ("critique et quasi critique", "critique ou quasi critique"),  # a task has one float category: they add up
        ("en cours et terminées", "en cours ou terminées"),
        ("c3020 c3030", "c3020 or c3030"),
    ],
)
def test_a_word_left_out_and_two_values_of_one_field_never_empty_nor_invert_the_set(store, text, same_as):
    assert _rows(text, store) == _rows(same_as, store) != set()


@pytest.mark.oracle("property")
def test_a_reading_left_out_takes_its_negation_with_it(store):
    snapshot, nodes, tasks, vocab = _demo(store)
    population = query.Population(tasks, snapshot, nodes, None, vocab)
    asked = query.propose("not complete critical", vocab, nodes)
    complete, critical = asked.slots
    funnel_left = query.funnel_of(asked, {critical.at: critical.readings[0].label}, population)
    assert set(funnel_left.rows["task_code"]) == _rows("critical", store)
    assert complete.readings[0].label == "Complete"


@pytest.mark.oracle("property")
def test_late_is_p6_late_activities_and_negative_float_is_its_own_set(store):
    """Late = P6 Check Schedule Late Activities (P6-12, 101248): open, forecast finish later than the
    baseline finish in working time (46278), the planned finish without one. The set, not P6-12's
    population: P6-12 leaves milestones and LOE out of its count, "jalons en retard" keeps them.
    "Marge négative" is total float < 0 (P6-14). Critical is a third set."""
    from rulekit import codes, run_on_store

    from xerscope.analysis.schedule.baseline import Baseline

    snapshot, nodes, tasks, vocab = _demo(store)
    first = Baseline.from_snapshot(store.first)
    late = kept("en retard", snapshot, tasks=tasks, nodes=nodes, vocab=vocab, baseline=first)
    flagged = set(codes(run_on_store(store, len(store) - 1, "P6-12")))
    other = set(tasks.loc[tasks["is_milestone"] | tasks["is_loe"], "task_code"])
    assert flagged and flagged <= late and late - flagged <= other
    bl = tasks[["task_code"]].join(first.frame[["bl_finish"]], on="task_code")["bl_finish"]
    by_hand = snapshot.work_hours(tasks["clndr_id"], bl.combine_first(tasks["target_end_date"]), tasks["finish"]) > 0
    assert late == set(tasks.loc[by_hand & ~tasks["is_complete"], "task_code"])
    negative = set(tasks.loc[~tasks["is_complete"] & (tasks["total_float_hr_cnt"] < 0), "task_code"])
    assert _rows("marge négative", store) == _rows("negative float", store) == negative
    assert _rows("late", store) != _rows("critique", store)
    planned = kept("late", snapshot, tasks=tasks, nodes=nodes, vocab=vocab)  # no baseline: planned finish
    assert planned == set(
        tasks.loc[
            ~tasks["is_complete"]
            & (snapshot.work_hours(tasks["clndr_id"], tasks["target_end_date"], tasks["finish"]) > 0),
            "task_code",
        ]
    )


@pytest.mark.oracle("property")
def test_dates_count_from_the_data_date(store):
    """Demo data date 2026-10-19 (a Monday): this week = [19/10, 26/10), next week = [26/10, 02/11)."""
    snapshot, nodes, tasks, vocab = _demo(store)
    assert snapshot.data_date == pd.Timestamp("2026-10-19 08:00")
    week = (pd.Timestamp("2026-10-26"), pd.Timestamp("2026-11-02"))
    starting = set(tasks.loc[(tasks["start"] >= week[0]) & (tasks["start"] < week[1]), "task_code"])
    assert starting and _rows("starting next week", store) == _rows("commence la semaine prochaine", store) == starting
    finishing = set(tasks.loc[tasks["finish"] < pd.Timestamp("2027-01-01"), "task_code"])
    assert _rows("finissent avant fin décembre", store) == finishing
    slot = query.propose("next week", vocab, nodes).slots[0]  # no date named: the reader picks which one
    assert [reading.label.split()[0] for reading in slot.readings] == ["Start", "Active", "Finish"]
    assert read("starting next week", vocab, nodes).labels == ("Start 26/10/2026–01/11/2026",)  # not "setting" (MEC)


@pytest.mark.oracle("property")
def test_the_hard_constraint_filter_names_the_p6_set():
    """P6 Professional's hard set (Check Schedule, 101248) differs from DCMA's and EPPM's: the
    chip and the answer name it, in P6's own constraint names."""
    vocab = Vocabulary(wbs={}, words=frozenset())
    names = "Mandatory Start, Start On, Mandatory Finish, Finish On"
    for text in ("hard constraints", "contraintes dures", "mandatory constraint"):
        assert read(text, vocab).labels == (f"With a hard constraint (P6: {names})",), text
    assert read("soft constraints", vocab).labels == ("With a soft constraint",)


@pytest.mark.oracle("property")
def test_without_predecessor_is_literal():
    """ "No predecessor" is every activity with no incoming relationship, with no exemption: a
    started activity and a start milestone are kept (P6-01's exemptions are the check's)."""
    file = snap(
        [active("A1"), todo("M1", **SM), todo("B1"), todo("B2")],
        [("A1", "B1", "PR_FS", 0), ("M1", "B2", "PR_FS", 0)],
    )
    for text in ("no predecessor", "without predecessor", "sans prédécesseur", "aucun prédécesseur"):
        assert kept(text, file) == {"A1", "M1"}, text


@pytest.mark.oracle("property")
def test_blocking_names_no_set():
    """ "Bloque" / "blocks" / "blocking" have no P6 meaning: unknown words, never the critical path."""
    vocab = Vocabulary(wbs={}, words=frozenset())
    for word in ("bloque", "blocks", "blocking", "bloquant", "bloquantes"):
        assert (read(word, vocab).clauses, read(word, vocab).unread) == ((), (word,)), word


@pytest.mark.oracle("standard")
def test_an_activity_id_of_digits_only_is_that_activity_exactly():
    """A number no clause reads is still an Activity ID (ADR-0020: nothing is silent)."""
    file = snap([todo("1000"), todo("1010"), todo("A2000")])
    assert kept("1000", file) == {"1000"}
    assert kept("1000 or 1010", file) == {"1000", "1010"}


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    "text",
    [
        "float < -5 d",
        "float < −5 d",
        "float < -5d",
        "marge inférieure à -5 jours",
        "float between -12 and -2 d",
    ],
)
@pytest.mark.oracle("property")
def test_a_negative_threshold_keeps_its_sign(text):
    """Total float at 8 h a day: A1 -80 h = -10 wd, A2 24 h = 3 wd, A3 0, A4 200 h = 25 wd: only A1 is below -5."""
    floats = {"A1": "-80", "A2": "24", "A3": "0", "A4": "200"}
    file = snap([todo(code, total_float_hr_cnt=hours) for code, hours in floats.items()])
    assert kept(text, file) == {"A1"}


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("text", ["finish late", "activities which finish late", "finishes late"])
def test_a_finish_word_without_a_date_is_never_read_as_complete(text):
    """A1 is open and forecast after its planned finish of 4 March: late. A2, planned 31 March, is on time."""
    file = snap([todo("A1", target_end_date="2026-03-04 17:00"), todo("A2", target_end_date="2026-03-31 17:00")])
    assert kept(text, file) == {"A1"}


@pytest.mark.oracle("property")
def test_a_word_is_never_read_as_another_activity_id_nor_a_common_word_as_a_node():
    vocab = Vocabulary(wbs={"1": "SET · Equipment setting"}, words=frozenset({"a1001", "setting", "equipment"}))
    for text in ("A1000", "a1005", "starting"):
        got = read(text, vocab)
        assert (got.clauses, got.guessed, got.unread) == ((), (), (query.fold(text),)), text


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("said", "offered"),
    [("critque", "Critical"), ("not strated", "Not started"), ("equipmnt", 'Name contains "equipment"')],
)
def test_a_misspelt_word_is_offered_and_never_picked(said, offered):
    vocab = Vocabulary(wbs={}, words=frozenset({"equipment"}))
    asked = query.propose(said, vocab, pd.DataFrame({"wbs_id": [], "parent": []}))
    (slot,) = asked.slots
    assert slot.is_guess and slot.word == said and [reading.label for reading in slot.readings] == [offered]


@pytest.mark.oracle("property")
def test_a_word_of_the_grammar_that_filters_nothing_is_named():
    vocab = Vocabulary(wbs={}, words=frozenset())
    assert read("marge > 2 semaines", vocab).unread == ("marge", "2", "semaines")
    assert read("starting", vocab).unread == ("starting",)


@pytest.mark.oracle("property")
def test_a_code_type_said_with_its_value_is_one_name():
    vocab = Vocabulary(wbs={}, codes={"c1": ("Zone", "B2", "North"), "c2": ("Room", "B2", "")})
    assert read("zone B2", vocab).labels == ("Zone: B2",) and read("zone B2", vocab).unread == ()


# --- variants generated from the files (analysis/ask/generated.py) ---------------------------

NAMES = [  # written by hand: each group below, and the pairs that must stay apart
    "Mec. installation", "Mechanical test", "Fondation pieux", "Fondations radier", "Béton coulage",
    "Beton armé", "Montage pompe", "Montages pompes", "Installation vanne", "Instalation câbles", "Pose câble",
    "Poste HT", "Pre-test", "Prefabrication", "Excavation", "Excavatoin", "Canal", "Canaux", "Piping", "Paving",
]  # fmt: skip
GROUPS = [  # plural (FR/EN, -al/-aux), abbreviation with its dot
    ["cable", "cables"], ["canal", "canaux"], ["fondation", "fondations"], ["mec", "mechanical"],
    ["montage", "montages"], ["pompe", "pompes"],
]  # fmt: skip
APART = [  # one letter apart is listed for review, never grouped (tests/test_ask_variants.py)
    ("pose", "poste"), ("pre", "prefabrication"), ("excavation", "excavatoin"), ("piping", "paving"),
    ("instalation", "installation"),
]  # fmt: skip


def test_variants_are_grouped_by_written_rules_within_one_column():
    from xerkit import snap, todo

    file = snap(
        [todo(f"A{i}", task_name=name) for i, name in enumerate(NAMES)],
        wbs=[{"wbs_id": "10", "proj_id": "1", "wbs_short_name": "W", "wbs_name": "Pompes", "proj_node_flag": "N"}],
    )
    groups = query.variants([file])
    assert groups == {"TASK.task_name": GROUPS}  # every group expected, none other: precision and recall 1
    together = {frozenset(g) for g in groups["TASK.task_name"]}
    assert not any({a, b} <= g for a, b in APART for g in together)
    # "Pompes" (a WBS name) and "pompe" (an activity name) stay apart: a group never crosses a column
    assert "PROJWBS.wbs_name" not in groups
    assert query.variants([file]) == groups  # deterministic
    assert query.variant_counts(groups) == {"TASK.task_name": 6}


def test_the_demo_series_holds_no_variant(store):
    """The demo's names have no plural pair, abbreviation or near-spelling within a column: no
    group, so no false one ("complete" / "completion", "piping" / "paving", "setting" / "site")."""
    assert query.variants(list(store)) == {}


@pytest.mark.oracle("property")
def test_variants_read_within_their_column_only():
    groups = [["mec", "mechanical"]]
    wbs_names = {"1": "M1 · Mechanical"}
    words = frozenset({"mechanical"})
    on_names = Vocabulary(wbs=wbs_names, words=words, variants=query.lexicons({"TASK.task_name": groups}))
    assert read("mec", on_names).labels == ('Name contains "mechanical"',)
    on_wbs = Vocabulary(wbs=wbs_names, words=words, variants=query.lexicons({"PROJWBS.wbs_name": groups}))
    assert read("mec", on_wbs).labels == ("WBS: Mechanical",)


def test_a_generated_file_is_read_back_per_column(tmp_path):
    groups = {"TASK.task_name": [["pompe", "pompes"]], "RSRC.rsrc_name": [["grue", "grues"]]}
    (tmp_path / "generated.toml").write_text(query.variants_toml(groups), encoding="utf-8")
    assert query.load_variants(tmp_path) == groups
    assert query.load_lexicon(tmp_path) == ({}, [])  # column groups never join the global lexicon
    merged = query.lexicons(groups, {"TASK.task_name": [["vanne", "vannes"]]})
    assert merged["TASK.task_name"] == {
        "pompe": ("pompes",),
        "pompes": ("pompe",),
        "vanne": ("vannes",),
        "vannes": ("vanne",),
    }


def test_a_curated_file_not_utf8_or_misshaped_is_skipped_and_named_without_its_words(tmp_path):
    """curated/ is edited by hand: a file in another encoding, or a key that is not a list of
    tables, is skipped and named with where it fails (file and byte, or table number), never
    read in part nor quoted, and never raises."""
    latin = '[[group]]\nwords = ["Mécanique", "MEC"]\n'
    (tmp_path / "latin.toml").write_bytes(latin.encode("cp1252"))
    (tmp_path / "refuse.toml").write_text('refuse = "x"\n', encoding="utf-8")
    (tmp_path / "words.toml").write_text('[[group]]\nwords = "abc"\n', encoding="utf-8")
    (tmp_path / "column.toml").write_text('[[group]]\ncolumn = "TASK.task_name"\nwords = 3\n', encoding="utf-8")
    (tmp_path / "top.toml").write_text("group = 3\n", encoding="utf-8")
    lexicon, errors = query.load_lexicon(tmp_path)
    assert lexicon == {}
    assert errors == [
        "column.toml: group #1 needs a list of words",
        f"latin.toml: not UTF-8 at byte {latin.index('é')}",
        "top.toml: group #1 needs a list of words",
        "words.toml: group #1 needs a list of words",
    ]
    assert query.load_refusals(tmp_path) == ([], ["refuse.toml: refuse #1 needs a column and two words or more"])
    assert query.load_variants(tmp_path) == {}


def test_a_curated_refusal_drops_the_generated_group_that_holds_its_words(tmp_path):
    """curated/ wins over generated/: a refusal names words of one column never to read as one;
    the generated group holding them all is dropped whole, in that column only."""
    (tmp_path / "refusals.toml").write_text(
        '[[refuse]]\ncolumn = "PROJWBS.wbs_name"\nwords = ["Fondation", "fondations"]\n'
        '[[refuse]]\nwords = ["beton", "betons"]\n',  # no column: named, not applied
        encoding="utf-8",
    )
    refusals, errors = query.load_refusals(tmp_path)
    assert refusals == [("PROJWBS.wbs_name", frozenset({"fondation", "fondations"}))]
    assert errors == ["refusals.toml: refuse #2 needs a column and two words or more"]
    generated = {
        "PROJWBS.wbs_name": [["beton", "betons"], ["fondation", "fondations", "fondatoins"]],
        "TASK.task_name": [["fondation", "fondations"]],
    }
    assert query.refuse(generated, refusals) == {
        "PROJWBS.wbs_name": [["beton", "betons"]],
        "TASK.task_name": [["fondation", "fondations"]],
    }
    assert query.refuse({"PROJWBS.wbs_name": [["fondation", "fondations"]]}, refusals) == {}


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("value", ["A", "A1"])
def test_a_value_two_code_types_hold_is_a_reading_per_type_and_one_alone_once_the_type_is_said(value):
    """A value is unique only within its type (XER Data Map, ACTVCODE): "A" of Zone and "A" of Room are two."""
    update = snap([todo("X"), todo("Y"), todo("W")], codes=[("X", "Zone", value), ("Y", "Room", value)])
    nodes = wbs.tree(update)
    vocab = query.vocabulary(update, nodes)
    population = query.Population(update.activities, update, nodes, None, vocab)
    (slot,) = (asked := query.propose(f"room {value}", vocab, nodes)).slots
    assert [reading.label for reading in slot.readings] == [f"Room: {value}"]
    assert set(query.funnel_of(asked, query.likeliest(asked, population), population).rows["task_code"]) == {"Y"}
    if len(value) > 1:  # a letter alone is an article ("a"), read only after its type
        (slot,) = query.propose(value, vocab, nodes).slots
        assert {f"Zone: {value}", f"Room: {value}"} <= {reading.label for reading in slot.readings}


@pytest.mark.oracle("standard")
def test_driving_is_open_work_on_the_longest_path_and_a_trade_word_where_the_file_says_so():
    """Oracle: "Longest path defines the sequence of driving activities". A finished task drives nothing any more.
    In a file with pile driving, "pile driving" is the work, "driving" offers both."""
    tasks = [
        todo("A", task_name="Pile driving zone A"),
        todo("B", task_name="Pile caps", driving_path_flag="Y"),
        done("C", task_name="Survey", driving_path_flag="Y"),
    ]
    update = snap(tasks)
    assert set(funnel("driving tasks", update).rows["task_code"]) == {"B"}
    assert set(funnel("pile driving", update).rows["task_code"]) == {"A"}
    nodes = wbs.tree(update)
    (slot,) = query.propose("driving", query.vocabulary(update, nodes), nodes).slots
    assert [reading.label for reading in slot.readings] == ['Name contains "driving"', "Driving (P6 longest path)"]


def _tasks_with(store, **columns) -> tuple:
    """The demo snapshot with its first rows given the columns, one list value per row."""
    snapshot, _, tasks, vocab = _demo(store)
    rows = tasks.head(len(next(iter(columns.values())))).copy()
    for name, values in columns.items():
        rows[name] = values
    return snapshot, rows, vocab


@pytest.mark.oracle("standard")
def test_hard_constraints_are_the_p6_set_of_not_yet_started_work(store):
    """P6 Check Schedule (101248): the hard set is Mandatory Start, Start On, Mandatory Finish and
    Finish On, primary or secondary; a start constraint is ignored once the activity has started."""
    snapshot, rows, vocab = _tasks_with(
        store,
        task_code=["A", "B", "C", "D", "E", "F", "G"],
        cstr_type=["CS_MANDSTART", "CS_MSO", "", "CS_MANDFIN", "CS_MANDSTART", "CS_MSOA", "CS_MEO"],
        cstr_type2=["", "", "CS_MEO", "", "", "", ""],
        is_started=[False, False, False, False, True, False, True],
    )

    def asked(text):
        return kept(text, snapshot, tasks=rows, vocab=vocab)

    # A Mandatory Start, B Start On, C Finish On as secondary, D Mandatory Finish, G Finish On
    # (a finish constraint holds after the start); E is a started Mandatory Start, F is soft
    assert asked("hard constraints") == {"A", "B", "C", "D", "G"}
    assert asked("soft constraints") == {"F"}


@pytest.mark.oracle("standard")
def test_a_number_of_days_is_that_many_hours_of_the_activitys_own_calendar(store):
    """A day is the activity's own calendar day (hours_per_day), so 90 h of float is 9 days on a
    10 h calendar and 11.25 days on an 8 h one; 180 h of duration is 18 and 22.5 days."""
    snapshot, rows, vocab = _tasks_with(
        store,
        task_code=["TEN", "EIGHT"],
        hours_per_day=[10.0, 8.0],
        total_float_hr_cnt=[90.0, 90.0],
        target_drtn_hr_cnt=[180.0, 180.0],
        is_complete=[False, False],
    )

    def asked(text):
        return kept(text, snapshot, tasks=rows, vocab=vocab)

    assert rows["hours_per_day"].nunique() == 2
    assert asked("float < 10") == {"TEN"}  # 90 < 10 x 10 = 100, but 90 >= 10 x 8 = 80
    assert asked("durée supérieure à 20 jours") == {"EIGHT"}  # 180 > 20 x 8 = 160, but 180 <= 20 x 10 = 200


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("data_date", "this_week_monday"),
    [
        ("2026-10-21 08:00", "2026-10-19"),  # a Wednesday
        ("2026-10-25 17:00", "2026-10-19"),  # a Sunday: still the ISO week that began on the 19th
    ],
)
def test_a_week_is_the_iso_week_holding_the_data_date(data_date, this_week_monday):
    """clauses.py: "next week" is the 7 days after the Monday of the week holding the data date."""
    vocab = Vocabulary(wbs={}, words=frozenset(), data_date=pd.Timestamp(data_date))
    assert pd.Timestamp(this_week_monday).weekday() == 0
    got = read("starting next week", vocab)
    assert got.labels == ("Start 26/10/2026–01/11/2026",)
    next_week = Atom("date", ("start", pd.Timestamp("2026-10-26"), pd.Timestamp("2026-11-02")))
    assert got.clauses == (("Start 26/10/2026–01/11/2026", next_week),)
    this = read("starting this week", vocab)
    assert this.labels == ("Start 19/10/2026–25/10/2026",)


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("data_date", "text", "label", "start", "end"),
    [
        # clauses.py: "since" and "from" keep the named day itself, so the window opens on it
        ("2026-10-19", "finishing since 15/10/2026", "Finish from 15/10/2026", "2026-10-15", None),
        ("2026-10-19", "finishing from 15/10", "Finish from 15/10/2026", "2026-10-15", None),
        # a year written with two digits is 20yy
        ("2026-10-19", "finishing before 31/12/26", "Finish before 31/12/2026", None, "2026-12-31"),
        # no year: the date nearest the data date, a year before included (10 Jan 2027: 15 Dec 2026
        # is 26 days back, 15 Dec 2027 is 339 days ahead)
        ("2027-01-10", "finishing since 15/12", "Finish from 15/12/2026", "2026-12-15", None),
    ],
)
def test_a_date_with_since_a_short_year_or_no_year_is_read_as_the_calendar_says(data_date, text, label, start, end):
    vocab = Vocabulary(wbs={}, words=frozenset(), data_date=pd.Timestamp(data_date))
    low, high = (None if day is None else pd.Timestamp(day) for day in (start, end))
    got = read(text, vocab)
    assert got.clauses == ((label, Atom("date", ("finish", low, high))),)


def _nested_nodes() -> pd.DataFrame:
    """P with two children B and C, and a separate node Q; ``ancestors`` lists the node, then up."""
    return pd.DataFrame(
        {
            "wbs_id": ["P", "B", "C", "Q"],
            "wbs_code": ["P", "P.B", "P.C", "Q"],
            "parent": [None, "P", "P", None],
            "wbs_name": ["Parent", "Beta", "Gamma", "Other"],
            "ancestors": [["P"], ["B", "P"], ["C", "P"], ["Q"]],
        }
    )


@pytest.mark.oracle("standard")
def test_a_wbs_filter_keeps_the_whole_branch_below_the_node(store):
    """Asking for a node returns its activities and those of every node below it, not the node alone."""
    snapshot, rows, _ = _tasks_with(store, task_code=["t1", "t2", "t3"], wbs_id=["P", "B", "Q"])
    vocab = query.vocabulary(snapshot, _nested_nodes())
    asked = funnel("parent", snapshot, tasks=rows, nodes=_nested_nodes(), vocab=vocab)
    assert [step.label for step in asked.steps] == ["WBS: Parent"]
    assert asked.steps[0].left == 2  # t1 on P itself, t2 on its child B; t3 is on Q
    assert set(asked.rows["task_code"]) == {"t1", "t2"}


@pytest.mark.oracle("standard")
def test_a_word_of_four_letters_is_no_typo_of_a_longer_word_of_the_file():
    """text.py typo_word: a typo pass reads words of 5+ letters only. "valv" is one letter short of
    "valve" (ratio 2 x 4 / (4 + 5) = 0.889, above the 0.85 cut), still left out as unread."""
    vocab = Vocabulary(wbs={}, words=frozenset({"valve", "pumping"}), lexicon=LEXICON)
    for text in ("valv", "pump"):
        got = read(text, vocab)
        assert (got.clauses, got.guessed, got.unread) == ((), (), (text,)), text
    # 6 letters for 7: 2 x 6 / (6 + 7) = 0.923, offered as the word
    assert read("pumpin", vocab).guessed == ("pumpin",)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("grouped", "plain"),
    [
        ("duration > 1 000 h", "duration > 1000 h"),
        ("duration > 1\u00a0000 h", "duration > 1000 h"),
        ("duration > 1\u202f000 h", "duration > 1000 h"),
        ("duration > 12 000,5 h", "duration > 12000,5 h"),
        ("duration between 1 000 h and 2 000 h", "duration between 1000 h and 2000 h"),
    ],
)
def test_thousands_set_apart_by_a_space_are_one_number(grouped, plain):
    """SI Brochure 9th edition, 5.4.4: the digits of a number may be divided into groups of three by a space."""
    assert read(grouped, Vocabulary(wbs={})) == read(plain, Vocabulary(wbs={}))
    assert read(grouped, Vocabulary(wbs={})).unread == ()


@pytest.mark.oracle("property")
@pytest.mark.parametrize("between", [" - ", "-", "; ", " / ", ". ", " + ", " : ", "\n"])
def test_two_numbers_that_no_space_alone_separates_are_not_one(between):
    """SI Brochure 9th edition, 5.4.4: a space divides the groups. By hand: 5 is compared, 100 is left out."""
    got = read(f"duration > 5{between}100", Vocabulary(wbs={}))
    assert (got.clauses[0][1], got.unread) == (Atom("cmp", ("od", ">", 5.0, "d")), ("100",))


@pytest.mark.oracle("property")
def test_a_key_the_folder_does_not_know_is_named_and_the_groups_of_its_file_are_read(tmp_path):
    (tmp_path / "a.toml").write_text('version = 1\n[[group]]\nwords = ["slab", "dalle"]\n', encoding="utf-8")
    lexicon, errors = query.load_lexicon(tmp_path)
    assert lexicon == {"slab": ("dalle",), "dalle": ("slab",)}
    assert errors == ["a.toml: a key other than [[group]] and [[refuse]]"]


@pytest.mark.oracle("property")
def test_milestones_and_loe_are_two_values_of_the_activity_type():
    """grammar.FACETS: milestone and LOE are one facet. By hand: M is the milestone, L the level of effort."""
    tasks = [todo("M", task_type="TT_FinMile"), todo("L", task_type="TT_LOE"), todo("T")]
    assert kept("milestones and LOE", snap(tasks)) == {"M", "L"}
    assert kept("milestones and not LOE", snap(tasks)) == {"M"}


@pytest.mark.oracle("property")
def test_a_word_that_is_the_code_of_a_branch_and_the_name_of_another_is_two_readings():
    """ADR-0042: one reading per meaning. By hand: "eng" names the branch Eng and is the code of Engineering."""
    vocab = Vocabulary(wbs={"1": "ENG · Engineering", "2": "PRO · Eng"})
    nodes = pd.DataFrame({"wbs_id": ["1", "2"], "parent": [None, None]})
    slot = query.propose("eng", vocab, nodes).slots[0]
    assert [reading.label for reading in slot.readings] == ["WBS: Eng", "WBS: Engineering"]


@pytest.mark.oracle("property")
def test_a_value_named_by_the_word_and_one_described_by_it_are_two_readings():
    """The same for the values of one activity code: ENG, and PRO described "Eng"."""
    codes = {"1": ("Discipline", "ENG", "Engineering"), "2": ("Discipline", "PRO", "Eng")}
    slot = query.propose("eng", Vocabulary(wbs={}, codes=codes), pd.DataFrame(columns=["wbs_id", "parent"])).slots[0]
    assert [reading.label for reading in slot.readings] == ["Discipline: ENG", "Discipline: PRO"]


@pytest.mark.oracle("property")
def test_one_description_under_two_short_codes_is_one_reading_of_both():
    """By hand: MEC and MECH are both described "Mechanical": the word names one thing, the tasks of either."""
    codes = {"1": ("Discipline", "MEC", "Mechanical"), "2": ("Discipline", "MECH", "Mechanical")}
    nodes = pd.DataFrame(columns=["wbs_id", "parent"])
    slot = query.propose("mechanical", Vocabulary(wbs={}, codes=codes), nodes).slots[0]
    assert [reading.expr for reading in slot.readings] == [Or((Atom("code", "1"), Atom("code", "2")))]


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "text",
    [
        "99999999999999 december",
        "december 99999999999999",
        "float < 0 99999999999999 may",
        "finishing before december 9999",
        "finishing in december 9999",
        "finishing by 31/12/9999",
        "finishing after 31/12/9999",
    ],
)
def test_a_date_the_calendar_cannot_hold_is_left_unread(text):
    snapshot = snap([todo("A")])
    assert "Finish" not in " ".join(step.label for step in funnel(text, snapshot).steps)


@pytest.mark.oracle("property")
def test_the_last_date_read_is_the_end_of_november_9999():
    assert kept("finishing before 30/11/9999", snap([todo("A", early_end_date="2026-03-02 16:00")])) == {"A"}


@pytest.mark.oracle("property")
@pytest.mark.parametrize("data_date", ["2028-02-14", "2027-12-20"])
def test_29_february_without_a_year_is_the_one_near_the_data_date(data_date):
    """By hand: 2028 is a leap year, so the 29 February nearest either date is 29/02/2028."""
    vocab = Vocabulary(wbs={}, data_date=pd.Timestamp(data_date))
    for said in ("finishing before 29/02", "finishing after 29 february", "between 15/02 and 29/02"):
        assert read(said, vocab) == read(
            said.replace("29/02", "29/02/2028").replace("february", "february 2028"), vocab
        )
    assert read("finishing before 31/02", vocab).labels == ()


@pytest.mark.oracle("property")
def test_a_range_never_closes_on_a_29_february_before_its_start():
    """From January 2029 the nearest 29 February is 2028, before 15/02/2029: no range, the words named."""
    given = read("between 15/02 and 29/02", Vocabulary(wbs={}, data_date=pd.Timestamp("2029-01-10")))
    assert given.labels == () and given.unread


@pytest.mark.oracle("property")
def test_parentheses_nested_past_thirty_are_refused():
    assert read("(" * 30 + "critical", Vocabulary(wbs={})).unread == ()
    with pytest.raises(RecursionError):
        read("(" * 31 + "critical", Vocabulary(wbs={}))


@pytest.mark.oracle("property")
def test_a_table_or_a_column_the_folder_does_not_know_is_named_without_its_words(tmp_path):
    (tmp_path / "column.toml").write_text(
        '[[group]]\ncolumn = "PROJWBS.wbsname"\nwords = ["secret", "secrets"]\n'
        '[[refuse]]\ncolumn = "TASK.name"\nwords = ["secret", "secrets"]\n',
        encoding="utf-8",
    )
    (tmp_path / "table.toml").write_text('[[groups]]\nwords = ["secret", "secrets"]\n', encoding="utf-8")
    assert query.load_lexicon(tmp_path) == ({}, ["table.toml: a key other than [[group]] and [[refuse]]"])
    assert query.load_refusals(tmp_path) == (
        [],
        [
            "column.toml: group #1 names a column that gives no words",
            "column.toml: refuse #1 needs a column and two words or more",
        ],
    )


@pytest.mark.oracle("property")
def test_a_file_nested_too_deeply_is_named_and_never_fatal(tmp_path):
    (tmp_path / "deep.toml").write_text(f"x = {'[' * 5000}{']' * 5000}\n", encoding="utf-8")
    assert query.load_lexicon(tmp_path) == ({}, ["deep.toml: TOML too deeply nested"])
    assert query.load_variants(tmp_path) == {}
    assert query.load_refusals(tmp_path) == ([], [])
