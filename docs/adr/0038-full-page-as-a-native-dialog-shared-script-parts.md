# ADR-0038: The full page is a native dialog, and the two components share their script parts

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-22 |
| Scope | `src/xerscope/viz/page_cover.js`, `dom.js`, `pan_zoom.js`, `long_press.js`, `trace_request.js`, `src/xerscope/viz/gantt.py` (`component_assets`), `src/xerscope/app/views/gantt.py` |
| Sources | HTML Living Standard, `dialog.showModal()` (top layer, inert page, `cancel` on Esc); WCAG 2.2, 2.1.1, 2.1.2 and 2.5.1 |

## Context

The Gantt and Trace Logic each had their own full screen, made of a fixed position and a z-index. The page's own
widgets, which Streamlit draws in later layers, stayed over the chart, and the keyboard went on into the covered
page. The two scripts, one closure of 1,380 lines and one of 400, copied each other's helpers.

## Decision

- **Full page = `<dialog>` opened with `showModal()`**, one file for both components. The browser puts it over
  everything, makes the page under it inert and gives Esc to the topmost dialog only: Trace Logic over a
  chart in full screen closes first.
- **One file, one subject**, joined into the component's single module by `component_assets`. Streamlit takes
  one script per component: no bundler, no new dependency.
- **A gesture always has a button**: the long press opens what "Open Trace Logic" opens, the drag and the wheel
  what the move buttons of Trace Logic, the arrow keys, `+`, `-` and Fit do.
- **All the logic is drawn.** Trace Logic showed twelve tasks a level and counted the others; it now draws
  them all and folds a crowded level into columns.

## Options considered

| Option | Limit |
|---|---|
| Fixed position and z-index | the page's widgets come over it; focus and Esc by hand |
| The browser's Fullscreen API | leaves the window, asks for a gesture, and only one element at a time |
| A bundler and ES modules | a build step and its supply chain for 13 short files |
| **A native dialog, files joined (chosen)** | names are shared by the joined files: one name, one meaning |

## Consequences

- `scripts/gantt_check.py` checks it in a browser, both themes, desktop and phone: nothing of the page over the
  chart, the keyboard kept inside, Esc one layer at a time (`full_screen`, `trace_logic`).
- 300 predecessors are placed in under a second (synthetic schedule of 4,000 tasks).
- The Streamlit rerun keeps the dialog open: it belongs to the component's element, which is kept.
