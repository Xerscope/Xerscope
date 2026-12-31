"""Layout of a report: which sections, in which order, under which titles, with the planner's own texts.

A layout is a TOML file, as a standard is. It holds no figure: a report is a layout plus one update.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, replace
from importlib import resources

from ..analysis.quality.standards import decode

TEXT = "text"  # the one kind with no figure: a title and the planner's words
WEEK_TITLES = {  # kind of section -> its title unless the layout gives another, in the order the page lists them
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
MONTH_TITLES = {
    "attention": "Needs attention",
    "finish": "Finish, week by week",
    "code": "Slip by task code, week by week",
    "milestones": "Milestones",
    "progress": "Progress",
    "commitments": "Commitments of the month",
    "late": "Late against the latest dates",
    "path": "Longest path",
    "changes": "Changes to explain",
    "ahead": "Next month",
    "quality": "Schedule quality",
    TEXT: "Comments",
}
TITLES = {"week": WEEK_TITLES, "month": MONTH_TITLES}  # period -> the sections it offers
MAX_SECTIONS = 40  # a file past it is not a report layout
MAX_REASONS = 5000
BUILTIN_DIR = resources.files("xerscope.report") / "layouts"
BUILTIN = {  # period -> its layouts, the first one being where the page starts
    "week": {"weekly": "Weekly, complete", "management": "Management, short", "delay": "Delay of the week"},
    "month": {
        "monthly": "Monthly, complete",
        "monthly_short": "Management, short",
        "monthly_delay": "Delay of the month",
    },
}
LAYOUT_NAMES = [name for names in BUILTIN.values() for name in names]


@dataclass(frozen=True)
class Section:
    """One section: its kind (a key of its period's ``TITLES``), its title, the planner's text, if it is printed."""

    kind: str
    title: str
    text: str = ""
    shown: bool = True


@dataclass(frozen=True)
class Layout:
    """A report's title, the planner's summary and its sections, in order. Every edit returns a new layout.

    ``period``: "week" or "month". ``reasons``: why each change of the month was made, as (change, reason), the
    change named as ``month.change_names`` does: no task in it.
    """

    title: str
    text: str
    sections: tuple[Section, ...]
    period: str = "week"
    reasons: tuple[tuple[str, str], ...] = ()

    @property
    def printed(self) -> tuple[Section, ...]:
        """The sections the report prints."""
        return tuple(section for section in self.sections if section.shown)

    @property
    def own_texts(self) -> list[str]:
        """The summary, comments and reasons the planner wrote."""
        texts = (self.text, *(section.text for section in self.sections), *(reason for _change, reason in self.reasons))
        return [text for text in texts if text.strip()]

    @property
    def own_words(self) -> list[str]:
        """The texts and titles the planner wrote; the titles xerscope gives are left out."""
        given = {title for titles in TITLES.values() for title in titles.values()}
        given |= {title for name in LAYOUT_NAMES for title in _titles(builtin_layout(name))}
        return [*self.own_texts, *(title for title in _titles(self) if title.strip() and title not in given)]

    def with_section(self, index: int, **changes) -> Layout:
        """Return the layout with fields of one section changed."""
        sections = list(self.sections)
        sections[index] = replace(sections[index], **changes)
        return replace(self, sections=tuple(sections))

    def with_reasons(self, reasons: dict[str, str]) -> Layout:
        """Return the layout with these reasons added or changed; an emptied one is dropped."""
        merged = {**dict(self.reasons), **reasons}
        return replace(self, reasons=tuple((change, reason) for change, reason in merged.items() if reason.strip()))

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
        return replace(self, sections=(*self.sections, Section(TEXT, WEEK_TITLES[TEXT])))

    def without_texts(self) -> Layout:
        """Return the layout alone, to reuse on another update."""
        sections = tuple(replace(section, text="") for section in self.sections)
        return replace(self, text="", sections=sections, reasons=())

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
        text, reasons = other.text or self.text, other.reasons or self.reasons
        return replace(self, text=text, sections=(*sections, *orphans), reasons=reasons)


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


def _parse_section(entry: object, titles: dict[str, str], where: str) -> Section:
    if not isinstance(entry, dict):
        raise ValueError(f"{where}: expected a [[section]] table, got {entry!r}")
    kind = entry.get("kind")
    if not isinstance(kind, str) or kind not in titles:
        raise ValueError(f"{where}: kind must be one of {', '.join(titles)}, got {kind!r}")
    shown = entry.get("shown", True)
    if not isinstance(shown, bool):
        raise ValueError(f"{where}: shown must be true or false, got {shown!r}")
    return Section(kind, _text_of(entry, "title", titles[kind], where), _text_of(entry, "text", "", where), shown)


def _parse_reason(entry: object, where: str) -> tuple[str, str]:
    if not isinstance(entry, dict):
        raise ValueError(f"{where}: expected a [[reason]] table, got {entry!r}")
    return _text_of(entry, "change", "", where), _text_of(entry, "text", "", where)


def _period_of(head: dict, name: str) -> str:
    period = head.get("period", "week")
    if not isinstance(period, str) or period not in TITLES:
        raise ValueError(f"{name}: [report]: period must be one of {', '.join(TITLES)}, got {period!r}")
    return period


def _with_every_kind(sections: list[Section], titles: dict[str, str]) -> tuple[Section, ...]:
    """Return the sections, then the kinds the file leaves out, not printed: the page can offer them."""
    present = {section.kind for section in sections} | {TEXT}
    return (*sections, *(Section(kind, title, shown=False) for kind, title in titles.items() if kind not in present))


def _parse_toml(text: str | bytes, name: str) -> dict:
    """Return the file's tables; a file that is not TOML is a ValueError that names it."""
    try:
        return tomllib.loads(decode(text) if isinstance(text, bytes) else text)
    except UnicodeDecodeError:
        raise ValueError(f"{name}: not a text file") from None
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{name}: invalid TOML: {error}") from None
    except RecursionError:  # thousands of nested inline tables: tomllib recurses once per level
        raise ValueError(f"{name}: TOML too deeply nested") from None


def _parse_sections(entries: object, titles: dict[str, str], name: str) -> list[Section]:
    """Return the sections of a file, 1 to ``MAX_SECTIONS``; only a text section can appear twice."""
    if not isinstance(entries, list) or not entries or len(entries) > MAX_SECTIONS:
        raise ValueError(f"{name}: needs 1 to {MAX_SECTIONS} [[section]] tables")
    sections = [_parse_section(entry, titles, f"{name}: section {number}") for number, entry in enumerate(entries, 1)]
    figures = [section.kind for section in sections if section.kind != TEXT]
    if repeated := sorted({kind for kind in figures if figures.count(kind) > 1}):
        raise ValueError(f"{name}: section given twice: {', '.join(repeated)}")
    return sections


def loads_layout(text: str | bytes, name: str = "layout.toml") -> Layout:
    """Read a layout; every error is a ValueError that names the file and the section."""
    data = _parse_toml(text, name)
    head = data.get("report")
    if not isinstance(head, dict):
        raise ValueError(f"{name}: needs a [report] table with a title")
    period = _period_of(head, name)
    sections = _parse_sections(data.get("section", []), TITLES[period], name)
    written = data.get("reason", [])
    if not isinstance(written, list) or len(written) > MAX_REASONS:
        raise ValueError(f"{name}: needs at most {MAX_REASONS} [[reason]] tables")
    reasons = tuple(_parse_reason(entry, f"{name}: reason {number}") for number, entry in enumerate(written, 1))
    title = _text_of(head, "title", "Schedule report", f"{name}: [report]")
    text = _text_of(head, "text", "", f"{name}: [report]")
    return Layout(title, text, _with_every_kind(sections, TITLES[period]), period, reasons)


def _quoted(text: str) -> str:
    """Return ``text`` as a TOML basic string: JSON's escapes, and DEL, which TOML refuses bare."""
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


def dumps_layout(layout: Layout) -> str:
    """Return the layout as TOML; ``loads_layout`` reads it back unchanged."""
    lines = ["[report]", f"title = {_quoted(layout.title)}", f"text = {_quoted(layout.text)}"]
    lines += [f"period = {_quoted(layout.period)}"]
    for section in layout.sections:
        lines += ["", "[[section]]", f"kind = {_quoted(section.kind)}", f"title = {_quoted(section.title)}"]
        lines += [f"text = {_quoted(section.text)}"] if section.text else []
        lines += [] if section.shown else ["shown = false"]
    for change, reason in layout.reasons:
        lines += ["", "[[reason]]", f"change = {_quoted(change)}", f"text = {_quoted(reason)}"]
    return "\n".join(lines) + "\n"


def builtin_layout(name: str) -> Layout:
    """One of the layouts of ``BUILTIN``."""
    return loads_layout((BUILTIN_DIR / f"{name}.toml").read_text(encoding="utf-8"), f"{name}.toml")
