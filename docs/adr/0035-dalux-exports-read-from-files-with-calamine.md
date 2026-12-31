# ADR-0035: Dalux exports read from files on disk, columns by title, with python-calamine

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-21 |
| Scope | `src/xerscope/dalux/`, `src/xerscope/cli.py` (`dalux`), `pyproject.toml`, `uv.lock` |
| Sources | the maintainer's decisions of 2026-12-21 (exports only, no API; Dalux's own columns; the workflow is the trade); Dalux help, "How to export data from Field" (the Excel export holds the columns shown in the list) and "Build release notes 2025.7" (a total row and the status colour enter the export), both read as search extracts only; PyPI, python-calamine 0.11.0 (licence, wheels) |

## Context

An XER says an activity is finished; site records say whether anything is still open in the room. Dalux
holds those records and exports its lists to Excel. The columns of the file are those the user shows, under
the titles of the user's language, so neither their order nor their names can be fixed in the code. The
file also holds names of people. xerscope reads no XLSX today.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Dalux's API | a key per company, network access | data over the network, against ADR-0024; refused by the maintainer |
| CSV only | no dependency | the user saves each export again from Excel; separator and encoding vary |
| openpyxl | two pure Python packages | its documentation advises defusedxml against XML attacks: a third one |
| **python-calamine (chosen)** | one package without Python dependency, MIT | native code (Rust), a beta by its own classifier |

## Decision

- **Files only.** `read_dalux_export` reads an XLSX on disk; nothing goes over the network.
- **Columns by title.** `columns.toml` links each field to a title, compared without case, accents or extra spaces.
  Room, subject and status are required: without one the file is refused and the title named. An optional
  column missing leaves its field empty, with a warning. A title present twice is refused.
- **Nothing guessed.** A status listed neither as open nor as closed is unknown, never closed. A date no
  format reads is empty. A row with neither room nor status is no item (the total row). Each is said.
- **Only the mapped columns are kept**, and the command prints counts, never the text of an item.
- **The export date** is the YYYY-MM-DD in the name of the file, else of its folder.
- **The creation date, not the deadline.** `created` is the only date read (the maintainer's choice).
- **Bounds.** The archive is checked before it is read: 500 MB unpacked, every checksum right. calamine fills
  every cell between the corners a sheet names, and copies a shared text into each cell that shows it: 1 kB of
  file can ask for gigabytes, and an allocation that fails ends the process, every session with it. So
  `dalux/archive.py` counts in the XML first, all parts together: 5 million cells, 50 million characters of
  text written in the parts and 50 million shown by cells through shared texts. 20 million XML elements at most,
  counted as they open: each costs a call, and the file is refused at the first one past the bound. The text counted is every value,
  numbers included, and whatever else stands between two tags, except the blanks that indent the XML outside every
  value. A character costs up to 8 bytes while the file is read (measured on inline texts holding an emoji:
  0.5 GB at the bound, 1.6 GB at 190 million). Comments, attributes and the blanks between elements are no text:
  only the 500 MB bound on the unpacked size limits them (400 MB of comment or of blanks, 390 kB of file, take
  0.9 GB; of one attribute, 1.3 GB, measured). It hands calamine only the parts it counted. Several sheet names
  may point to one part, so `dalux/reader.py` converts one sheet at a time and applies the same bounds to the sheets
  as read. After the sheet that holds the list, the others are searched for a second one, which is said and not read;
  a bound met then refuses nothing and is said. A column file has 20 date formats at most, each one checked.

## Consequences

Positive: an export is read as Dalux wrote it; another language or view is a column file, not a change of
code; the reader imports nothing of xerscope, so replacing the library touches one module.

Negative: a native dependency to keep up to date. Three titles and every status are provisional until a real
export is read ([backlog.md](../backlog.md), Dalux exports).

## Verification

`tests/test_dalux_reader.py`, on workbooks built in code (`tests/xlsxkit.py`); the wheels of
python-calamine 0.11.0 on PyPI cover CPython 3.11 to 3.14 on Windows x64 and manylinux x86-64 and arm64.

## References

- `src/xerscope/dalux/columns.py`, `src/xerscope/dalux/reader.py`, `src/xerscope/dalux/columns.toml`.
- Related: ADR-0024 (local first), ADR-0026 (pinned supply chain), ADR-0014 (no real schedule in the repository).
