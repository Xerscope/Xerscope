"""The calculation shown next to each check must restate the result, never contradict it."""

import re
import typing
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from xerscope.analysis import AnalysisContext, Baseline, builtin_standards, run_metric, run_standard
from xerscope.analysis.quality.explain import explain, fmt_value, noun, settings_lines
from xerscope.analysis.quality.rules import RULES, is_read
from xerscope.analysis.quality.standards import Metric, loads_standard, template_text
from xerscope.analysis.readings import READINGS


@pytest.fixture(scope="module")
def results(store):
    bl = Baseline.from_snapshot(store.first)
    out = []
    for std in builtin_standards().values():
        out += run_standard(std, AnalysisContext(store.latest, store, bl))
    return out


def test_formula_restates_the_numbers(results):
    for r in results:
        e = explain(r)
        if r.metric.unit in ("%", "ratio") and r.numerator is not None and r.denominator:
            assert f"{r.numerator} " in e.formula and f"/ {r.denominator} " in e.formula, (r.metric.id, e.formula)
            assert e.formula.endswith(fmt_value(r.value, r.metric.unit, r.metric)), (r.metric.id, e.formula)
        if r.metric.unit == "count" and r.status in ("pass", "fail"):
            assert e.formula.startswith(f"{r.numerator or 0} "), (r.metric.id, e.formula)


def test_verdict_follows_status(results):
    for r in results:
        v = explain(r).verdict
        if r.metric.unit == "pass/fail" and r.status in ("pass", "fail"):
            # explain/arithmetic.py verdict_text: a pass/fail metric reads exactly "Passed." or "Failed."
            assert v == {"pass": "Passed.", "fail": "Failed."}[r.status], (r.metric.id, r.status, v)
            continue
        expected = {
            "pass": "meets the target",
            "fail": "misses the target",
            "info": "no pass/fail target",
            "n/a": "Not applicable",
            "error": "error",
        }[r.status]
        assert expected in v, (r.metric.id, r.status, v)


@pytest.mark.oracle("characterization")
def test_a_failing_pass_fail_metric_reads_failed(results):
    """The demo series passes every pass/fail check it runs, so the failing side is built from one: the
    same result with status "fail" must read "Failed.", and with status "pass" "Passed."."""
    passing = next(r for r in results if r.metric.unit == "pass/fail" and r.status == "pass")
    assert explain(replace(passing, status="fail")).verdict == "Failed."
    assert explain(replace(passing, status="pass")).verdict == "Passed."


def test_parameters_show_standard_and_defaults(results, store):
    late = next(r for r in results if r.metric.id == "P6-12")
    assert explain(late).parameters == []  # the P6 checks are explicit functions: nothing to set
    assert any("milestones" in line for line in explain(late).population)
    # a built-in check takes no parameter but its x threshold or its dialog options, shown with their values
    with_parameters = {r.metric.id: explain(r) for r in results if explain(r).parameters}
    assert set(with_parameters) == {
        "P6-04", "P6-05", "P6-06", "P6-16", "P6-17", "DCMA-06", "DCMA-08", "DCMA-09", "DCMA-11", "DCMA-12",
        "DCMA-14", "06A211a", "06A401a", "06A504a", "06A504b", "06A506c",
    }  # fmt: skip
    assert with_parameters["P6-16"].parameters == [("ignore_in_progress", "yes", "standard")]
    assert with_parameters["P6-17"].parameters == [
        ("ignore_soft_constraints", "no", "standard"),
        ("ignore_hard_constraints", "no", "standard"),
    ]
    assert with_parameters["DCMA-09"].parameters == [("date_grain", "day", "standard")]
    assert any("by calendar day" in line for line in with_parameters["DCMA-09"].population)
    assert with_parameters["P6-04"].parameters == [("limit_hours", "352", "standard")]
    assert "Flagged when remaining duration > 352 hours." in with_parameters["P6-04"].population
    assert with_parameters["06A506c"].parameters == [
        ("status_period_days", "28", "standard"),
        ("riding_window_wd", "3", "standard"),
        ("remaining_tolerance_wd", "2", "standard"),
    ]
    riding = "Rides when the start is within 3 working days of the status date in both updates"
    assert any(line.startswith(riding) for line in with_parameters["06A506c"].population)
    slip = "The first open critical task is delayed by 600 working days."
    assert slip in with_parameters["DCMA-12"].population

    custom = loads_standard(template_text())  # the parameterised rules live in the custom template
    lines = explain(run_metric(custom["CUS-04"], AnalysisContext(store.latest))).parameters
    assert {origin for _name, _value, origin in lines} == {"standard", "default"}


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize(("metric_id", "reported"), [("06A504a", "started"), ("06A504b", "finished")])
def test_changed_actual_dates_say_the_tasks_checked_are_those_of_the_earlier_update(results, metric_id, reported):
    """The sets list rows of an update a month older: the population says so before the reader opens them.

    Decision table: 06A504a says "started", 06A504b "finished"; 06A506c, whose population is the update shown,
    keeps the 28 days sentence and says nothing of the kind."""
    population = {r.metric.id: explain(r).population for r in results if r.metric.id in (metric_id, "06A506c")}
    compared = "Compared with the latest update at least 28 days older."
    checked = (
        f"Checked = the tasks {reported} in that earlier update: a task {reported} since is excluded, one deleted "
        "since is still checked. Those not counted are listed with the status and dates they had there."
    )
    assert population[metric_id][-2:] == [compared, checked]
    assert compared in population["06A506c"]
    assert not any("earlier update" in line for line in population["06A506c"])


def test_link_rules_word_exclusions_on_the_successor():
    from xerscope.analysis.quality.explain.settings import population_lines
    from xerscope.analysis.quality.rules import RULES

    lines = population_lines(RULES["lag"], {"exclude": ["loe", "milestones"], "links": "succ_incomplete"})
    assert "Relationships whose successor is excluded: level of effort, milestones." in lines


def test_relationship_checks_say_relationships(results):
    lags = next(r for r in results if r.metric.id == "P6-08")
    e = explain(lags)
    assert e.subject == "relationships" and "relationships checked" in e.formula


def test_rules_that_flag_relationships_declare_links(results):
    for r in results:
        if "pred_code" in r.flagged.columns:
            assert RULES[r.metric.rule].links, r.metric.id


def test_explain_tables_match_registry():
    from xerscope.analysis.quality.rules import EXEMPT, RULES
    from xerscope.analysis.schedule.populations import EXCLUSIONS

    # the CPLI (ratio) and critical path test (pass/fail) rules have no numerator/denominator/flagged
    # list to word; explain() falls back to defaults for them.
    assert {name for name, rule in RULES.items() if rule.title} == set(RULES) - {
        "dcma_12_critical_path_test",
        "dcma_13_cpli",
        "decm_06a401a_critical_path_test",
    }
    # the vocabularies carry their own labels: every key has one, so explain never falls back to the key
    assert all(exclusion.text for exclusion in EXCLUSIONS.values())
    assert all(EXEMPT.values())


def test_every_exemption_has_a_mask():
    """An EXEMPT key without its mask in _exempt_masks would only fail when a standard uses it."""
    from xerkit import snap, todo

    from xerscope.analysis.quality.rules import EXEMPT
    from xerscope.analysis.quality.rules.logic import _exempt_masks

    pop = snap([todo("A")]).activities
    assert set(_exempt_masks(pop, set(), set())) == set(EXEMPT)


@pytest.mark.parametrize(
    "project, text",
    [
        ({"critical_path_type": "CT_DrivPath"}, "on the longest path (P6 Longest Path flag)"),
        ({"critical_path_type": "CT_TotFloat", "critical_drtn_hr_cnt": "16"}, "total float ≤ 16 h"),
        ({"critical_path_type": "CT_TotFloat", "critical_drtn_hr_cnt": ""}, "total float ≤ 0 d"),
    ],
)
def test_critical_definition_says_the_critical_path_type_the_counts_use(project, text):
    """The Overview's "Critical tasks" help: the rule xer/model/ applies to is_critical."""
    from xerkit import snap, todo

    from xerscope.analysis.quality.explain import critical_definition

    said = critical_definition(snap([todo("A")], project=project), default_days=0.0)
    assert said == f"Open tasks (LOE and milestones included) {text}"


def test_the_recency_example_of_the_spi_window_help_is_right():
    """Weeks planned 400 h each. Earned 120, 260, 228, 560: 1 168 / 1 600 = 0.73; with the weights 1-2-3-4,
    (120 + 520 + 684 + 2 240) / 4 000 = 0.89. One week later (260, 228, 560, 168): 1 216 / 1 600 = 0.76;
    weighted, (260 + 456 + 1 680 + 672) / 4 000 = 0.77. The plain figure moves by 0.03, the weighted by 0.12."""
    from xerscope.analysis.readings import SPI_WINDOW_READING

    def plain(earned: list[int]) -> float:
        return sum(earned) / (400 * len(earned))

    def by_recency(earned: list[int]) -> float:
        weights = range(1, len(earned) + 1)
        return sum(weight * hours for weight, hours in zip(weights, earned, strict=True)) / (400 * sum(weights))

    first, second = [120, 260, 228, 560], [260, 228, 560, 168]
    figures = [plain(first), by_recency(first), plain(second), by_recency(second)]
    assert [f"{figure:.2f}" for figure in figures] == ["0.73", "0.89", "0.76", "0.77"]
    assert "give 0.73 here and 0.89 with the weights 1-2-3-4" in SPI_WINDOW_READING
    assert "gives 0.76 here and 0.77 with the weights" in SPI_WINDOW_READING
    assert f"{abs(figures[2] - figures[0]):.2f}" == "0.03" and f"{abs(figures[3] - figures[1]):.2f}" == "0.12"
    assert "moves by 0.03 here, by 0.12 with the weights" in SPI_WINDOW_READING


def _other_values(rule_name: str, name: str, default) -> list:
    """Every other value of a flag or an option, and another number: what a standard may set."""
    hint = typing.get_type_hints(RULES[rule_name].function).get(name)
    if typing.get_origin(hint) is typing.Literal:
        return [choice for choice in typing.get_args(hint) if choice != default]
    if hint is bool:
        return [not default]
    return [default + 7] if hint in (float, int) else []


@pytest.mark.oracle("property")
def test_every_flag_option_and_number_of_a_rule_changes_its_sentences():
    """A setting that can change a count is said before the reader compares it (engineering-standards: every
    number traced to a named population): for each rule of the registry, another value of a flag, an option
    or a number gives other sentences. ``value_max`` is read with "between" only (rules.is_read)."""
    silent = []
    for name, rule in RULES.items():
        for parameter, default in rule.params.items():
            said = settings_lines(Metric("M", "m", "s", name))
            for value in _other_values(name, parameter, default):
                changed = Metric("M", "m", "s", name, params={parameter: value})
                if is_read(parameter, {**rule.params, **changed.params}) and settings_lines(changed) == said:
                    silent.append((name, parameter, value))
    assert silent == [], silent


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("columns", "listed"),
    [
        (["task_code", "task_name"], "activities"),
        (["pred_code", "succ_code"], "relationships"),
        (["taskrsrc_id", "task_code", "resource"], "assignments"),  # INT-03: two assignments may be of one task
        (["task_code", "predecessor", "type"], "pairs"),  # P6-15: one row per task and predecessor
    ],
)
def test_the_list_is_named_after_its_rows(results, columns, listed):
    """The title above the flagged list counts its rows, so it names what one row is."""
    result = replace(results[0], flagged=pd.DataFrame(columns=columns))
    assert explain(result).listed == listed
    assert noun(listed, 1) == listed.replace("ies", "y").removesuffix("s")


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("settings", "label"),
    [
        ({"type": "SF"}, "Relationships not of type SF"),
        ({"type": "SF", "listed": "of_type"}, "Relationships of type SF"),
        ({"zero_lag": True}, "Relationships not of type FS with a zero lag"),
    ],
)
def test_a_relationship_type_list_is_labelled_as_it_is_listed(store, settings, label):
    """``listed = "of_type"`` lists the links of the type: the label does not say "another type"."""
    metric = Metric("M", "m", "s", "relationship_type", params=settings)
    assert explain(run_metric(metric, AnalysisContext(store.latest))).flagged_label == label


@pytest.mark.oracle("standard")
def test_the_06a506c_setting_sentence_says_both_conditions_of_the_sheet():
    """06A506c v8.0: block 10 step 4 reads the remaining duration of work started by the earlier status date;
    block 9.4 does not count a forecast before its status date."""
    said = settings_lines(builtin_standards()["DECM"]["06A506c"])
    assert (
        "Rides when the start is within 3 working days of the status date in both updates, or, for work started "
        "on or before the earlier status date, the remaining duration moved by at most 2 working days; a "
        "forecast before its status date is not counted."
    ) in said


@pytest.mark.oracle("property")
@pytest.mark.parametrize("forecast_setting", [{"include_data_date": True}, {"in_progress": "start"}])
def test_a_rule_reading_actual_dates_only_says_nothing_of_forecasts(forecast_setting):
    """invalid_dates with kind = "actual" counts no forecast, whatever the forecast settings say."""
    metric = Metric("M", "m", "s", "invalid_dates", params={"kind": "actual", **forecast_setting})
    said = settings_lines(metric)
    assert "Only actual dates are read." in said
    assert not any("forecast" in line or "early start" in line for line in said)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("key", "section", "held"),
    [
        ("report_milestones", "4", "MTA"),
        ("report_month_milestones", "4", "MTA"),
        ("report_progress", "3", "Earned value"),
    ],
)
def test_a_reading_cites_the_section_of_formulas_that_holds_its_figure(key, section, held):
    assert f"docs/formulas.md §{section}" in READINGS[key].source
    formulas = (Path(__file__).parent.parent / "docs" / "formulas.md").read_text(encoding="utf-8")
    text = re.split(r"(?m)^## ", formulas)[int(section)]
    assert text.startswith(f"{section}. ") and held.lower() in text.lower()


@pytest.mark.oracle("property")
def test_the_milestones_table_has_a_reading_of_its_own():
    assert "shown but" not in READINGS["ppc_milestones"].how
    assert "shown but" not in READINGS["ppc_commitments"].how
    assert "right margin" not in READINGS["ppc"].how
