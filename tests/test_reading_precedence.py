"""Which of two readings the model takes, where a file holds both; each file is built by hand."""

import pandas as pd
import pytest
from xerkit import clndr_data, done, todo, xer_text

from xerscope.xer import build_snapshot, parse_text


@pytest.mark.oracle("characterization")
def test_code_values_follow_their_sequence_number_not_their_name():
    """P6 orders the values of an activity code by ``ACTVCODE.seq_num``: "z" (1) comes before "a" (2)."""
    raw = parse_text(xer_text([todo("A")]), source="x.xer")
    raw.tables.update(
        ACTVTYPE=pd.DataFrame({"actv_code_type_id": ["1"], "actv_code_type": ["T"]}),
        ACTVCODE=pd.DataFrame(
            {
                "actv_code_id": ["1", "2"],
                "actv_code_type_id": ["1", "1"],
                "short_name": ["z", "a"],
                "seq_num": ["1", "2"],
            }
        ),
        TASKACTV=pd.DataFrame({"task_id": ["1", "1"], "actv_code_id": ["1", "2"]}),
    )

    assert list(build_snapshot(raw).code_values["value"]) == ["z", "a"]


@pytest.mark.oracle("characterization")
def test_without_its_calendar_and_the_projects_an_activity_reads_the_first_calendar_of_the_file():
    """The chain of ``fallback_hours_per_day``: the project's calendar, then the file's first one. Calendar
    55 is not in the file; xerkit writes its 8 h calendars first, this 10 h one comes last."""
    ten_hours = {
        "clndr_id": "3",
        "clndr_name": "last",
        "day_hr_cnt": "10",
        "clndr_data": clndr_data(range(2, 7), [("08:00", "18:00")]),
    }
    text = xer_text([todo("A", clndr_id="55")], project={"clndr_id": "55"}, calendars=[ten_hours])

    snapshot = build_snapshot(parse_text(text, source="x.xer"))

    assert list(snapshot.tasks["hours_per_day"]) == [8.0]


@pytest.mark.oracle("property")
def test_a_completed_activity_is_not_read_as_leveled():
    """Leveling moves remaining work (``leveled``): a completed activity has none, whatever its dates say."""
    finished = done("A", restart_date="2026-03-04 08:00", early_start_date="2026-03-02 08:00")

    snapshot = build_snapshot(parse_text(xer_text([finished]), source="x.xer"))

    assert not [warning for warning in snapshot.warnings if "leveling" in warning]
