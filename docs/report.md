# The report

The Report page and `xerscope report` write one HTML file from an update and the one before it. It opens
offline and prints to PDF from the browser. The user guide, in French, is in the documentation repository
(`manuel/guide-rapport.md`).

## Parts

| File | Holds | Change it to |
|---|---|---|
| `report/layout.py` | `Layout`, `Section`: which sections, in which order, the planner's titles and texts; the TOML reader and writer | add a field to the layout file |
| `report/figures.py` | `gather`: the analyses of the period, called once; `without_names` for anonymous exports | give a section a figure it lacks |
| `report/sections.py` | one function per kind of section, the alerts and the summary sentences | change a sentence, a table or a threshold |
| `report/html.py`, `report.css` | the file: escaping, tables, charts, print style | change the look |
| `app/views/report.py` | the page: four steps, the draft kept in the session | change the editing |

No figure is calculated in `report/`: each comes from the analysis its own page shows.

## Add a section

1. Write its function in `sections.py`: it takes `Figures` and returns a `Content`.
2. Add it to `CONTENTS`, and its title to `TITLES` in `layout.py`.
3. For a new table, add its columns to `LABELS` (`html.py`) and `COLUMNS` (`app/ui.py`), and its key to `READINGS`
   (`analysis/explain.py`).
4. A table that names tasks goes through `without_names`: add its field there.
5. Add its test to `tests/test_report.py`.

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

`kind` is one of `attention`, `finish`, `code`, `path`, `commitments`, `ahead`, `milestones`, `quality`, `changes`, `text`. Only
`text` can appear twice. `title`, `text` and `shown` are optional. The built-in layouts are
in `report/layouts/`: `weekly`, `management`, `delay`.

```bash
xerscope report FOLDER --layout weekly --code Discipline --baseline baseline.xer --out week-42.html
```

## Rules it applies

| Alert | Condition |
|---|---|
| Finish | the progress step lost time (docs/formulas.md §5.1) |
| Replanning | the progress step lost time and the replanning won some back |
| Float | the longest path has negative float |
| Record | an actual date already reported was changed or removed |
| Commitments | PPC under `PPC_TARGET` (80 %) |
| Earned value | SPI under `INDEX_ALERT` (0.95) |
| Schedule quality | a criterion fails that did not on the previous update |
| Reading | the recalculated finish differs from P6's, or part of the move is not explained |

## Limits

- It compares an update with the one before it: a monthly report needs the updates of the month's ends only.
- The calculated figures are locked in the page, not in the file: anyone can edit an HTML file. Send the PDF.
- With Anonymous exports on, a planner's text that names the schedule is refused; a name the files do not hold,
  such as a client's, cannot be recognized.
