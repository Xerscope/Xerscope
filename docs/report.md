# The report

The Report page and `xerscope report` write one HTML file, of a week or of a month. It opens
offline and prints to PDF from the browser. The user guide, in French, is in the documentation repository
(`manuel/guide-rapport.md`).

## Parts

| File | Holds | Change it to |
|---|---|---|
| `report/layout.py` | `Layout`, `Section`: which sections, in which order, the planner's titles and texts; the TOML reader and writer | add a field to the layout file |
| `report/figures.py`, `month.py` | `gather`, `gather_month`: the analyses of the period, called once; `without_names`, `month_without_names` for anonymous exports | give a section a figure it lacks |
| `report/sections.py`, `month_sections.py` | one function per kind of section, the alerts and the summary sentences | change a sentence, a table or a threshold |
| `report/periods.py` | `PERIODS`: what the week and the month each put in the file | add a period |
| `report/html.py`, `report.css` | the file: escaping, tables, charts, print style | change the look |
| `app/views/report.py` | the page: four steps, the draft kept in the session | change the editing |

No schedule result is calculated in `report/`: each comes from `analysis/`.

## The two periods

| | Week | Month |
|---|---|---|
| Reads | an update and the one before it | every update of the month and the one before it |
| Slip and replanning | the half-step of the week | the half-step of each week, added up |
| Needs | two updates | two updates; one a week for the split to be right |

A month is read week by week because its two ends mislead. A task raised from 10 to 15 days before it starts is
replanning; once it has started, comparing the two ends shows those 5 days as progress. The move of the finish is the
same, its split is not.

A status date on the 1st closes the month before: the update of 1 April ends March. The first month of a series
opens with its own first update.

## Add a section

1. Write its function in `sections.py` (week) or `month_sections.py` (month): it takes the figures and returns a
   `Content`.
2. Add it to `CONTENTS` or `MONTH_CONTENTS`, and its title to `WEEK_TITLES` or `MONTH_TITLES` in `layout.py`.
3. For a new table, add its columns to `LABELS` (`html.py`) and `COLUMNS` (`app/base/column_labels.py`), and its key to `READINGS`
   (`analysis/readings.py`).
4. A table that names tasks goes through `without_names` or `month_without_names`: add its field there.
5. Add its test to `tests/test_report.py` or `tests/test_report_month.py`.

`test_every_kind_has_a_title_and_a_content_and_every_builtin_layout_is_valid`,
`test_the_report_names_its_columns_as_the_app_does` and
`test_the_anonymized_report_holds_no_name_of_the_files` fail when a step is missed.

## The layout file

```toml
[report]
title = "Weekly report, piping"
text = "Optional summary."

[[section]]
kind = "finish"

[[section]]
kind = "text"
title = "Site visit"
text = "Tuesday, with the client."
shown = true
```

`kind` is one of `attention`, `finish`, `code`, `path`, `commitments`, `ahead`, `milestones`, `quality`, `changes`,
`text`; a month also has `progress` and `late`. Only `text` can appear twice. `title`, `text` and `shown` are optional.
The built-in layouts are in `report/layouts/`: `weekly`, `management`, `delay`; `monthly`, `monthly_short`,
`monthly_delay`.

A monthly file says so, and a draft also holds the reason of each change:

```toml
[report]
title = "Monthly schedule report"
period = "month"

[[section]]
kind = "changes"

[[reason]]
change = "2026-10-05 2/2 #3f9a remaining duration increased"
text = "The fabricator confirmed 70 days."
```

`change` is the status date, the change's place among those of that update, their number, the mark of the week and
what changed. It names no task, so a draft can be shared. The mark is 16 bits taken from all the changes of the week:
a file replaced by another one gives another mark, whose reasons are no longer printed. The page lists them under
"Reasons written for an earlier version of a file", to copy or to delete; the command says how many it left out. A
draft saved before the marks opens the same way.

```bash
xerscope report FOLDER --layout weekly --code Discipline --baseline baseline.xer --out week-42.html
xerscope report FOLDER --layout monthly --month 2026-10 --out october.html
```

## Rules it applies

| Alert | Condition |
|---|---|
| Finish | the progress step lost time (docs/formulas.md §5.1) |
| Replanning | the progress step lost time and the replanning won some back |
| Float | the longest path has negative float |
| Float | a task outside the longest path misses an imposed date (On, On or Before or Mandatory start or finish): negative total float, and its own start or finish after that date; at most ten tasks named |
| Record | an actual date already reported was changed or removed |
| Commitments | PPC under `PPC_TARGET` (80 %) |
| Earned value | SPI under `INDEX_ALERT` (0.95) |
| Schedule quality | a criterion fails that did not on the previous update |
| Reading | the recalculated finish differs from P6's, or part of the move is not explained |

A move of 0.005 working day or less is a rounding: it raises no alert and is written as none. Above it, a move or a
float is written with two decimals where one would read as none.

A month applies the same thresholds and adds:

| Alert | Condition |
|---|---|
| Replanning | changes to the plan moved the finish, or absorbed part of the slip |
| Record | a remaining duration raised by `LARGE_RAISE_D` (5 days) or more in one week |
| Late dates | open work past the late date it had when the month opened |
| Commitments | the same start or finish missed more than once |
| Reading | more than `LONGEST_GAP_D` (10 calendar days) between two updates |
| Reading | the weeks do not add up to the month: the project calendar changed, and each week is counted on its own |

The complete monthly layout has a place for the eight points of the narrative report of UFGS 01 32 01.00 10 (August
2026) §3.5.2: next month's work, longest path and next lowest float (§3.5.2 b asks for the next float path, a chain;
it is not computed: the table lists the open tasks with the least total float), causes and corrective actions, work past its late
dates, every change and its reason, out-of-sequence work, moves of the longest path, answers to comments.

## Limits

- The SPI alert reads SPI alone. Past the planned finish PV is the whole budget, so SPI is the share of the work
  earned and climbs back to 1.00 as a late project ends (PASEG v5.0 10.4.9): the alert then goes off while the
  delay remains. The report does not print SPI(t); read it on the Earned value page.
- A table prints 40 rows (`ROW_LIMIT`) and says how many it leaves out. A change with a reason is always printed, so
  the table of changes is longer when more than 40 carry one.
- A month with an update missing is still reported, with an alert: what happened between the two updates is split
  as one week.
- The slip is read by a P6 activity code. A discipline kept in a user-defined field is not read.
- The slips of a task code are not added across weeks: two delays can move the finish once.
- The calculated figures are locked in the page, not in the file: anyone can edit an HTML file. Send the PDF.
- With Anonymous exports on, a planner's text that names the schedule is refused. The message gives the words to
  change for an Activity ID holding a digit (three characters or more, digits alone included) and for a value of
  several words, both found in any letter case. Any other match refuses the text without being named, also beside a
  word that is: a name, a code value or a WBS code of one word, an ID without a digit (each in its own case only), a
  file name of one word. A value of one or two characters is not searched for, nor one without a letter other than
  such an ID. An ID equal to a quantity ("120") refuses the quantity too. A name the files do not hold, such as a
  client's, cannot be recognized.
