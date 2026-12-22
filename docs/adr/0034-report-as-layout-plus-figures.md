# ADR-0034: The report is a layout file plus the figures of one update, edited in native widgets

| | |
|---|---|
| Status | Proposed (implemented on its branch; Accepted when the maintainer merges it) |
| Date | 2026-12-22 |
| Scope | `src/xerscope/report/`, `src/xerscope/app/views/report.py`, `src/xerscope/cli.py` (`report`), `tests/test_report.py`, [docs/report.md](../report.md) |
| Sources | none settles a report's content; each section names the source of its analysis |

## Context

A planner sends a report each week. It must be built and commented by someone who does not program, reused
from week to week, and stay defensible: a figure in it is the one xerscope calculates.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Word or PDF written by a library | a new dependency | the figures can be typed over in Word; a PDF cannot be commented in the app |
| An editor in the HTML file itself (the prototype) | about 60 lines of JavaScript | the Content-Security-Policy of the remote stack forbids inline scripts in the app; a second language to maintain |
| **A TOML layout, one Python function per section, Streamlit widgets to edit, one HTML file out (chosen)** | one package | PDF through the browser's print |

## Decision

- `Layout` holds the planner's part (order, titles, texts), `Figures` the calculated part. `render` joins them.
- The layout is a TOML file, as the standards are; it carries the texts too, so a draft can be put aside.
- Changing layout or moving a section never drops a text.
- The planner's words print beside a line, so a reader tells them from the calculated ones.
- The sentences are rules on the figures. No language model writes them (ADR-0020).
- Anonymous exports apply: names are replaced, and a planner's text that holds a value of the files is refused.

## Consequences

- No new dependency. The file is about 5 MB: it carries the chart library, to open offline.
- Nothing is stored on the server: a draft not downloaded is lost with the session.
- The menu shows every page (`expanded=True`): folded, it hid the last ones.

## Verification

`tests/test_report.py`: a layout read back unchanged, a hand-counted week, the demo's figures against the pages',
escaping, anonymization, and the page's edits.
