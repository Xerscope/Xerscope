# ADR-0040: One menu of six sections in the sidebar, their pages as tabs

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-23 |
| Scope | `src/xerscope/app/streamlit_app.py`, `src/xerscope/app/ui.py` (`page_menu`, `section_tabs`), `src/xerscope/app/views/overview.py` |
| Sources | WCAG 2.2, 1.3.1 (the menu's markup) and 3.2.3 (the same navigation on every page) |

## Context

Fourteen pages were in four menus of a top bar. Under 768 px Streamlit moved them into the sidebar, in a list whose
titles are not list items, so the app hid that one and drew its own: two menus to keep alike. The opening page gave
nine figures and two tables of the same weight, and not what to read first.

## Decision

- **Six sections, in the order a schedule is read**: Overview, Schedule, Changes, Progress, Quality, Reports. The
  entry opens the first page of the section; its pages are tabs above the page.
- **`st.navigation(position="hidden")`** declares the pages and their addresses, which do not change;
  `st.page_link` draws the menu and the tabs, one menu at every width.
- **Overview answers, then points**: its title is the finish and the days lost; "To look at" lists the finish that
  went later, the PPC and the SPI under the report's thresholds and the P6 checks that fail, each with the page that
  explains it. The scores and the table of updates are folded.

## Options considered

| Option | Limit |
|---|---|
| The top bar (before) | a second menu for narrow screens; a page is two clicks away and out of sight |
| Streamlit's own sidebar menu | fourteen entries in sight, and the list markup axe-core reports |
| `st.tabs` inside one page per section | every tab runs at each rerun, the slowest page included |
| **Hidden navigation, own links (chosen)** | the current entry is told by bold text and, for a screen reader, in words: `st.page_link` sets no `aria-current` |

## Consequences

- The sidebar stays open on a desktop: the page is 280 px narrower until it is folded.
- "To look at" recalculates nothing, as every opening page: splitting the week between progress and replanning takes
  1.7 s on 4,000 tasks and would hold the next click. Delay analysis does it.

## Verification

- `tests/test_app.py`: every page in one section only, the tabs of each section, the title and the list of Overview.
- `scripts/gantt_check.py`, `menu_and_tabs`; `scripts/accessibility.py` on every page, both themes, two widths.
