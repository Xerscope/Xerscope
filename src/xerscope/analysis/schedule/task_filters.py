"""The tasks a set of filters keeps: WBS branch, status, float category, text, task code, period.

    tasks = branch_tasks(snapshot, branch_ids, hide_loe=True)   # the tasks under a WBS node
    kept = filtered_tasks(tasks, snapshot, statuses=["In progress"], search="pump")

The Gantt page's filters, and the activity code filter of the PPC page (`CodeFilter`). Each filter
left empty keeps every task; the filters given are intersected. The float category is the
caller's column (``viz.gantt.categorise`` reads the settings, which this layer does not import).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import pandas as pd

from ...xer import Snapshot
from ...xer.text import fold
from ...xer.user_field_values import is_user_field

# A value more is a schedule recalculated more in Delay analysis, 0.3 s at 4,000 tasks: a free text holds thousands
MOST_VALUES_TO_GROUP = 200
LABEL_SEPARATOR = " · "  # between the path and the description of a code value's label


def search_mask(frame: pd.DataFrame, columns: Sequence[str], text: str) -> pd.Series:
    """Rows where any of ``columns`` contains ``text``, ignoring case and accents."""
    needle = fold(text)
    hits = {column: frame[column].map(fold).str.contains(needle, regex=False) for column in columns}
    return pd.DataFrame(hits).any(axis=1)


def code_value_labels(snapshot: Snapshot, code_type: str) -> dict[str, str]:
    """Map each value label of the code type ``code_type`` (the file's label) to its ``code_id``.

    A value label is its path in the code's hierarchy, then its description ("B1/L1 · Level 1"); that of a user
    defined field is the value alone, in the order of ``Snapshot.code_values``.
    """
    values = snapshot.code_values[snapshot.code_values["code_type"] == code_type]
    if is_user_field(values["code_id"]).all():
        return dict(zip(values["value"], values["code_id"], strict=True))
    description = dict(zip(values["code_id"], values["name"], strict=True))
    return {
        f"{path}{LABEL_SEPARATOR}{description[code_id]}": code_id
        for code_id, path in snapshot.code_paths(code_type).items()
    }


def code_types_of_name(snapshot: Snapshot, type_name: str) -> list[str]:
    """Return the code types of ``snapshot`` whose P6 name is ``type_name``, as the file's labels name them."""
    values = snapshot.code_values
    return values.loc[values["type_name"] == type_name, "code_type"].unique().tolist()


def tasks_without_value(snapshot: Snapshot, code_types: Collection[str]) -> set[str]:
    """Return the Activity IDs assigned no value of any of ``code_types`` (the file's labels): all when it is empty."""
    assigned = snapshot.task_codes[snapshot.task_codes["code_type"].isin(code_types)]
    return set(snapshot.activities["task_code"]) - set(assigned["task_code"])


def _tasks_of_codes(snapshot: Snapshot, code_ids: Mapping[str, Collection[str]], without_value: bool) -> set[str]:
    """Return the tasks assigned one of ``code_ids`` of its code type, and, asked, those without value of any type."""
    tasks = tasks_without_value(snapshot, code_ids) if without_value else set()
    for code_type, ids in code_ids.items():
        tasks |= snapshot.tasks_with_codes(code_type, ids)
    return tasks


def task_counts(snapshot: Snapshot, code_types: Collection[str]) -> pd.Series:
    """Return the number of tasks assigned each value of ``code_types``, by value label, in the order of the list.

    A task of two values counts in both; two types holding one label count together, as `CodeFilter` reads them.
    """
    labels = {
        code_id: label for code_type in code_types for label, code_id in code_value_labels(snapshot, code_type).items()
    }
    label_of_rows = snapshot.task_codes["code_id"].map(labels)
    counts = snapshot.task_codes["task_code"].groupby(label_of_rows).nunique()
    return counts.reindex(list(dict.fromkeys(labels.values())), fill_value=0)


def code_types_to_group_by(snapshot: Snapshot) -> tuple[list[str], list[str]]:
    """Return the code types whose values can group the tasks, in the file's order, and those left out.

    Left out: a user defined field of more than ``MOST_VALUES_TO_GROUP`` values. It still filters; an Activity Code is
    never left out.
    """
    counts = snapshot.code_values.groupby("code_type", sort=False)["code_id"].agg(
        values="size", of_field=lambda code_ids: is_user_field(code_ids).all()
    )
    too_many = counts["of_field"].astype(bool) & (counts["values"] > MOST_VALUES_TO_GROUP)
    return counts.index[~too_many].tolist(), counts.index[too_many].tolist()


def matching_code_ids(values: pd.DataFrame, by_label: dict[str, str], picks: Iterable[str]) -> set[str]:
    """Values of one activity code type that ``picks`` name (``code_id``).

    A pick that is a label of ``by_label`` (label -> ``code_id``) is that value exactly, as P6's
    filter "equals"; any other pick is a text, and keeps every value of ``values`` (the type's
    rows of ``Snapshot.code_values``) whose code contains it, case and accents ignored, as P6's
    "contains".
    """
    short_values = dict(zip(values["code_id"], values["value"], strict=True))
    code_ids: set[str] = set()
    for pick in picks:
        if pick in by_label:
            code_ids.add(by_label[pick])
        else:
            code_ids |= {code_id for code_id, value in short_values.items() if fold(pick) in fold(value)}
    return code_ids


def _picks_in_file(picks: Iterable[str], labels: Collection[str]) -> list[str]:
    """Return ``picks`` as a file whose value labels are ``labels`` writes them.

    A value is its path in the code's hierarchy; its description may change from one update to the
    next. A label the file does not hold becomes the file's label(s) of the same path; a pick that is
    a text stays as it is.
    """
    in_file: list[str] = []
    for pick in picks:
        in_file += [pick] if pick in labels else _labels_of_the_same_path(pick, labels) or [pick]
    return in_file


def _labels_of_the_same_path(pick: str, labels: Collection[str]) -> list[str]:
    """Return the labels that write the path of ``pick``, whatever they describe; none for a text without a path."""
    path, separator, _ = pick.partition(LABEL_SEPARATOR)
    return [label for label in labels if separator and label.startswith(path + LABEL_SEPARATOR)]


def branch_tasks(snapshot: Snapshot, branch_ids: Collection[str] | None, hide_loe: bool = False) -> pd.DataFrame:
    """Tasks of the WBS nodes ``branch_ids`` (None: the whole project), level of effort left out when ``hide_loe``."""
    tasks = snapshot.activities
    if branch_ids is not None:
        tasks = tasks[tasks["wbs_id"].isin(branch_ids)]
    return tasks[~tasks["is_loe"]] if hide_loe else tasks


def filtered_tasks(
    tasks: pd.DataFrame,
    snapshot: Snapshot,
    statuses: Collection[str] = (),
    categories: Collection[str] = (),
    search: str = "",
    code_type: str | None = None,
    code_ids: Collection[str] | None = None,
    without_value: bool = False,
) -> pd.DataFrame:
    """Rows of ``tasks`` (`branch_tasks`) that every given filter keeps.

    One of ``statuses``, one of the float ``categories`` (the column ``category``), ``search`` in the Activity ID or the
    name (case and accents ignored), one of the values ``code_ids`` of the activity code
    ``code_type`` (assigned exactly: `Snapshot.tasks_with_codes`), or none of its values when ``without_value``.
    ``code_ids`` None: no code filter; empty: no task of a value.
    """
    if statuses:
        tasks = tasks[tasks["status"].isin(statuses)]
    if categories:
        tasks = tasks[tasks["category"].isin(categories)]
    if search:
        tasks = tasks[search_mask(tasks, ["task_code", "task_name"], search)]
    if code_type and code_ids is not None:
        tasks = tasks[tasks["task_code"].isin(_tasks_of_codes(snapshot, {code_type: code_ids}, without_value))]
    return tasks


def rows_of_tasks(rows: pd.DataFrame, task_codes: Collection[str] | None) -> pd.DataFrame:
    """Return the ``rows`` about one of ``task_codes``: the task's own, or a relationship with it at either end.

    None keeps every row.
    """
    if task_codes is None:
        return rows
    is_kept = pd.Series(False, index=rows.index)
    for column in ("task_code", "pred_code", "succ_code"):
        if column in rows:
            is_kept |= rows[column].isin(task_codes)
    return rows[is_kept]


def dated_within(tasks: pd.DataFrame, date_column: str, first_day: date, last_day: date) -> pd.DataFrame:
    """Return the rows of ``tasks`` whose ``date_column`` falls from ``first_day`` to ``last_day``, both days whole.

    A task without that date is left out: P6 stores no late date for a completed task.
    """
    dates = tasks[date_column]
    end = pd.Timestamp(last_day) + pd.Timedelta(days=1)
    return tasks[(dates >= pd.Timestamp(first_day)) & (dates < end)]


@dataclass(frozen=True)
class CodeFilter:
    """The tasks assigned some values of an Activity Code or a user defined field, whichever the file.

    ``type_name`` is the P6 name of the code type ("Discipline"), not the file's label of it: a label
    gains the scope or the id when two types of a file share a name, so it differs between exports.
    ``picks`` are the picks of the Gantt picker: a label of `code_value_labels` is that value exactly,
    also in a file that describes it otherwise (`_picks_in_file`); any other text keeps every value
    containing it (`matching_code_ids`). Two types of one file with this name are both read. No pick
    keeps no task, unless ``without_value``, which adds the tasks assigned no value of the code.

    ``listed``: the picks taken from the list, not typed. The label of a user defined field's value is the value alone,
    so only this tells "Lot 1" picked from "Lot 1" typed: picked, it keeps nothing in a file that holds "Lot 10" only;
    typed, it keeps both in a file that holds both.
    """

    type_name: str
    picks: tuple[str, ...]
    listed: frozenset[str] = frozenset()
    without_value: bool = False

    def tasks(self, snapshot: Snapshot) -> set[str]:
        """Activity IDs of ``snapshot`` assigned a value picked, or none when ``without_value``."""
        return _tasks_of_codes(snapshot, self.code_ids(snapshot), self.without_value)

    def code_ids(self, snapshot: Snapshot) -> dict[str, set[str]]:
        """Values picked (``code_id``) of each code type of ``snapshot`` with this name, by the file's label of it."""
        values = snapshot.code_values
        code_types = code_types_of_name(snapshot, self.type_name)
        labels = {code_type: code_value_labels(snapshot, code_type) for code_type in code_types}
        code_picks = _picks_in_file(self.picks, {label for by_label in labels.values() for label in by_label})
        code_ids: dict[str, set[str]] = {}
        for code_type, by_label in labels.items():
            rows = values[values["code_type"] == code_type]
            if is_user_field(rows["code_id"]).all():
                code_ids[code_type] = self._field_code_ids(rows, by_label)
            else:
                code_ids[code_type] = matching_code_ids(rows, by_label, code_picks)
        return code_ids

    def _field_code_ids(self, rows: pd.DataFrame, by_label: dict[str, str]) -> set[str]:
        """Return the values of a user defined field picked: those ``listed`` exactly, every one containing a text."""
        typed = [pick for pick in self.picks if pick not in self.listed]
        exact = {by_label[pick] for pick in self.picks if pick in self.listed and pick in by_label}
        return exact | matching_code_ids(rows, {}, typed)

    def keep(self, rows: pd.DataFrame, snapshot: Snapshot) -> pd.DataFrame:
        """Return the rows of ``rows`` (column ``task_code``) whose task `tasks` holds, in their order."""
        return rows[rows["task_code"].isin(self.tasks(snapshot))]
