"""Layout of a report: which sections, in which order, under which titles, with the planner's own texts.

A layout is a TOML file, as a standard is. It holds no figure: a report is a layout plus one update.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, replace
from importlib import resources

from ..analysis.standards import decode

TEXT = "text"  # the one kind with no figure: a title and the planner's words
TITLES = {  # kind of section -> its title unless the layout gives another, in the order the page lists them
    "attention": "Needs attention",
    "finish": "Finish",
    "code": "Slip by task code",
    "path": "Longest path",
    "commitments": "Commitments of the week",
    "ahead": "Next two weeks",
    "milestones": "Milestones",
    "quality": "Schedule quality",
    "changes": "Changes to the schedule",
    TEXT: "Comments",
}
MAX_SECTIONS = 40  # a file past it is not a report layout
BUILTIN_DIR = resources.files("xerscope.report") / "layouts"
BUILTIN = {"weekly": "Weekly, complete", "management": "Management, short", "delay": "Delay of the week"}


@dataclass(frozen=True)
class Section:
    """One section: its kind (a key of ``TITLES``), its title, the planner's text, and whether it is printed."""

    kind: str
    title: str
    text: str = ""
    shown: bool = True


@dataclass(frozen=True)
class Layout:
    """A report's title, the planner's summary and its sections, in order. Every edit returns a new layout."""

    title: str
    text: str
    sections: tuple[Section, ...]

    @property
    def printed(self) -> tuple[Section, ...]:
        """The sections the report prints."""
        return tuple(section for section in self.sections if section.shown)

    @property
    def own_texts(self) -> list[str]:
        """The summary and comments the planner wrote."""
        texts = [self.text, *(section.text for section in self.sections)]
        return [text for text in texts if text.strip()]

    @property
    def own_words(self) -> list[str]:
        """The texts and titles the planner wrote; the titles xerscope gives are left out."""
        given = {*TITLES.values(), *(title for name in BUILTIN for title in _titles(builtin_layout(name)))}
        return [*self.own_texts, *(title for title in _titles(self) if title.strip() and title not in given)]

    def with_section(self, index: int, **changes) -> Layout:
        """Return the layout with fields of one section changed."""
        sections = list(self.sections)
        sections[index] = replace(sections[index], **changes)
        return replace(self, sections=tuple(sections))

    def moved(self, index: int, step: int) -> Layout:
        """Return the layout with one section moved ``step`` places; unchanged when it would leave the report."""
        target = index + step
        if not 0 <= target < len(self.sections):
            return self
        sections = list(self.sections)
        sections.insert(target, sections.pop(index))
        return replace(self, sections=tuple(sections))

    def with_new_text(self) -> Layout:
        """Return the layout with an empty text section at its end."""
        return replace(self, sections=(*self.sections, Section(TEXT, TITLES[TEXT])))

    def without_texts(self) -> Layout:
        """Return the layout alone, to reuse on another update."""
        return replace(self, text="", sections=tuple(replace(section, text="") for section in self.sections))

    def keeping_texts_of(self, other: Layout) -> Layout:
        """Return this layout with every text ``other`` holds: changing layout loses none.

        A text goes to the section of the same kind (same title too for a text section); one that finds none is
        added at the end.
        """
        sections, orphans = list(self.sections), []
        for written in (section for section in other.sections if section.text.strip()):
            place = next((i for i, section in enumerate(sections) if _is_same_place(section, written)), None)
            if place is None:
                orphans.append(written)
            else:
                sections[place] = replace(sections[place], text=written.text)
        return replace(self, text=other.text or self.text, sections=(*sections, *orphans))


def _titles(layout: Layout) -> list[str]:
    return [layout.title, *(section.title for section in layout.sections)]


def _is_same_place(section: Section, written: Section) -> bool:
    if section.kind != written.kind or section.text.strip():
        return False
    return section.kind != TEXT or section.title == written.title


# --- TOML -----------------------------------------------------------------------------------------------


def _text_of(table: dict, key: str, default: str, where: str) -> str:
    value = table.get(key, default)
    if not isinstance(value, str):
        raise ValueError(f"{where}: {key} must be a text in quotes, got {value!r}")
    return value


def _parse_section(entry: object, where: str) -> Section:
    if not isinstance(entry, dict):
        raise ValueError(f"{where}: expected a [[section]] table, got {entry!r}")
    kind = entry.get("kind")
    if not isinstance(kind, str) or kind not in TITLES:
        raise ValueError(f"{where}: kind must be one of {', '.join(TITLES)}, got {kind!r}")
    shown = entry.get("shown", True)
    if not isinstance(shown, bool):
        raise ValueError(f"{where}: shown must be true or false, got {shown!r}")
    return Section(kind, _text_of(entry, "title", TITLES[kind], where), _text_of(entry, "text", "", where), shown)


def _with_every_kind(sections: list[Section]) -> tuple[Section, ...]:
    """Return the sections, then the kinds the file leaves out, not printed: the page can offer them."""
    present = {section.kind for section in sections} | {TEXT}
    return (*sections, *(Section(kind, title, shown=False) for kind, title in TITLES.items() if kind not in present))


def loads_layout(text: str | bytes, name: str = "layout.toml") -> Layout:
    """Read a layout; every error is a ValueError that names the file and the section."""
    try:
        data = tomllib.loads(decode(text) if isinstance(text, bytes) else text)
    except UnicodeDecodeError:
        raise ValueError(f"{name}: not a text file") from None
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{name}: invalid TOML: {error}") from None
    except RecursionError:  # thousands of nested inline tables: tomllib recurses once per level
        raise ValueError(f"{name}: TOML too deeply nested") from None
    head, entries = data.get("report"), data.get("section", [])
    if not isinstance(head, dict):
        raise ValueError(f"{name}: needs a [report] table with a title")
    if not isinstance(entries, list) or not entries or len(entries) > MAX_SECTIONS:
        raise ValueError(f"{name}: needs 1 to {MAX_SECTIONS} [[section]] tables")
    sections = [_parse_section(entry, f"{name}: section {number}") for number, entry in enumerate(entries, 1)]
    figures = [section.kind for section in sections if section.kind != TEXT]
    if repeated := sorted({kind for kind in figures if figures.count(kind) > 1}):
        raise ValueError(f"{name}: section given twice: {', '.join(repeated)}")
    title = _text_of(head, "title", "Schedule report", f"{name}: [report]")
    return Layout(title, _text_of(head, "text", "", f"{name}: [report]"), _with_every_kind(sections))


def _quoted(text: str) -> str:
    """Return ``text`` as a TOML basic string: JSON's escapes, and DEL, which TOML refuses bare."""
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


def dumps_layout(layout: Layout) -> str:
    """Return the layout as TOML; ``loads_layout`` reads it back unchanged."""
    lines = ["[report]", f"title = {_quoted(layout.title)}", f"text = {_quoted(layout.text)}"]
    for section in layout.sections:
        lines += ["", "[[section]]", f"kind = {_quoted(section.kind)}", f"title = {_quoted(section.title)}"]
        lines += [f"text = {_quoted(section.text)}"] if section.text else []
        lines += [] if section.shown else ["shown = false"]
    return "\n".join(lines) + "\n"


def builtin_layout(name: str) -> Layout:
    """One of the layouts of ``BUILTIN``."""
    return loads_layout((BUILTIN_DIR / f"{name}.toml").read_text(encoding="utf-8"), f"{name}.toml")
