"""The sentence on the missed commitments where the page's tests stop: exact words, many tasks, no float, a deletion."""

from types import SimpleNamespace

import pandas as pd
import pytest

from xerscope.analysis.updates.progress import missed_first, missed_float_reading


def missed_rows(floats_d: list[float | None]) -> pd.DataFrame:
    """One missed commitment per float, tasks T1, T2, … in the order given."""
    codes = [f"T{number}" for number in range(1, len(floats_d) + 1)]
    return pd.DataFrame(
        {
            "task_code": codes,
            "total_float_d": pd.Series(floats_d, dtype=float),
            "in_update": True,
            "kept": False,
            "commitment": "Start",
        }
    )


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("tasks", "end"),
    [(5, "T5 (-1 wd)."), (6, "T5 (-1 wd) and 1 more task."), (7, "T5 (-1 wd) and 2 more tasks.")],
)
def test_the_sentence_names_five_tasks_then_counts_the_others(tasks, end):
    """Boundary values around the five names: 5, 6 and 7 tasks missed, all at -1 day."""
    sentence = missed_float_reading(missed_rows([-1.0] * tasks))
    assert sentence.startswith(
        f"{tasks} commitments missed ({tasks} starts); {tasks} have a total float of 0 or less: T1 (-1 wd), T2 "
    )
    assert sentence.endswith(end)
    assert "T6" not in sentence


@pytest.mark.oracle("property")
def test_a_week_with_every_commitment_kept_says_that_none_was_missed():
    """Equivalence partitioning, nothing missed: three kept, one with float left, one at 0, one below, all unsaid."""
    kept = missed_rows([3.0, 0.0, -10.0]).assign(kept=True)
    assert missed_float_reading(kept) == "No commitment missed."


@pytest.mark.oracle("property")
def test_missed_commitments_that_all_have_float_left_are_counted_without_a_name():
    """Equivalence partitioning, floats of 1 and 3 days: two missed, none at 0 or less."""
    assert (
        missed_float_reading(missed_rows([1.0, 3.0]))
        == "2 commitments missed (2 starts); none has a total float of 0 or less."
    )


@pytest.mark.oracle("property")
def test_a_file_without_float_is_not_read_as_float_left():
    """Equivalence partitioning, no missed task with a float: nothing says that none is at 0 or less."""
    assert (
        missed_float_reading(missed_rows([None, None]))
        == "2 commitments missed (2 starts); none has a total float to read."
    )


@pytest.mark.oracle("property")
def test_a_float_that_rounds_to_zero_from_below_reads_zero():
    """Boundary value just under 0: -0.04 day is 0 or less and shows as 0, without a minus sign."""
    assert (
        missed_float_reading(missed_rows([-0.04]))
        == "1 commitment missed (1 start); 1 has a total float of 0 or less: T1 (0 wd)."
    )


@pytest.mark.oracle("property")
def test_a_task_that_missed_its_start_and_its_finish_is_named_once():
    """Equivalence partitioning, two commitments of one task: both are counted, the task is named once."""
    rows = missed_rows([-2.0, -2.0]).assign(task_code="S1", commitment=["Finish", "Start"])
    assert (
        missed_float_reading(rows)
        == "2 commitments missed (1 finish, 1 start); 2 have a total float of 0 or less: S1 (-2 wd)."
    )


@pytest.mark.oracle("property")
def test_a_deleted_task_comes_after_the_missed_and_before_the_kept():
    """Decision table on (in the update, kept): missed M, deleted D, kept K, whatever their floats."""
    commitments = pd.DataFrame(
        {"task_code": ["K", "D", "M"], "in_update": [True, False, True], "kept": [True, False, False]}
    )
    current = SimpleNamespace(by_code=pd.DataFrame({"total_float_d": [-9.0, 4.0]}, index=["K", "M"]))
    assert list(missed_first(commitments, current)["task_code"]) == ["M", "D", "K"]
