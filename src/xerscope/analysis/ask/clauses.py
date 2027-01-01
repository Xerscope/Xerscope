"""Clauses made of several words: comparisons ("float < 10 d", "durée supérieure à 20 jours",
"marge nulle") and dates ("starting next week", "finissent avant fin décembre", "due this
month", "between 01/11 and 30/11").

Dates count from the update's data date (``Vocabulary.data_date``): a week is the ISO week
(Monday to Monday) holding it, a month the calendar month. Every date is a half-open range
[from, to): before X = [-, X.from), after X = [X.to, -), by X = [-, X.to), since X =
[X.from, -), in / on X = [X.from, X.to). A numeric date is day/month (31/12), as the page
writes dates; a missing year is the one nearest the data date, except at the end of a range
("between 15/12 and 15/01") when that date falls before the range's start: the end is then the
first such date after the start.

A range is "between A and B", or A "to" B ("au", "à", "until", "jusqu'au"), with or without
"du", "de", "from" or an article before A: [A.from, B.to). An end is a day, a month, the end or
the beginning of a month, or a period ("this week"); a number alone as A ("3 au 12 mars") takes
the month and the year of B, then a day, and only first in the sentence or after "du", "from",
an article or the verb ("lot 3 au 12 mars" is no range). A range that is none, an end being no date (31/02) or B
before A ("du 28 au 3 mars"), filters no date: the words of both ends are named as left out.

A number may set its thousands apart by spaces, and by nothing else ("1 000 h", SI Brochure
5.4.4); a comma is a decimal one, so "1,000 h" is one hour. A date of December 9999 is not read
(its period would end past the calendar), nor 29 February without a year when no year next to the
data date has it: its month is then read alone, the day and the preposition left out."""

from __future__ import annotations

import re
from contextlib import suppress
from dataclasses import dataclass, field

import pandas as pd

from .grammar import And, Atom, Expr

Item = tuple[int, str, object]
PARTS = {"measure", "cmp", "sign", "unit", "anchor", "prep", "period", "month", "edge", "between"}
DAY = pd.Timedelta(days=1)
OPENERS = ("du", "de", "la", "les", "the", "l")  # before a range: no phrase of the grammar
JOINERS = ("to", "au", "a")  # between its ends, when an end stands on each side


def raw(token: str) -> tuple[str, object] | None:
    """A token no phrase holds that a clause may use: a number, or a date."""
    if re.fullmatch(r"-?\d+(?:[.,]\d+)?", token):
        return "num", float(token.replace(",", "."))
    if match := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", token):
        year, month, day = map(int, match.groups())
        return "day", (day, month, year)
    if match := re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", token):
        day_text, month_text, year_text = match.groups()
        full_year = None if year_text is None else int(year_text) + (2000 if len(year_text) == 2 else 0)
        return "day", (int(day_text), int(month_text), full_year)
    return None


@dataclass(frozen=True)
class _End:
    """One end of a range as said: its span (None: no date), or a day number alone."""

    span: tuple | None
    number: float | None = None
    parts: tuple[tuple[int, int, str, object], ...] = ()


@dataclass
class Composer:
    """Reads the clause parts the lexer found, in sentence order, into ``x`` items; a part left
    alone goes back to the file's labels ("en" of "mise en service", "fin" of a name) and, if
    nothing reads it there, is a word left out."""

    tokens: list[str]
    parts: list[tuple[int, int, str, object]]  # (index, size, kind, value), sorted
    data_date: pd.Timestamp | None
    sentence: str  # folded: the tokens drop what stands between two numbers
    at: int = 0
    out: list[Item] = field(default_factory=list)
    used: set[int] = field(default_factory=set)  # raw tokens a clause took
    freed: set[int] = field(default_factory=set)  # tokens of parts left alone, for the file's labels
    end: int | None = None  # the token after the clause's last part: the next part must start there
    instant: pd.Timestamp | None = None  # "fin décembre" / "début janvier": the edge itself, for before / after
    has_year: bool = False  # the last date read was written with its year
    assumed_year: int | None = None  # the year a date written without one takes, when not the nearest

    def run(self) -> tuple[list[Item], set[int], set[int]]:
        while self.at < len(self.parts):
            start, self.end, self.instant = self.at, None, None
            used_before = set(self.used)
            kind = self.parts[start][2]
            done = self._comparison() if kind in ("measure", "sign") else self._date() if kind in DATE_START else False
            if not done:
                self.at, self.used = start, used_before  # a clause that does not hold takes nothing
                self._leave()
        return self.out, self.used, self.freed

    # --- reading -----------------------------------------------------------------------------

    def _peek(self, offset: int = 0) -> tuple[int, int, str, object] | None:
        index = self.at + offset
        return self.parts[index] if index < len(self.parts) else None

    def _next(self, *kinds: str) -> object:
        """The next part's value when it is one of ``kinds`` and follows the current one; else None."""
        part = self._peek()
        if part is None or part[2] not in kinds or (self.end is not None and part[0] != self.end):
            return None
        index, _, kind, value = self._take()
        if kind in ("num", "day"):
            self.used.add(index)
        return True if value is None else value

    def _take(self) -> tuple[int, int, str, object]:
        part = self.parts[self.at]
        self.at += 1
        self.end = part[0] + part[1]
        return part

    def _emit(self, index: int, expr: Expr) -> bool:
        self.out.append((index, "x", expr))
        return True

    def _leave(self) -> None:
        """The current part alone: a status for a date anchor that is one; any other clause part
        is freed for the file's labels; operators and expressions pass through."""
        index, size, kind, value = self._take()
        if kind not in PARTS and kind not in ("num", "day"):
            self.out.append((index, kind, value))
        elif kind == "anchor" and value[1] is not None:
            self.out.append((index, "x", value[1]))
        elif kind in PARTS:
            self.freed.update(range(index, index + size))

    # --- comparisons ---------------------------------------------------------------------------

    def _comparison(self) -> bool:
        """measure cmp number [unit] | measure sign | sign measure | measure between n and n."""
        index, _, kind, value = self._take()
        if kind == "sign":
            measure = self._next("measure")
            return measure is not None and self._emit(index, _compare(measure, value, 0.0, None))
        if (sign := self._next("sign")) is not None:
            return self._emit(index, _compare(value, sign, 0.0, None))
        if (op := self._next("cmp")) is not None:
            quantity = self._quantity(value)
            return quantity is not None and self._emit(index, _compare(value, op, *quantity))
        if self._next("between") is not None:
            low, joined, high = self._quantity(value), self._next("and"), self._quantity(value)
            if low is None or joined is None or high is None:
                return False
            unit = high[1] if low[1] is None else low[1]
            return self._emit(index, And((_compare(value, ">=", low[0], unit), _compare(value, "<=", high[0], unit))))
        return False

    def _quantity(self, measure: str) -> tuple[float, str | None] | None:
        """A number and its unit (None: the measure's own); None for a unit the measure refuses."""
        number = self._number()
        if number is None:
            return None
        unit = self._next("unit")
        allowed = ("%",) if measure == "pct" else ("d", "h")
        return None if unit is not None and unit not in allowed else (number, unit)

    def _number(self) -> float | None:
        """Return the number said here, its groups of three digits set apart by spaces read as one."""
        number = self._next("num")
        if not isinstance(number, float):
            return None
        last = self.parts[self.at - 1][0]
        digits = self.tokens[last]
        if not re.fullmatch(r"-?[1-9]\d{0,2}", digits):
            return number
        while not re.search(r"[.,]", digits) and last + 1 < len(self.tokens):  # decimals end the number
            group = self.tokens[last + 1]
            is_spaced = re.search(rf"(?<![\d.,]){self.tokens[last]} {group}(?!\d)", self.sentence)
            if not re.fullmatch(r"\d{3}([.,]\d+)?", group) or not is_spaced or self._next("num") is None:
                break
            last += 1
            digits += group
        return float(digits.replace(",", "."))

    # --- dates ---------------------------------------------------------------------------------

    def _date(self) -> bool:
        index, _, kind, value = self.parts[self.at]
        column = "active"
        if kind == "anchor":
            self._take()
            column = value[0]
        span = self._range()
        if span == ():  # refused: a status said before it stays
            if kind == "anchor" and value[1] is not None:
                self.out.append((index, "x", value[1]))
            return True
        span = span or self._period() or self._prepositioned() or self._point()
        return span is not None and self._emit(index, Atom("date", (column, *span)))

    def _period(self) -> tuple | None:
        period = self._next("period")
        if period is None or self.data_date is None:
            return None
        unit, offset = period
        if unit == "week":
            monday = self.data_date.normalize() - pd.Timedelta(days=self.data_date.weekday())
            start = monday + pd.Timedelta(weeks=offset)
            return start, start + pd.Timedelta(weeks=1)
        start = (self.data_date.normalize().replace(day=1) + pd.DateOffset(months=offset)).normalize()
        return start, start + pd.DateOffset(months=1)

    def _prepositioned(self) -> tuple | None:
        prep = self._next("prep")
        if prep is None:
            return None
        point = self._period() or self._point()  # "by next week" as "by 31/12": a week or a month is a date
        if point is None:
            return None
        low, high = point
        if self.instant is not None:  # before / after the end of a month: the edge, not its last day
            low = high = self.instant
        return {"before": (None, low), "after": (high, None), "by": (None, high), "since": (low, None)}.get(prep, point)

    def _range(self) -> tuple | None:
        """Return [from, to) of a range; None when the words are no range, which then takes nothing;
        () when they are a range that is none, its ends left to be named."""
        at, end, used = self.at, self.end, set(self.used)
        ends = self._two_ends()
        if ends is None:
            self.at, self.end, self.used, self.instant = at, end, used, None
            return None
        span = self._span_of(*ends)
        if span == ():
            self.used = used
        return span

    def _two_ends(self) -> tuple[_End, _End, tuple[int, int | None]] | None:
        """Return the two ends of a range as said and where the second starts; None when the words are no range."""
        between = self._next("between") is not None
        if not between:
            self._opener()
        first = self._first_end(between)
        if first is None:
            return None
        joined = self._next("and") is not None if between else self._has_joiner()
        if not joined:
            return None
        second_start = self.at, self.end
        last = self._one_end()
        if last is None or last.number is not None:
            return None
        return first, last, second_start

    def _first_end(self, between: bool) -> _End | None:
        """Return the end that opens a range; None when none stands here."""
        first = self._one_end()
        if first is None or first.number is None or between or self._can_open_a_range(first):
            return first
        return None  # "lot 3 au 12 mars" is lot 3 as at 12 March

    def _span_of(self, first: _End, last: _End, second_start: tuple[int, int | None]) -> tuple:
        """Return [from, to) from the two ends of a range; () when they make none, their words then freed."""
        if first.number is not None:
            span = self._day_in_month_of(int(first.number), last)
        else:
            span = first.span
            if span is not None:
                self.at, self.end = second_start
                last = self._range_end(span[0])
        if span is None or last is None or last.span is None or last.span[1] <= span[0]:
            self._free(first, last)
            return ()
        return span[0], last.span[1]

    def _day_in_month_of(self, number: int, last: _End) -> tuple | None:
        """Return the day ``number`` of the month and year of the second end ("3 au 12 mars")."""
        if not last.span:
            return None
        day = last.span[0]
        return self._day(number, day.month, day.year)

    def _free(self, first: _End, last: _End | None) -> None:
        """Free the words of both ends of a range that is none, to be named as left out."""
        for index, size, _, _ in (*first.parts, *(last.parts if last else ())):
            self.freed.update(range(index, index + size))

    def _range_end(self, start: pd.Timestamp) -> _End | None:
        """The end that closes a range opened at ``start``. Written without a year and nearest the
        data date before ``start`` ("between 15/12 and 15/01" read in June), it is read again in the
        year of ``start``, then in the next one: the first such date after the start."""
        at, end = self.at, self.end
        last = self._one_end()
        years = [] if last is None or self.has_year else [start.year, start.year + 1]
        for year in years:
            if last is None or last.span is None or last.span[1] > start:
                break
            self.at, self.end, self.assumed_year = at, end, year
            last = self._one_end()
        self.assumed_year = None
        return last

    def _one_end(self) -> _End | None:
        """One end of a range, with the "le" French writes before a day ("entre le 01/11 et le
        30/11"): the lexer reads it as the preposition "in", which bounds nothing inside a range."""
        article = self._peek()
        if article is not None and article[2] == "prep" and article[3] == "in":
            self._next("prep")
        before, self.has_year = self.at, False
        span = self._period() or self._point()
        parts = tuple(self.parts[before : self.at])
        kinds = {part[2] for part in parts}
        if kinds == {"num"}:
            return _End(None, parts[0][3], parts)  # type: ignore[arg-type]
        return _End(span, parts=parts) if kinds & {"day", "month", "period"} else None

    def _opener(self) -> None:
        """Pass the word that opens a range: "du", "de", "from", an article."""
        if self.end is not None and self._has_next_word(OPENERS):
            return
        following = self._peek()
        if following is not None and following[2] == "prep" and self._said(following) in ("from", "from the", "le"):
            self._next("prep")

    def _can_open_a_range(self, end: _End) -> bool:
        """Return whether a number alone stands where a day opens a range: first in the sentence, or after "du",
        "from", an article or the verb that names the date."""
        index = end.parts[0][0]
        if index == 0 or self.tokens[index - 1] in (*OPENERS, "from", "le"):
            return True
        return any(kind == "anchor" and start + size == index for start, size, kind, _ in self.parts)

    def _has_joiner(self) -> bool:
        """Take the word that joins the two ends of a range; return whether one stood there."""
        if self._has_next_word(JOINERS):
            return True
        following = self._peek()
        is_until = (
            following is not None
            and following[2] == "prep"
            and self._said(following) in ("until", "jusqu au", "jusqu a")
        )
        return is_until and self._next("prep") is not None

    def _has_next_word(self, words: tuple[str, ...]) -> bool:
        """Take the token after the last part when it is one of ``words``; return whether it was."""
        if self.end is None or self.end >= len(self.tokens) or self.tokens[self.end] not in words:
            return False
        self.end += 1
        return True

    def _said(self, part: tuple[int, int, str, object]) -> str:
        return " ".join(self.tokens[part[0] : part[0] + part[1]])

    def _point(self) -> tuple | None:
        """A day, a month, the end or the beginning of a month: [from, to)."""
        if (day := self._next("day")) is not None:
            return self._day(*day)
        edge = self._next("edge")
        number = self._next("num") if edge is None else None
        month = self._next("month")
        if month is None:
            return None
        if number is None and edge is None:
            number = self._next("num")
        year = self._year(number)
        if number is not None and number >= 1900:  # "décembre 2026"
            number = None
        return self._month(month, edge, number, year)

    def _year(self, number) -> float | None:
        """A year after the day ("31 décembre 2026", "december 31 2026"), or after the month."""
        if number is not None and number >= 1900:
            return number
        part = self._peek()
        if part and part[2] == "num" and part[3] >= 1900:
            return self._next("num")
        return None

    def _month(self, month: int, edge, day, year) -> tuple | None:
        if day is not None:
            return self._day(int(day), month, None if year is None else int(year))
        first = self._dated(1, month, None if year is None else int(year))
        if first is None:
            return None
        after = first + pd.DateOffset(months=1)
        if edge == "end":
            self.instant = after
            return after - DAY, after
        if edge == "begin":
            self.instant = first
            return first, first + DAY
        return first, after

    def _day(self, day: int, month: int, year: int | None) -> tuple | None:
        start = self._dated(day, month, year)
        return None if start is None else (start, start + DAY)

    def _dated(self, day: int, month: int, year: int | None) -> pd.Timestamp | None:
        """The date; without a year, the one nearest the data date (a year before, the same, after),
        or the one of ``assumed_year`` when a range's end is read again."""
        self.has_year = year is not None
        year = self.assumed_year if year is None else year
        if year is not None:
            years = [year]
        elif self.data_date is not None:
            years = [self.data_date.year + offset for offset in (-1, 0, 1)]
        else:
            return None
        dates = []
        for each in years:
            with suppress(ValueError, OverflowError):  # 31/02, month 13, 29/02 of a common year, ten digits
                dates.append(pd.Timestamp(year=each, month=month, day=day))
        dates = [date for date in dates if (date.year, date.month) != (9999, 12)]
        if year is not None:
            return dates[0] if dates else None
        return min(dates, key=lambda date: abs(date - self.data_date), default=None)


DATE_START = {"anchor", "period", "prep", "between", "month", "edge", "day", "num"}


def _compare(measure: str, op: str, number: float, unit: str | None) -> Atom:
    """measure op number unit; a number without unit is in working days (% for % complete)."""
    return Atom("cmp", (measure, op, number, unit or ("%" if measure == "pct" else "d")))
