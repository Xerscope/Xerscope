# ADR-0044: The fixed help of a card and the caption of a section are read from `analysis/readings.py`

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-24 |
| Scope | `src/xerscope/analysis/readings.py` (`KPI_HELP`, `OVERVIEW_KPI_HELP`, `SECTION_CAPTIONS`), `src/xerscope/app/ui.py` (`kpis`, `section`), the 14 pages of `src/xerscope/app/views/` that wrote such a text; `tests/test_where_things_go.py` |
| Sources | [ADR-0043](0043-page-texts-in-analysis-readings.md), whose third option this is; the maintainer's decision of 2026-12-24 to do it |

## Context

After ADR-0043 the formulas of the cards and the "How to read" texts are in `analysis/readings.py`, but a
page still wrote two kinds of fixed text itself: the help of a card (the fourth element of a `ui.kpis`
figure) and the line under a section heading (the second argument of `ui.section`). 73 such texts sat in
14 pages. A reader looking for what the app says of a figure had two places to open, and nothing kept a
new page from adding a third.

ADR-0043 set this aside as "close to the generic engine CONTRIBUTING.md refuses" and as moving
`tests/golden/pages.json`. Neither holds: the texts fit two dictionaries of the kind `KPI_FORMULAS`
already is, and a text moved word for word leaves every page as it was.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Leave the texts in the pages | none | two homes for the texts of a page |
| The page names the text: `ui.kpis([(label, value, None, KPI_HELP[label])])` | every card repeats its label | noise in each page, and a page can still pass any string |
| **`ui.kpis` and `ui.section` read the text by label and by title when the page gives none (chosen)** | two dictionaries, one line in each of the two functions | a text built from the data stays with the page; a card built apart from its `ui.kpis` call is not seen by the test |
| A registry of texts by page and by key | a key to invent for every text | the generic engine CONTRIBUTING.md refuses |

## Decision

- `readings.KPI_HELP`: label of a card -> what the card says. `ui.kpis` gives it to a figure that comes
  without a help. A help that depends on the data is still given with the figure, and wins.
- `readings.SECTION_CAPTIONS`: title of a section -> the line under it. `ui.section` writes it for a
  heading given no caption; a caption that depends on the data is still given.
- A label means one figure, so one help. The Overview shows two figures of the Earned value page under
  words of its own: they are `readings.OVERVIEW_KPI_HELP`, which that page passes as `helps=`.
- Widget tooltips (`help=` of a toggle, a select, a button) and the captions a page writes with
  `st.caption` stay where they are: they describe a control or a state of the page, not a figure.
- `tests/test_where_things_go.py` fails on a fixed help in a `ui.kpis` list or a fixed caption in
  `ui.section` anywhere in `app/`.

## Verification

- Every page of the demo series was rendered before and after: the help of each of its 71 cards and each
  heading and caption are the same, character for character.
- Read in the code, for the cards and headings the demo does not show: of the 110 cards and headings
  written in `app/` before, 69 fixed texts now come from `readings.py`, none changed, and none that had
  no text gained one. Four more cards, built apart from their `ui.kpis` call, were moved by hand.
- `tests/golden/pages.json` is unchanged.
- The new test fails when a fixed help is written back in a page.

## Consequences

- A page holds the texts that depend on its data and no other.
- A card added under a label `KPI_HELP` already knows takes that help without asking: the label has to
  mean the same figure, as the glossary already requires.
- `readings.py` grows by about 200 lines, the pages lose about 220.

## References

- `src/xerscope/analysis/readings.py`, `src/xerscope/app/ui.py` (`kpis`, `section`).
- `tests/test_where_things_go.py` (`test_the_fixed_text_of_a_card_or_a_section_is_in_readings`).
- CONTRIBUTING.md, "Where a change goes".
