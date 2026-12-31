"""xerscope's CPM against P6 Professional 23.12.1 on the held-out corpus (cpp-cpm-engine).

The strongest evidence this project has on progressed, constrained and resource-loaded
work: P6's own early/late dates and floats, read back from its database after F9, on
schedules frozen before P6 saw them (tests/reference/fetch_p6_heldout.py).

FLOORS records the share of values identical at the last measurement, per set: a change that lowers
one fails here. KNOWN_DIFFERENCES names the values that differ: a share does not see one value repaired while another
of the same set breaks.
"""

from __future__ import annotations

import functools
from pathlib import Path

import pandas as pd
import pytest
from conftest import P6_CORPUS_HINT, missing
from test_p6_corpus_score import _set_folder

pytestmark = pytest.mark.oracle("p6")

HELD_OUT = Path(__file__).parent / "reference" / "data" / "p6-heldout" / "validation" / "held-out"

FLOORS = {
    "H1": 1.000,
    "H2": 1.000,
    "H3": 1.000,
    "H4": 1.000,
    "H5": 1.000,
    "H6": 1.000,
    "H7": 1.000,
    "H8": 1.000,
    "H9": 1.000,
    "H10": 1.000,
    "H11": 1.000,
    "H12": 1.000,
    "H13": 1.000,
    "H14": 1.000,
    "H15": 1.000,
    "H16": 1.000,
    "H17": 1.000,
    "H18": 1.000,
    "H19": 1.000,
    "H20": 1.000,
    "H21": 1.000,
    "H22": 1.000,
    "H23": 1.000,
    "H24": 1.000,
    "H25": 1.000,
    "H26": 1.000,
    "H27": 1.000,
    "H28": 1.000,
    "H29": 1.000,
    "H30": 1.000,
}

DATES = ["early_start", "early_finish", "late_start", "late_finish"]

# Every value of the 30 sets that differs from P6's, as (set, case, activity code, field): none. An
# addition needs the evidence CONTRIBUTING.md asks of a moved value.
KNOWN_DIFFERENCES: frozenset[tuple[str, str, str, str]] = frozenset()


@pytest.fixture(scope="module")
def corpus():
    if not HELD_OUT.is_dir():
        missing("p6-corpus", P6_CORPUS_HINT)
    return HELD_OUT


@functools.cache
def _score(name: str) -> pd.DataFrame:
    from xerscope.crosscheck import p6_heldout_score

    return p6_heldout_score(HELD_OUT / name)


@pytest.mark.usefixtures("corpus")
@pytest.mark.parametrize("name", list(FLOORS))
def test_share_of_values_identical_to_p6_never_drops(name):
    d = _score(name)
    errors = d[d["field"] == "error"]
    assert errors.empty, errors[["case", "xerscope"]].to_string()
    without_value = d["xerscope"].isna().groupby([d["case"], d["task_code"]]).all()
    assert not without_value.any(), list(without_value[without_value].index)
    rate = d["agree"].mean()
    assert rate >= FLOORS[name] - 1e-9, f"{name}: {rate:.4f} < floor {FLOORS[name]}"


def _differences(name: str) -> set[tuple[str, str, str, str]]:
    """The (set, case, activity code, field) of a set whose value differs from P6's."""
    score = _score(name)
    differing = score[~score["agree"].astype(bool)]
    return {(name, row.case, row.task_code, row.field) for row in differing.itertuples()}


def _unlisted_and_agreeing_again(found: set, listed: set) -> tuple[list, list]:
    """What differs without being listed, and what is listed and agrees."""
    return sorted(found - listed), sorted(listed - found)


@pytest.mark.usefixtures("corpus")
@pytest.mark.parametrize("name", list(FLOORS))
def test_the_values_that_differ_from_p6_are_the_named_ones(name):
    listed = {key for key in KNOWN_DIFFERENCES if key[0] == name}
    unlisted, agreeing = _unlisted_and_agreeing_again(_differences(name), listed)
    assert not unlisted, f"now differs from P6: {unlisted}"
    assert not agreeing, f"agrees with P6 again, remove it: {agreeing}"


def test_a_value_repaired_while_another_breaks_is_seen():
    """The same count of differences, one key exchanged: both sides are reported."""
    listed = {("H1", "H1-01", "A1000", "early_start")}
    found = {("H1", "H1-01", "A1000", "early_finish")}
    assert _unlisted_and_agreeing_again(found, listed) == (sorted(found), sorted(listed))


def test_every_listed_difference_names_a_scored_set_and_field():
    fields = {*DATES, "total_float_hr", "free_float_hr"}
    assert {key[0] for key in KNOWN_DIFFERENCES} <= set(FLOORS)
    assert {key[3] for key in KNOWN_DIFFERENCES} <= fields


@pytest.mark.parametrize(
    "value, other, expected",
    [
        (-33.5, -31.5, False),  # P6 and xerscope two hours apart (H10-07)
        (8.0, 16.0, False),
        (1.0, 1.02, False),
        (1.0, 1.005, True),  # within the two decimals float hours are kept to
        (5.0, 5.0, True),
        (None, 1.0, False),
        (1.0, None, False),
        (float("nan"), float("nan"), False),
        (pd.Timestamp("2026-09-09 13:30"), pd.Timestamp("2026-09-09 15:30"), False),
        (pd.Timestamp("2026-09-09 13:30"), pd.Timestamp("2026-09-09 13:31"), False),
        (pd.Timestamp("2026-09-09 13:30"), pd.Timestamp("2026-09-09 13:30"), True),
    ],
)
def test_a_value_is_the_same_only_to_the_instant_or_within_a_hundredth(value, other, expected):
    """verify.mpxj_cpm.same_value, from its docstring: both present, timestamps to the instant, numbers
    within 0.01. Every share of identical values above is built on it: a comparison that said yes to
    values hours apart would let any floor pass."""
    from xerscope.verify.mpxj_cpm import same_value

    assert same_value(value, other) is expected


def test_a_value_moved_apart_is_scored_as_disagreeing(tmp_path):
    """In the score of a set, a total float row agrees exactly when P6's and xerscope's hours are within 0.01
    of each other, and a date row when the instants are equal (written here, not read from the comparison).
    The set is the hand one of tests/test_p6_corpus_score.py with B's late finish and total float, as "P6"
    gives them, moved by 2 h, so the check is not vacuous.
    """
    set_folder = _set_folder(tmp_path)
    results = pd.read_csv(set_folder / "p6-results.csv")
    results.loc[results["task_code"] == "B", ["late_finish", "total_float_hr"]] = ["2026-03-04 10:00", 2]
    results.to_csv(set_folder / "p6-results.csv", index=False)

    from xerscope.crosscheck import p6_heldout_score

    d = p6_heldout_score(set_folder)
    floats = d[d["field"] == "total_float_hr"]
    apart = (floats["p6"].astype(float) - floats["xerscope"].astype(float)).abs() >= 0.01
    assert apart.sum() == 1
    assert (floats["agree"] == ~apart).all(), floats[floats["agree"] == apart][["case", "p6", "xerscope"]]
    dates = d[d["field"].isin(["late_start", "late_finish"])]
    differ = pd.to_datetime(dates["p6"]) != pd.to_datetime(dates["xerscope"])
    assert differ.sum() == 1
    assert (dates["agree"] == ~differ).all(), dates[dates["agree"] == differ][["case", "p6", "xerscope"]]


def _p6_results(set_dir: Path) -> pd.DataFrame:
    res = pd.read_csv(set_dir / "p6-results.csv")
    for c in DATES:
        res[c] = pd.to_datetime(res[c])
    return res


def _float_type_p6_held(set_dir: Path, case: str) -> str | None:
    """The float type the corpus recorded P6 as holding for a case, None when it recorded none."""
    import json

    from xerscope.verify.p6_corpus import float_type_p6_held

    record = set_dir / "p6-imported" / f"{case}.json"
    return float_type_p6_held(json.loads(record.read_text(encoding="utf-8"))) if record.exists() else None


def test_float_type_codes_read_as_p6_does(corpus):
    """Which float P6 reports under each ``sched_float_type`` code, measured on P6's own
    dates (nothing of xerscope's CPM is involved), on the resource-dependent work of
    H8-H30, the only place start float and finish float differ. ``FT_FF`` is the finish
    float, ``FT_SS`` (the code the Schedule Options dialog writes for "Start Float") the
    start float, ``FT_Min`` the smaller; the engine's FLOAT_TYPE table must say the same.
    ``FT_Start``, an imported code P6 keeps, comes out as the finish float most of the time
    but not always: the engine reads it, and ``FT_Total``, as a start float run to the late
    finish less the span, which leaves the finish float except on work stretched to its
    start bound (tests/test_cpm_resource_start_float.py)."""
    from xerscope.analysis.schedule.cpm import FLOAT_TYPE, CalendarAxes, axis_date_range
    from xerscope.xer import load_snapshot

    hits: dict[str, dict[str, int]] = {}
    for i in range(8, 31):
        set_dir = corpus / f"H{i}"
        for case, g in _p6_results(set_dir).groupby("case"):
            snap = load_snapshot(set_dir / "cases" / f"{case}.xer")
            code = _float_type_p6_held(set_dir, case) or (snap.options.get("sched") or {}).get("sched_float_type")
            code = code or "FT_FF"
            axes = CalendarAxes(snap, *axis_date_range(snap))
            t = snap.activities.drop_duplicates("task_code").set_index("task_code")
            for r in g.itertuples():
                if r.task_code not in t.index or r.status == "TK_Complete":
                    continue
                if t.at[r.task_code, "task_type"] != "TT_Rsrc":
                    continue
                ax = axes.of(t.at[r.task_code, "clndr_id"])
                fin = ax.between(r.early_finish, r.late_finish) / 60
                st = ax.between(r.early_start, r.late_start) / 60
                h = hits.setdefault(code, {"n": 0, "finish": 0, "start": 0, "min": 0})
                h["n"] += 1
                for name, v in (("finish", fin), ("start", st), ("min", min(fin, st))):
                    h[name] += abs(v - float(r.total_float_hr)) < 0.01
    share = {code: {k: v / h["n"] for k, v in h.items() if k != "n"} for code, h in hits.items()}
    assert share["FT_FF"]["finish"] == 1.0, share["FT_FF"]
    assert share["FT_SS"]["start"] == 1.0, share["FT_SS"]
    assert share["FT_Min"]["min"] >= 0.966 and share["FT_Min"]["min"] == max(share["FT_Min"].values()), share["FT_Min"]
    assert share["FT_Start"]["finish"] == max(share["FT_Start"].values()), share["FT_Start"]
    table = {"FT_FF": "finish", "FT_SS": "start", "FT_Min": "min", "FT_Start": "start", "FT_Total": "start"}
    assert table == FLOAT_TYPE


@pytest.mark.usefixtures("corpus")
def test_total_float_agrees_wherever_the_four_dates_do():
    """An activity whose early and late dates are P6's has P6's total float too, under every
    float-type code. The float-type reading is then the only thing between the dates and the
    float, and it must be right."""
    d = pd.concat([_score(f"H{i}") for i in range(1, 31)], ignore_index=True)
    d = d[d["field"] != "error"]
    w = d.pivot_table(index=["set", "case", "task_code", "options"], columns="field", values="agree", aggfunc="first")
    w = w.reset_index()
    w = w[w[DATES].all(axis=1)]
    assert len(w) > 2000
    bad = w[~w["total_float_hr"].astype(bool)]
    assert bad.empty, bad[["set", "case", "task_code", "options"]].to_string(index=False)


# One corpus activity per rule the engine took from P6 against MPXJ or its own earlier
# reading: the value named must be P6's. The ratchet above
# would absorb a regression on one activity; this names it.
PINNED = {
    # H1-08 A1170: the project end is the latest early finish; H3-08 A1290, H4-04 A1260: the Must Finish By
    "an activity with SS or SF successors only ends by the project end (Must Finish By, else latest early finish)": [
        ("H1", "H1-08", "A1170", "late_start"),
        ("H3", "H3-08", "A1290", "late_start"),
        ("H4", "H4-04", "A1260", "late_start"),
    ],
    "resource-dependent work: a finish floor moves it by its start": [
        ("H29", "H29-04", "A1570", "early_start"),
        ("H28", "H28-09", "A1220", "early_start"),
    ],
    "the project's late finish caps a pinned date": [
        ("H12", "H12-09", "A1330", "late_start"),
        ("H28", "H28-12", "A1200", "late_start"),
        ("H23", "H23-04", "A1240", "late_start"),
        ("H12", "H12-09", "A1200", "late_start"),
    ],
    "resource-dependent work: a start bound the late start already meets binds nothing": [
        ("H12", "H12-11", "A1160", "late_finish")
    ],
    "resource-dependent work: several assignments under a bound run back from one late finish": [
        ("H9", "H9-08", "A1050", "late_start"),
        ("H24", "H24-09", "A1260", "late_start"),
    ],
    "resource-dependent work: a lagged assignment with no work lands its lag after the bound": [
        ("H24", "H24-12", "A1180", "late_finish"),
        ("H25", "H25-02", "A1460", "late_start"),
    ],
    "resource-dependent work under a start constraint: pinned on the span of its early placement": [
        ("H29", "H29-05", "A1710", "late_start"),
        ("H16", "H16-04", "A1320", "late_finish"),
        ("H24", "H24-10", "A1130", "total_float_hr"),
        ("H10", "H10-07", "A1290", "late_start"),
    ],
    "As Late As Possible task slid to a start bound: it starts on an opening": [
        ("H6", "H6-07", "A1010", "early_start")
    ],
    "As Late As Possible resource-dependent work: slid back, off-hours start moved on": [
        ("H23", "H23-05", "A1060", "early_start"),
        ("H28", "H28-12", "A1080", "early_start"),
    ],
    "As Late As Possible resource-dependent work: stretched to its start bound": [
        ("H28", "H28-09", "A1580", "early_start"),
        ("H27", "H27-04", "A1220", "early_start"),
        ("H28", "H28-03", "A1450", "early_start"),
    ],
    "As Late As Possible resource work stretched to its start bound: start float from the bound under FT_Start": [
        ("H27", "H27-04", "A1220", "total_float_hr"),
        ("H29", "H29-03", "A1470", "total_float_hr"),
        ("H29", "H29-04", "A1440", "total_float_hr"),
        ("H29", "H29-05", "A1560", "total_float_hr"),
    ],
    "that start float takes back the span the work had before the slide, not its stored duration": [
        ("H30", "H30-05", "A1550", "total_float_hr")
    ],
    "the same under FT_Total": [
        ("H30", "H30-06", "A1450", "total_float_hr"),
        ("H30", "H30-07", "A1580", "total_float_hr"),
    ],
    "As Late As Possible resource-dependent work: a slide that keeps the finish still starts it later": [
        ("H29", "H29-12", "A1150", "early_start")
    ],
    "As Late As Possible resource-dependent work: no slide without working time before the bound": [
        ("H18", "H18-08", "A1120", "early_start")
    ],
    "As Late As Possible work holds no free float": [("H23", "H23-02", "A1220", "free_float_hr")],
    "resource-dependent work: a finish bound gives the start at the activity calendar's next opening": [
        ("H14", "H14-11", "A1320", "early_start"),
        ("H10", "H10-04", "A1040", "early_start"),
    ],
    "resource-dependent work: the finish a bound set prints at the bound": [("H16", "H16-12", "A1210", "early_finish")],
    "resource-dependent work: a bound no later than the start sets nothing": [
        ("H26", "H26-09", "A1190", "early_finish")
    ],
    "resource-dependent work: an assignment with no work but a lag, beside work, bounds the start": [
        ("H28", "H28-05", "A1470", "early_start")
    ],
    "resource-dependent work: the work starts where its resource first works": [
        ("H24", "H24-03", "A1150", "early_start"),
        ("H24", "H24-10", "A1160", "early_finish"),
    ],
    "resource-dependent work under an expected finish: the second placement is the early start": [
        ("H23", "H23-12", "A1230", "early_start")
    ],
    # the shapes of P6_SETTLED (verify/mpxj_cpm.py) where MPXJ's value is another than P6's
    "FF lag from a finished activity expires from the actual dates": [("H1", "H1-02", "A1030", "early_start")],
    "SS from a finished activity into started work": [("H13", "H13-03", "A1070", "early_start")],
    "lead from started work: its two ends": [
        ("H1", "H1-08", "A1200", "early_finish"),
        ("H1", "H1-08", "A1190", "late_finish"),
    ],
    "free float with a lead to a successor": [("H1", "H1-10", "A1110", "free_float_hr")],
    "free float under a Mandatory Start": [("H19", "H19-02", "A1170", "free_float_hr")],
    "a date written on a period edge, another calendar working past it": [("H2", "H2-11", "A1070", "early_start")],
    "SF from a started predecessor applies": [("H1", "H1-08", "A1240", "early_start")],
    "expected finish before the early start: remaining 0": [("H1", "H1-02", "A1170", "early_finish")],
    "expected finish with an FF predecessor, later than its bound": [("H4", "H4-10", "A1040", "early_finish")],
    "FF bound later than the expected finish wins, remaining kept": [("H24", "H24-07", "A1210", "early_start")],
    "expected finish behind an FF or SF bound: sized from it before the bound moves the work": [
        ("H28", "H28-12", "A1230", "early_finish"),
        ("H28", "H28-12", "A1230", "late_start"),
        ("H28", "H28-12", "A1230", "total_float_hr"),
        # under way under Progress Override no FS predecessor is in force: the remaining duration stays
        ("H18", "H18-11", "A1130", "early_finish"),
    ],
    "Mandatory Finish before the data date: early dates at the data date, late pinned": [
        ("H3", "H3-04", "A1100", "early_start"),
        ("H3", "H3-04", "A1100", "late_finish"),
    ],
    "Mandatory Start before the data date: early start at the data date": [("H2", "H2-06", "A1130", "early_start")],
    "Mandatory Start pins the early start over later logic": [("H2", "H2-07", "A1120", "early_start")],
    "expected finish earlier than the Mandatory Finish: late finish = lesser of successors' bound and date": [
        ("H22", "H22-06", "A1120", "late_finish"),
        ("H23", "H23-03", "A1210", "late_finish"),
        ("H23", "H23-07", "A1110", "late_finish"),
        ("H29", "H29-02", "A1160", "late_finish"),
        ("H29", "H29-05", "A1110", "late_finish"),
        ("H29", "H29-11", "A1230", "late_finish"),
        ("H29", "H29-12", "A1240", "late_finish"),
    ],
    "finish milestone, expected finish up to the Mandatory Finish: late finish = lesser of bound and date": [
        ("H23", "H23-07", "A1250", "late_finish"),
        ("H24", "H24-08", "A1170", "late_finish"),
        ("H28", "H28-11", "A1330", "late_finish"),
        ("H27", "H27-09", "A1460", "late_finish"),
        ("H29", "H29-05", "A1300", "late_finish"),
    ],
    "unstarted work under a primary mandatory constraint has no free float": [
        ("H25", "H25-11", "A1110", "free_float_hr"),
        ("H26", "H26-12", "A1130", "free_float_hr"),
        ("H28", "H28-01", "A1170", "free_float_hr"),
    ],
    "an expected finish in force leaves no free float, even when it does not set the duration": [
        ("H12", "H12-06", "A1210", "free_float_hr"),
        ("H16", "H16-06", "A1020", "free_float_hr"),
    ],
    "work under way under a mandatory date takes the late dates of the network": [
        ("H3", "H3-02", "A1050", "late_finish"),
        ("H8", "H8-06", "A1010", "late_finish"),
        ("H14", "H14-02", "A1130", "late_finish"),
    ],
    "an expected finish drops the early side of a Finish On or After on work not started": [
        ("H24", "H24-08", "A1100", "early_finish"),
    ],
    "an expected finish in force lifts the Mandatory Finish pin even when an FF or SF bound overtakes it": [
        ("H23", "H23-10", "A1070", "early_finish"),
        ("H25", "H25-02", "A1240", "early_finish"),
        ("H27", "H27-08", "A1150", "early_finish"),
    ],
    "FS lag to a finished successor passes back in full": [("H1", "H1-08", "A1020", "late_finish")],
    "SS lag to a finished successor passes back unexpired only": [("H6", "H6-07", "A1030", "late_start")],
    "lag between two finished activities does not pass back in full": [("H1", "H1-08", "A1050", "late_finish")],
    "progress override: FS into a started successor binds no late date": [("H5", "H5-06", "A1030", "late_finish")],
    "progress override: FF into a started successor still binds": [("H3", "H3-03", "A1030", "late_finish")],
    "progress override: free float of started work runs past finished successors": [
        ("H2", "H2-05", "A1030", "free_float_hr")
    ],
    "progress override: free float of started work runs past its SS links": [("H2", "H2-04", "A1110", "free_float_hr")],
    "late start from an SS bound is written at the bound's instant": [("H3", "H3-02", "A1240", "late_start")],
    "a finish constraint on a start milestone is ignored": [("H6", "H6-03", "A1130", "late_finish")],
    "progress override: an external early start still binds work under way": [
        ("H8", "H8-08", "A1020", "early_start"),
        ("H10", "H10-12", "A1130", "early_start"),
        ("H15", "H15-09", "A1110", "early_start"),
    ],
    "suspended work resumes on its resume date": [("H8", "H8-07", "A1020", "early_start")],
    "suspended time is not elapsed SS / SF lag": [
        ("H13", "H13-03", "A1200", "early_start"),
        ("H13", "H13-10", "A1280", "early_start"),
        ("H27", "H27-07", "A1240", "early_start"),
        # SS +24 h on the 24-hour calendar, 10 h elapsed: the data date, 11 Aug 08:00, + 14 h
        ("H26", "H26-09", "A1220", "early_start"),
    ],
    # H13-03 A1130 SS +40 h, late start = its successor's; H13-10 A1200 SS +40 h, 24 h before its successor's
    "backward pass: suspended time counts as elapsed SS lag": [
        ("H13", "H13-03", "A1130", "late_start"),
        ("H13", "H13-03", "A1130", "late_finish"),
        ("H13", "H13-10", "A1200", "late_start"),
        ("H13", "H13-10", "A1200", "late_finish"),
    ],
    "an SF ignores the start-to-start lag option, and a later bound off the calendar beats the expected finish": [
        ("H24", "H24-01", "A1170", "early_start"),
        ("H24", "H24-01", "A1170", "early_finish"),
        ("H24", "H24-01", "A1170", "late_finish"),
        ("H24", "H24-01", "A1110", "total_float_hr"),
    ],
    "lag from Actual Start, an SS link between two finished activities carries no date": [
        ("H17", "H17-05", "A1210", "early_start"),
        ("H6", "H6-07", "A1030", "free_float_hr"),
    ],
    "as late as possible: an SS bound is carried the span of the early placement": [
        ("H28", "H28-06", "A1230", "early_start"),
        ("H30", "H30-02", "A1520", "early_start"),
    ],
    "multiple float paths: as late as possible work off the paths has no free float": [
        ("H28", "H28-10", "A1140", "free_float_hr"),
        ("H29", "H29-02", "A1180", "free_float_hr"),
        ("H30", "H30-03", "A1360", "free_float_hr"),
        ("H30", "H30-04", "A1570", "free_float_hr"),
    ],
    "open ends critical, retained logic: finished work without successor is an open end": [
        ("H26", "H26-09", "A1200", "late_finish"),
        ("H26", "H26-09", "A1200", "total_float_hr"),
    ],
    "LOE, an FS successor under way counts from its actual start": [
        ("H23", "H23-04", "A1350", "late_finish"),
        ("H23", "H23-04", "A1350", "early_finish"),
        ("H14", "H14-01", "A1310", "late_finish"),
    ],
    "LOE under progress override, a predecessor under way gives no late start": [
        ("H15", "H15-02", "A1370", "late_start"),
        ("H14", "H14-09", "A1320", "late_start"),
    ],
    "LOE behind a finished start milestone, retained logic: the late date it passes back": [
        ("H10", "H10-09", "A1150", "late_start"),
        ("H8", "H8-02", "A1250", "late_start"),
    ],
    "LOE under way, smallest float under progress override: the finish float": [
        ("H22", "H22-10", "A1180", "total_float_hr"),
        ("H29", "H29-02", "A1370", "total_float_hr"),
    ],
    "a lead out of work under way lays nothing": [
        ("H5", "H5-07", "A1140", "early_start"),
        ("H24", "H24-05", "A1150", "early_start"),
        ("H24", "H24-05", "A1440", "early_start"),
    ],
    "LOE late dates from its links' late dates": [
        ("H8", "H8-01", "A1160", "late_finish"),
        ("H8", "H8-01", "A1160", "total_float_hr"),
        ("H10", "H10-11", "A1210", "late_start"),
    ],
    "SS lag from Actual Start: a finished predecessor's actual start, not its carry": [
        ("H6", "H6-07", "A1190", "early_start")
    ],
    "progress override: an FF predecessor still bounds the finish of started work": [
        ("H1", "H1-11", "A1040", "early_finish")
    ],
    "progress override: an SS from a started predecessor is measured from the data date": [
        ("H17", "H17-10", "A1270", "early_start")
    ],
    "resource dependent: the bound is taken on the activity calendar, the resource runs from there": [
        ("H8", "H8-03", "A1240", "early_start"),
        ("H8", "H8-03", "A1240", "early_finish"),
    ],
    "resource dependent: a finish bound is met from the activity's start, not tight": [
        ("H10", "H10-02", "A1360", "early_finish")
    ],
    "resource dependent: the expected finish measures the remaining work on the resource calendar": [
        ("H26", "H26-11", "A1090", "early_finish")
    ],
    "resource dependent: an expected finish before the start keeps the remaining duration": [
        ("H14", "H14-05", "A1040", "early_finish")
    ],
    "resource dependent: late bounds on the activity calendar first, the resource back from them": [
        ("H10", "H10-04", "A1220", "late_finish"),
        ("H10", "H10-04", "A1220", "late_start"),
        ("H8", "H8-11", "A1040", "late_finish"),
        ("H9", "H9-08", "A1230", "late_finish"),
    ],
    "resource dependent: the Mandatory Finish caps the late finish under an earlier expected finish": [
        ("H25", "H25-05", "A1150", "late_finish"),
        ("H25", "H25-05", "A1150", "early_finish"),
    ],
    "open ends critical: never past the Must Finish By": [
        ("H25", "H25-05", "A1380", "late_finish"),
        ("H25", "H25-05", "A1410", "late_finish"),
    ],
    "open ends critical: a successor that binds nothing still makes the activity not open-ended": [
        ("H27", "H27-04", "A1390", "late_finish")
    ],
    "as late as possible moves the remaining work of started activities": [
        ("H27", "H27-05", "A1170", "early_start"),
        ("H27", "H27-05", "A1170", "early_finish"),
    ],
    "no free float where the expected finish applies": [
        ("H1", "H1-08", "A1090", "free_float_hr"),
        ("H5", "H5-01", "A1120", "free_float_hr"),
    ],
    "a second constraint tighter than the mandatory date still holds": [("H23", "H23-08", "A1220", "late_finish")],
    "LOE: a start-type link from a started predecessor is measured from the data date": [
        ("H10", "H10-01", "A1300", "early_start"),
        ("H12", "H12-08", "A1290", "early_start"),
    ],
    "LOE: the late start never passes the late finish": [("H10", "H10-01", "A1300", "late_start")],
    "LOE: a finished predecessor's passed-back late date holds the late start of an SS link": [
        ("H8", "H8-07", "A1230", "late_start"),
        ("H12", "H12-12", "A1330", "late_start"),
        ("H26", "H26-11", "A1220", "late_start"),
        ("H8", "H8-02", "A1240", "late_start"),
    ],
    "LOE: a finished task's actual finish holds the late start of an FS link": [
        ("H14", "H14-07", "A1170", "late_start"),
        ("H18", "H18-09", "A1340", "late_start"),
        ("H25", "H25-01", "A1380", "late_start"),
        ("H9", "H9-04", "A1390", "late_start"),
    ],
    "a mandatory date in the second slot pins nothing: early dates from the logic, late dates capped": [
        ("H28", "H28-07", "A1210", "early_finish"),
        ("H28", "H28-07", "A1210", "late_finish"),
        ("H29", "H29-12", "A1110", "early_start"),
        ("H29", "H29-12", "A1110", "late_finish"),
        ("H27", "H27-11", "A1060", "early_finish"),
        ("H27", "H27-11", "A1060", "late_finish"),
        ("H27", "H27-08", "A1250", "early_start"),
        ("H27", "H27-08", "A1250", "late_start"),
        ("H29", "H29-01", "A1300", "early_start"),
    ],
    "the second constraint bounds on top of a primary Mandatory Start: later early dates, earlier late dates": [
        ("H26", "H26-08", "A1280", "early_start"),
        ("H26", "H26-08", "A1280", "late_finish"),
        ("H23", "H23-02", "A1230", "early_start"),
        ("H23", "H23-02", "A1230", "late_start"),
        ("H24", "H24-05", "A1350", "early_start"),
        ("H24", "H24-05", "A1350", "late_start"),
        ("H24", "H24-04", "A1210", "early_start"),
    ],
    "work under way: a Mandatory Finish in the second slot caps no late date": [
        ("H28", "H28-03", "A1410", "late_finish"),
        ("H28", "H28-04", "A1510", "late_finish"),
    ],
    "resource dependent under a Mandatory Finish: the assignments run on from the pinned start": [
        ("H28", "H28-04", "A1100", "early_start"),
        ("H28", "H28-04", "A1100", "early_finish"),
        ("H23", "H23-04", "A1220", "early_finish"),
        ("H23", "H23-05", "A1240", "early_finish"),
        ("H28", "H28-04", "A1170", "early_finish"),
    ],
    "resource dependent: an assignment without units per hour lasts its own window": [
        ("H25", "H25-09", "A1480", "early_finish"),
        ("H25", "H25-03", "A1320", "early_finish"),
        ("H25", "H25-01", "A1460", "early_finish"),
    ],
    "resource dependent: a late start from an SS bound is written at the bound's instant": [
        ("H26", "H26-04", "A1440", "late_start")
    ],
}


@pytest.mark.usefixtures("corpus")
@pytest.mark.parametrize("rule", list(PINNED))
def test_rule_reproduces_p6_on_its_corpus_witness(rule):
    for set_name, case, code, field in PINNED[rule]:
        d = _score(set_name)
        row = d[(d["case"] == case) & (d["task_code"] == code) & (d["field"] == field)]
        assert len(row) == 1, (case, code, field)
        r = row.iloc[0]
        assert r["agree"], f"{rule}: {case} {code} {field}: P6 {r['p6']}, xerscope {r['xerscope']}"


@pytest.mark.parametrize(
    "set_name, case, p6_finish",
    [("H28", "H28-03", "2027-01-18 14:30"), ("H10", "H10-10", "2026-07-21 15:30"),
     ("H16", "H16-10", "2026-09-07 15:30"), ("H24", "H24-12", "2026-08-29 12:00"),
     ("H25", "H25-06", "2026-07-22 17:00")],
)  # fmt: skip
def test_the_recalculated_finish_is_p6s_last_early_finish(corpus, set_name, case, p6_finish):
    """Corpus witness: As Late As Possible or resource-dependent work ends after the finish the backward pass
    runs from. P6's import laid over the case."""
    from xerscope.analysis.schedule.cpm import schedule
    from xerscope.verify.p6_corpus import _apply_p6_import
    from xerscope.xer import build_snapshot, read_xer

    set_dir = corpus / set_name
    results = _p6_results(set_dir)
    assert results[results["case"] == case]["early_finish"].max() == pd.Timestamp(p6_finish)
    raw = read_xer(set_dir / "cases" / f"{case}.xer")
    _apply_p6_import(raw, set_dir / "p6-imported" / f"{case}.json")
    assert schedule(build_snapshot(raw)).finish == pd.Timestamp(p6_finish)


@pytest.mark.parametrize(
    "set_name, case, last_activity, p6_finish",
    [("H4", "H4-12", "A1290", "2026-08-04 10:00"), ("H2", "H2-04", "A1090", "2026-08-24 17:30")],
)
def test_critical_path_test_writes_the_project_finish_of_p6(corpus, set_name, case, last_activity, p6_finish):
    """Corpus witness: the last activity has a start-to-start successor only, so the test reads an earlier
    finish; its note writes P6's last early finish too. Expected values: p6-results.csv, checked here."""
    from xerscope.analysis.schedule.cpm import critical_path_test
    from xerscope.verify.p6_corpus import _apply_p6_import
    from xerscope.xer import build_snapshot, read_xer

    set_dir = corpus / set_name
    results = _p6_results(set_dir)
    p6_early_finish = results[results["case"] == case].set_index("task_code")["early_finish"]
    assert p6_early_finish[last_activity] == p6_early_finish.max() == pd.Timestamp(p6_finish)

    raw = read_xer(set_dir / "cases" / f"{case}.xer")
    _apply_p6_import(raw, set_dir / "p6-imported" / f"{case}.json")
    note = critical_path_test(build_snapshot(raw), 600).note
    assert f"P6's project finish is {p6_finish[:10]}" in note, note


@pytest.mark.parametrize(
    "set_name, case, last_activity, p6_finish",
    [("H27", "H27-05", "A1360", "2027-03-12 17:00"), ("H28", "H28-02", "A1180", "2026-10-02 17:00")],
)
def test_critical_path_test_starts_from_the_last_early_finish_of_p6(corpus, set_name, case, last_activity, p6_finish):
    """Corpus witness: the finish the critical path test reads before its delay is P6's last early finish.

    In both cases P6 finishes last on an activity whose only successor is a WBS summary (A1360 FS A1320, A1180
    FS A1160). Expected values: p6-results.csv, checked here; the note of the test gives the day. P6's import is
    laid over the case because P6 sized the resource-dependent work. P6 has no critical path test: its dates say
    where the schedule finishes, nothing about the verdict."""
    from xerscope.analysis.schedule.cpm import critical_path_test
    from xerscope.verify.p6_corpus import _apply_p6_import
    from xerscope.xer import build_snapshot, read_xer

    set_dir = corpus / set_name
    results = _p6_results(set_dir)
    p6_early_finish = results[results["case"] == case].set_index("task_code")["early_finish"]
    assert p6_early_finish[last_activity] == p6_early_finish.max() == pd.Timestamp(p6_finish)

    raw = read_xer(set_dir / "cases" / f"{case}.xer")
    _apply_p6_import(raw, set_dir / "p6-imported" / f"{case}.json")
    note = critical_path_test(build_snapshot(raw), 600).note
    assert f"{p6_finish[:10]} -> " in note, note
