"""The Gantt's scales and sideways scroll in a browser: what gantt.js lays out is what the page shows.

Starts the app on the demo series (scripts/accessibility.py: demo_app), reads it, opens the Gantt page and, on
a desktop and a phone, in the light and the dark theme, checks: the four scales (Project fits with no scroll,
the others scroll, no two ticks overlap); the upper tier names the year or month wherever the timeline is
scrolled to; the header, the bars and the data-date line move together while the grid stays; the data-date
line is centred on opening and the date under the centre is kept when the scale changes; the tooltip and the
links stay aligned after a scroll, a click opens the task and keeps the scroll, unless its bar is out of view;
Whole project and the scale after it give back the scroll, the branches and the width; the separator and Fit
names; the width of a column; a click answered at once; what is typed in Find a task, over a pick and over the
relationships arriving; the focus after a neighbour, a closed sheet and Esc; every column of a narrow page; the
arrow keys and a touch scroll; the Tasks page, which has no timeline; the pages on a screen scaled at 300 %; no
console error.

    uv sync --locked --group accessibility
    uv run playwright install chromium
    uv run python scripts/gantt_check.py [--address URL] [--shots DIR] [--only GROUP]
        [--theme THEME] [--size SIZE] [--units UNITS]

``--units 120`` runs them on a project of over 3,000 activities (sample_units.py). ``--address`` checks an app
already running on that series; ``--shots`` saves a picture of each scale; ``--only``, ``--theme`` and ``--size``
run a part of the checks.
Exit status 0 when every check holds, 1 otherwise; each check prints one line.
"""

import argparse
import contextlib
import os
import re
import sys
import tempfile
from pathlib import Path

from accessibility import FIRST_UPDATE, PAGES, THEMES, WIDTHS, demo_app, open_by_address, pick_baseline, settle

SCALES = ["Project", "Quarter", "Month", "Week"]
# whether each scale scrolls on the demo series (a window of 218 days) on a desktop (a timeline about 660 px
# wide, beside the menu and the grid's two columns) and on a phone (about 160 px), or on a desktop with a project
# of several units, longer: Quarter is 1.3 px a day, Month 4, Week 12
SCROLLS = {"Project": (False, False), "Quarter": (False, True), "Month": (True, True), "Week": (True, True)}
ROW_PX = 26
STATE = """root => {
  const scroller = root.querySelector('.scroll'), grid = root.querySelector('.gcol').getBoundingClientRect();
  const left = (selector) => {
    const node = root.querySelector(selector);
    return node && node.getBoundingClientRect().left;
  };
  const opaque = (selector) => getComputedStyle(root.querySelector(selector)).backgroundColor !== 'rgba(0, 0, 0, 0)';
  const view = scroller.clientWidth - grid.width;
  return {
    scroll: scroller.scrollLeft, overflow: scroller.scrollWidth - scroller.clientWidth, grid: grid.width,
    centre: scroller.getBoundingClientRect().left + scroller.clientLeft + grid.width + view / 2,
    line: left('.vline.dd'), tick: left('.tier2'), bar: left('.trow .summary, .trow .bar'),
    gridLeft: grid.left, name: left('.row .name'), head: left('.ghead'),
    rows: root.querySelectorAll('.row').length, whole: root.classList.contains('whole'),
    opaque: opaque('.gcol') && opaque('.ghead'),
  };
}"""
TICKS = """root => [...root.querySelectorAll('.tick')].map(node => {
  const box = node.getBoundingClientRect();
  return {text: node.textContent, lower: node.classList.contains('tier2'), left: box.left, right: box.right};
})"""
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
# the px of rows the scroller hides, where its rows end (the sideways scrollbar is under them) and where the
# separator ends
ROOM = """root => {
  const scroller = root.querySelector('.scroll');
  return {
    hidden: scroller.scrollHeight - scroller.clientHeight,
    floor: scroller.getBoundingClientRect().top + scroller.clientTop + scroller.clientHeight,
    separator: root.querySelector('.splitter:not(.column)').getBoundingClientRect().bottom,
  };
}"""
# the scroll positions (about forty, from the start to the end) where no upper label shows at least 20 px of
# itself right of the grid; the scroll goes back to the start
BLANK_LABELS = """root => {
  const scroller = root.querySelector('.scroll'), view = scroller.getBoundingClientRect();
  const edge = root.querySelector('.gcol').getBoundingClientRect().right;
  const last = scroller.scrollWidth - scroller.clientWidth, step = Math.max(1, Math.floor(last / 40)), blank = [];
  for (let left = 0; left <= last; left += step) {
    scroller.scrollLeft = left;
    const shown = [...root.querySelectorAll('.tier1 span')].some(label => {
      const box = label.getBoundingClientRect();
      return Math.min(box.right, view.right) - Math.max(box.left, edge) >= 20;
    });
    if (!shown) blank.push(left);
  }
  scroller.scrollLeft = 0;
  return blank;
}"""
# for each end of each link, deleted ones aside: its distance from the nearer side of the bar it joins (a
# start-to-start link leaves the left side of a bar, a finish-to-start link the right one). A finish-to-start link
# enters a bar from above or below, 4 px after its start and 5 px more for each link already there, 34 at most
# (gantt_logic.js: linkCorners): that room is taken off
LINKS = """(root, rowPx) => {
  const svg = root.querySelector('svg.links').getBoundingClientRect(), gaps = [];
  const gap = (x, y, room) => {
    const bar = root.querySelector(`.trow[data-i="${Math.floor(y / rowPx)}"] .bar`);
    if (!bar) return;
    const box = bar.getBoundingClientRect();
    gaps.push(Math.max(0, Math.min(Math.abs(svg.left + x - box.left), Math.abs(svg.left + x - box.right)) - room));
  };
  for (const path of root.querySelectorAll('svg.links path.link:not(.deleted)')) {
    const numbers = path.getAttribute('d').match(/-?[\\d.]+/g).map(Number);
    const [endX, endY] = numbers.slice(-2), beforeX = numbers.slice(-4)[0];
    gap(numbers[0], numbers[1], 0);
    gap(endX, endY, Math.abs(endX - beforeX) < 0.5 ? 34 : 0);
  }
  return gaps;
}"""
# the middle of the visible part of the first task bar the viewer can see: under the header, right of the grid
VISIBLE_BAR = """root => {
  const view = root.querySelector('.scroll').getBoundingClientRect();
  const left = root.querySelector('.gcol').getBoundingClientRect().right + 4, right = view.right - 4;
  const top = root.querySelector('.head').getBoundingClientRect().bottom, bottom = Math.min(view.bottom, innerHeight);
  for (const bar of root.querySelectorAll('.trow.task .bar')) {
    const box = bar.getBoundingClientRect();
    const shown = [Math.max(box.left, left), Math.min(box.right, right)];
    if (shown[1] - shown[0] > 8 && box.top > top && box.bottom < bottom) {
      return [(shown[0] + shown[1]) / 2, box.top + box.height / 2];
    }
  }
  return null;
}"""


class Gantt:
    """The Gantt component of the page: its state, its scale control and its buttons."""

    def __init__(self, page):
        self.page = page
        self.root = page.locator("#gantt")
        self.scroller = self.root.locator(".scroll")

    def state(self) -> dict:
        return self.root.evaluate(STATE)

    def pick(self, scale: str) -> None:
        """Choose a scale, or another view of the timeline, in the chart's own list."""
        self.root.get_by_label("Scale").select_option(label=scale)
        self.page.wait_for_timeout(400)

    def press(self, label: str) -> None:
        self.root.get_by_role("button", name=label, exact=True).click()
        self.page.wait_for_timeout(400)

    def scroll_to(self, left: float) -> None:
        self.scroller.evaluate("(scroller, left) => { scroller.scrollLeft = left; }", left)
        self.page.wait_for_timeout(300)

    def offset(self) -> float:
        """The data-date line's distance from the middle of the timeline's visible part."""
        state = self.state()
        return state["line"] - state["centre"]

    def tick_text(self, lower: bool) -> list[str]:
        return [tick["text"] for tick in self.root.evaluate(TICKS) if tick["lower"] == lower]


def load_series(page) -> None:
    """Read the demo series in the Files window, then pick its first update in the Baseline window the app opens."""
    page.locator("[data-testid=stSidebar] [data-testid=stBaseButton-tertiary]").first.click()
    settle(page)
    boxes = page.locator("[role=dialog] [data-testid=stCheckbox]")
    for index in range(boxes.count()):
        if ".xer" in boxes.nth(index).inner_text():
            boxes.nth(index).locator("label").click()
            settle(page)
    page.get_by_role("button", name="Done").click()
    page.wait_for_selector("[role=dialog]", timeout=120_000)
    settle(page)
    pick_baseline(page, FIRST_UPDATE)
    page.get_by_role("button", name="Done").click()
    settle(page)


def open_page(page, name: str) -> None:
    open_by_address(page, name)
    page.wait_for_selector("#gantt")
    # the chart is drawn first, its links by the run it then asks for: the checks read the complete chart
    page.wait_for_selector("#gantt .relations .pending", state="detached", timeout=120_000)
    page.wait_for_timeout(600)


def swipe_left(page, x: float, y: float, distance: int = 150) -> None:
    """A finger drawn leftwards from (x, y), as a touch screen sends it."""
    session = page.context.new_cdp_session(page)
    session.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    for step in range(1, 11):
        point = {"x": x - distance * step / 10, "y": y}
        session.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [point]})
        page.wait_for_timeout(16)
    session.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


def centred_on_opening(gantt, check) -> None:
    """The page opens with the data-date line in the middle of the timeline, or the scroll at an end of the window."""
    for scale in ("Month", "Week"):
        gantt.pick(scale)
        state, offset = gantt.state(), gantt.offset()
        at_start = state["scroll"] <= 1 and offset < 0
        at_end = state["scroll"] >= state["overflow"] - 1 and offset > 0
        where = f"scroll {state['scroll']:.0f} of {state['overflow']:.0f}"
        check(
            f"{scale}: data-date line {offset:+.1f} px from the middle ({where})",
            abs(offset) <= 2 or at_start or at_end,
        )
        if scale == "Week":
            check(f"Week: the scroll is not at an end ({where})", 0 < state["scroll"] < state["overflow"])


def scales(gantt, check, shots, tag, scrolls_more) -> None:
    """Each scale scrolls or fits as expected, its ticks stand side by side, and a picture is kept."""
    for scale in SCALES:
        gantt.pick(scale)
        wanted = SCROLLS[scale][scrolls_more]
        overflow = gantt.state()["overflow"]
        check(f"{scale}: {'scrolls' if wanted else 'fits'} (overflow {overflow:.0f} px)", (overflow > 0) == wanted)
        ticks = gantt.root.evaluate(TICKS)
        for lower in (False, True):
            tier = sorted((tick for tick in ticks if tick["lower"] == lower), key=lambda tick: tick["left"])
            apart = all(first["right"] <= second["left"] + 0.5 for first, second in zip(tier, tier[1:], strict=False))
            labels = " ".join(tick["text"] for tick in tier)
            check(f"{scale}: {'lower' if lower else 'upper'} ticks stand side by side ({labels})", bool(tier) and apart)
        if shots:
            gantt.root.screenshot(path=str(shots / f"{tag}-{scale.lower()}.png"))


def upper_labels(gantt, check) -> None:
    """The upper tier names the year or month at every scroll position, not only where its unit starts."""
    for scale in ("Quarter", "Month", "Week"):
        gantt.pick(scale)
        blank = gantt.root.evaluate(BLANK_LABELS)
        check(f"{scale}: an upper label is in view at every scroll position (blank at {blank[:3]})", not blank)


def tick_labels(gantt, check) -> None:
    """Week ticks stand a week apart (12 px a day), Quarter labels run Q1 to Q4 and Month labels the year round."""
    gantt.pick("Week")
    lefts = [tick["left"] for tick in gantt.root.evaluate(TICKS) if tick["lower"]]
    gaps = [second - first for first, second in zip(lefts, lefts[1:], strict=False)]
    check(
        f"Week: ticks stand a week apart ({min(gaps):.0f} to {max(gaps):.0f} px, 84 wanted)",
        all(abs(gap - 84) <= 1 for gap in gaps),
    )
    for scale, names in (("Quarter", ["Q1", "Q2", "Q3", "Q4"]), ("Month", MONTH_NAMES)):
        gantt.pick(scale)
        labels = gantt.tick_text(lower=True)
        in_order = all(
            names[(names.index(first) + 1) % len(names)] == second
            for first, second in zip(labels, labels[1:], strict=False)
        )
        check(f"{scale}: the labels follow each other ({' '.join(labels)})", len(labels) > 1 and in_order)


def scrollbar_room(gantt, check) -> None:
    """The sideways scrollbar takes nothing from the rows (as many are hidden as on Project, which has none)
    and the separator stops above it."""
    gantt.pick("Project")
    hidden_on_project = gantt.root.evaluate(ROOM)["hidden"]
    gantt.pick("Week")
    room = gantt.root.evaluate(ROOM)
    check(
        f"Week: the scrollbar takes no room from rows ({room['hidden']} px hidden, {hidden_on_project} on Project)",
        abs(room["hidden"] - hidden_on_project) <= 1,
    )
    check(
        f"Week: the separator ends at {room['separator']:.0f} px, rows end at {room['floor']:.0f} (scrollbar under)",
        room["separator"] <= room["floor"] + 1,
    )


def moves_together(gantt, check) -> None:
    """A sideways scroll moves the ticks, bars and data-date line, not the grid; a vertical one, not the head."""
    gantt.pick("Week")
    before = gantt.state()
    gantt.scroll_to(before["scroll"] + 200)
    after = gantt.state()
    moved = after["scroll"] - before["scroll"]
    shifts = {key: round(before[key] - after[key], 1) for key in ("tick", "bar", "line")}
    together = all(abs(shift - moved) <= 1 for shift in shifts.values()) and moved > 100
    check(f"scrolled {moved:.0f} px: ticks, bars, data-date line moved {shifts}", together)
    stayed = {key: round(after[key] - before[key], 1) for key in ("gridLeft", "name", "head")}
    check(
        f"the grid, its names and its header cell stayed {stayed}", all(abs(shift) <= 0.5 for shift in stayed.values())
    )
    check("the grid and its header cell are opaque: the timeline does not show through", after["opaque"])
    gantt.press("Expand all")
    tick_top = gantt.root.locator(".tier2").first.bounding_box()["y"]
    row_top = gantt.root.locator(".row").nth(3).bounding_box()["y"]
    gantt.scroller.evaluate("scroller => { scroller.scrollTop += 60; }")
    gantt.page.wait_for_timeout(300)
    row_moved = row_top - gantt.root.locator(".row").nth(3).bounding_box()["y"]
    tick_moved = gantt.root.locator(".tier2").first.bounding_box()["y"] - tick_top
    check(
        f"vertical scroll: rows moved {row_moved:.0f} px, the header {tick_moved:.0f}",
        row_moved > 0 and abs(tick_moved) <= 0.5,
    )


def keeps_the_centre(gantt, check, phone) -> None:
    """The date under the middle of the timeline survives a change of scale: the data-date line's distance
    from the middle changes as the timeline's width does, the density being the width over the same days."""
    if not phone:  # Month scrolls on a narrower page only (SCROLLS)
        gantt.page.set_viewport_size({"width": 1000, "height": 900})
        gantt.page.wait_for_timeout(700)
    gantt.pick("Week")
    # twenty days before the window's middle: a date that every scale can put in the middle
    gantt.scroll_to(gantt.state()["overflow"] / 2 - 240)
    first = (gantt.offset(), gantt.root.locator(".tcol").bounding_box()["width"])
    for scale in ["Month", "Quarter", "Week"] if phone else ["Month", "Week"]:
        gantt.pick(scale)
        offset, width = gantt.offset(), gantt.root.locator(".tcol").bounding_box()["width"]
        ratios = (offset / first[0], width / first[1])
        kept = abs(ratios[0] - ratios[1]) <= 0.03 and abs(first[0]) > 100
        check(f"Week -> {scale}: the centre date is kept (offsets x{ratios[0]:.3f}, widths x{ratios[1]:.3f})", kept)
    gantt.pick("Month")
    month = gantt.offset()
    gantt.pick("Project")
    gantt.pick("Month")
    check(
        f"Month -> Project -> Month: the same date ({month:+.1f} -> {gantt.offset():+.1f} px)",
        abs(gantt.offset() - month) <= 2,
    )
    gantt.pick("Week")
    gantt.scroll_to(gantt.state()["overflow"])  # the last week: Month cannot put it in the middle
    at_end = gantt.state()["scroll"]
    gantt.pick("Month")
    gantt.pick("Week")
    back = gantt.state()["scroll"]
    check(f"Week at its end -> Month -> Week: the same place ({at_end:.0f} -> {back:.0f} px)", abs(back - at_end) <= 2)
    if not phone:
        width, height = WIDTHS["desktop"]
        gantt.page.set_viewport_size({"width": width, "height": height})
        gantt.page.wait_for_timeout(700)


def stays_aligned(gantt, check) -> None:
    """After a scroll, a link ends on the bars it joins, the tooltip follows the pointer on the bar under it,
    a click on a task opens its panel and keeps the scroll, a click on a WBS folds it."""
    page = gantt.page
    gantt.pick("Week")
    gantt.press("Expand all")
    gantt.root.get_by_role("combobox", name="Relationships").select_option("driving")
    page.wait_for_timeout(400)
    gantt.scroll_to(500)
    gantt.scroller.evaluate("(scroller, rowPx) => { scroller.scrollTop = 4 * rowPx; }", ROW_PX)  # past the WBS rows
    page.wait_for_timeout(300)
    gaps = gantt.root.evaluate(LINKS, ROW_PX)
    check(
        f"links end on their bars after a scroll ({len(gaps) // 2} links, worst {max(gaps, default=99):.1f} px)",
        bool(gaps) and max(gaps) <= 1.5,
    )
    gantt.scroller.scroll_into_view_if_needed()  # a phone's page shows the chart below its options
    x, y = gantt.root.evaluate(VISIBLE_BAR)
    page.mouse.move(x, y)
    page.wait_for_timeout(300)
    code = gantt.root.locator(".row.hover .code").first.inner_text()
    tip = gantt.root.locator(".tip")
    box = tip.bounding_box()
    wanted = max(4, min(x + 14, page.viewport_size["width"] - box["width"] - 8))  # 14 px right, kept on the screen
    check(
        f"tooltip of {code} sits at {box['x']:.1f} px, {wanted:.1f} wanted, and names the bar under the pointer",
        abs(box["x"] - wanted) <= 1.5 and code in tip.inner_text(),
    )
    before = gantt.offset()
    page.mouse.click(x, y)
    settle(page)
    check("click on a task opens its sheet", gantt.root.locator(".panel .code").first.inner_text() == code)
    check(
        f"the scroll is kept across the rerun ({before:+.1f} -> {gantt.offset():+.1f} px)",
        abs(gantt.offset() - before) <= 2,
    )
    gantt.press("Close the task")  # the rows have the width back, and the WBS row is in sight to click
    gantt.scroller.evaluate("scroller => { scroller.scrollTop = 0; }")
    page.wait_for_timeout(400)
    # the rows' whole height says how many are shown: the rows in the page are only those near the view
    rows_px = "root => root.querySelector('.gcol').offsetHeight"
    rows, scroll = gantt.root.evaluate(rows_px) // ROW_PX, gantt.state()["scroll"]
    # the click as the page receives it: a pointer click first brings the row into view, and on a phone that
    # scrolls the timeline under the sticky grid, which is not what is checked here
    gantt.root.locator(".row.wbs").nth(1).dispatch_event("click")
    page.wait_for_timeout(400)
    folded = gantt.root.evaluate(rows_px) // ROW_PX
    check(
        f"click on a WBS folds it ({rows} -> {folded} rows), the scroll is kept",
        folded != rows and abs(gantt.state()["scroll"] - scroll) <= 1,
    )


# the last task row wholly in sight: its middle, for a click
LAST_ROW_IN_SIGHT = """root => {
  const view = root.querySelector('.scroll').getBoundingClientRect();
  const rows = [...root.querySelectorAll('.row.task')].map(row => row.getBoundingClientRect());
  const seen = rows.filter(box => box.top >= view.top + 80 && box.bottom <= Math.min(view.bottom, innerHeight) - 4);
  const last = seen.sort((a, b) => a.top - b.top).pop();
  return last ? [last.left + last.width / 2, last.top + last.height / 2] : null;
}"""
# whether the row picked is drawn between the chart's header and its foot, or the window's
PICKED_IN_SIGHT = """root => {
  const picked = root.querySelector('.row.sel');
  if (!picked) return false;
  const box = picked.getBoundingClientRect(), view = root.querySelector('.scroll').getBoundingClientRect();
  const foot = Math.min(view.bottom, innerHeight);
  return box.top >= view.top + 60 && box.bottom <= foot + 1;
}"""


def picked_stays_in_sight(gantt, check) -> None:
    """A task picked at the foot of the chart is still in sight once its sheet has opened beside the rows."""
    page = gantt.page
    gantt.press("Expand all")
    gantt.scroller.scroll_into_view_if_needed()
    point = gantt.root.evaluate(LAST_ROW_IN_SIGHT)
    if point is None:
        check("a task row is in sight to pick", False)
        return
    page.mouse.click(*point)
    settle(page)
    page.wait_for_timeout(800)
    code = gantt.root.locator(".row.sel .code").first.inner_text() if gantt.root.locator(".row.sel").count() else "?"
    check(f"the task picked ({code}) stays in sight beside its sheet", gantt.root.evaluate(PICKED_IN_SIGHT))


# whether some of the bar of the row picked is drawn between the grid and the right edge of the rows
BAR_IN_SIGHT = """root => {
  const index = root.querySelector('.gcol .row.sel').dataset.i;
  const bar = root.querySelector(`.trow[data-i="${index}"] .bar`)?.getBoundingClientRect();
  const view = root.querySelector('.scroll').getBoundingClientRect();
  return Boolean(bar) && bar.right > root.querySelector('.gcol').getBoundingClientRect().right && bar.left < view.right;
}"""


def bar_brought_in_sight(gantt, check) -> None:
    """A click on the row of a task whose bar is months away brings the timeline to it, at once and for good."""
    gantt.pick("Week")
    gantt.press("Expand all")
    gantt.scroll_to(0)
    gantt.scroller.evaluate("(scroller, rowPx) => { scroller.scrollTop = 30 * rowPx; }", ROW_PX)
    gantt.page.wait_for_timeout(300)
    gantt.root.locator(".gcol .row.task", has_text="Performance test").first.dispatch_event("click")
    gantt.page.wait_for_timeout(150)
    check("the bar of a task picked out of sight is brought in sight", gantt.root.evaluate(BAR_IN_SIGHT))
    settle(gantt.page)
    check("it stays in sight once the page has answered", gantt.root.evaluate(BAR_IN_SIGHT))


# the points of the window (a grid of 12 by 8) where something else than the chart, or nothing, takes the click
NOT_THE_CHART = """root => {
  const strangers = [];
  for (let column = 0; column < 12; column++) for (let line = 0; line < 8; line++) {
    const point = [innerWidth * (column + 0.5) / 12, innerHeight * (line + 0.5) / 8];
    const inPage = document.elementFromPoint(...point);
    const shadow = root.getRootNode();
    const node = inPage === shadow.host ? shadow.elementFromPoint(...point) : inPage;
    const isChart = node && (root.contains(node) || node.contains(root)) && inPage === shadow.host;
    if (!isChart) strangers.push(inPage ? inPage.dataset.testid || inPage.tagName : 'nothing');
  }
  return [...new Set(strangers)];
}"""
FOCUS_IN_CHART = "root => root.contains(root.getRootNode().activeElement)"


def full_screen(gantt, check) -> None:
    """Full screen covers the whole window: no part of the page over the chart, the keyboard stays in it, a
    click on a task keeps it, and Esc gives the page back with the rows where they were."""
    page, root = gantt.page, gantt.root
    gantt.press("Full screen")
    strangers = root.evaluate(NOT_THE_CHART)
    check(f"full screen: the chart alone takes the clicks (others: {', '.join(strangers) or 'none'})", not strangers)
    bar = root.evaluate(VISIBLE_BAR)
    if bar:
        page.mouse.click(*bar)
        settle(page)
    strangers = root.evaluate(NOT_THE_CHART)
    check(f"full screen: kept once a task is picked (others: {', '.join(strangers) or 'none'})", not strangers)
    for _ in range(25):
        page.keyboard.press("Tab")
    is_focus_in = root.evaluate(FOCUS_IN_CHART) or page.evaluate("document.activeElement === document.body")
    check("full screen: the keyboard stays out of the page underneath", is_focus_in)
    scrolled = gantt.scroller.evaluate("scroller => scroller.scrollTop")
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    is_left = root.get_by_role("button", name="Full screen", exact=True).count() == 1
    kept = gantt.scroller.evaluate("scroller => scroller.scrollTop")
    menu = page.locator("[data-testid=stHeader]").first
    check(f"Esc: the page is back (rows at {kept:.0f} px, were at {scrolled:.0f})", is_left and menu.is_visible())


def drag(page, node, right_px, down_px=0) -> None:
    """Press on the middle of ``node``, move by so many px and let go."""
    box = node.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + right_px, y + down_px, steps=6)
    page.mouse.up()


HELD_MS = 700  # longer than long_press.js: LONG_PRESS_MS
# the cards of Trace Logic: how many, the one traced, where that one stands, and whether each is drawn whole
CARDS = """root => {
  const task = root.querySelector('.card.center');
  return {
    count: root.querySelectorAll('.card').length, code: task && task.dataset.card,
    x: task && Math.round(task.getBoundingClientRect().left), width: task && task.getBoundingClientRect().width,
  };
}"""


def trace_logic(gantt, check) -> None:
    """A long press on a task opens Trace Logic over the page, the chart in full screen included; it is moved
    from a card, zoomed with the wheel; a card clicked is traced; Esc closes it alone, then the full screen."""
    page, root = gantt.page, gantt.root
    trace = page.locator("#logic_graph")
    gantt.press("Expand all")
    gantt.pick("Project")
    if page.evaluate(HAS_HOVER):
        wheel_over_row_tooltip(gantt, check)
    gantt.press("Full screen")
    if page.evaluate(HAS_HOVER):
        wheel_over_row_tooltip(gantt, check)
    bar = root.evaluate(VISIBLE_BAR)
    if bar is None:
        check("a task bar is in sight to hold", False)
        return
    page.mouse.move(*bar)
    page.mouse.down()
    page.wait_for_timeout(HELD_MS)
    page.mouse.up()
    settle(page)
    opened = trace.evaluate(CARDS)
    strangers = trace.evaluate(NOT_THE_CHART)
    check(f"a long press traces the task ({opened['code']}, {opened['count']} cards)", bool(opened["code"]))
    check(f"Trace Logic covers the page (others: {', '.join(strangers) or 'none'})", not strangers)
    drag(page, trace.locator(".card.center"), 60, 40)
    moved = trace.evaluate(CARDS)
    check(
        f"a drag from a card moves the logic ({moved['x'] - opened['x']} px)", abs(moved["x"] - opened["x"] - 60) <= 6
    )
    page.mouse.wheel(0, 400)
    page.wait_for_timeout(200)
    zoomed = trace.evaluate(CARDS)
    check(f"the wheel zooms ({moved['width']:.0f} -> {zoomed['width']:.0f} px)", zoomed["width"] < moved["width"])
    trace.get_by_role("button", name="Levels after: one more").click()
    settle(page)
    deeper = trace.evaluate(CARDS)
    held = f"{deeper['count']} cards, the task moved {deeper['x'] - zoomed['x']} px"
    check(f"a level more leaves the task in place ({held})", abs(deeper["x"] - zoomed["x"]) <= 2)
    trace.get_by_role("button", name="Fit").click()
    other = trace.locator(".card:not(.center):enabled").first
    code = other.get_attribute("data-card")
    other.click()
    settle(page)
    check(f"a click on a card traces it ({code})", trace.evaluate(CARDS)["code"] == code)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    is_full = root.get_by_role("button", name="Exit full screen").count() == 1
    check("Esc closes Trace Logic and leaves the chart in full screen", is_full and not trace.locator(".card").count())
    check(f"the chart shows the task traced ({code})", root.locator(".panel .code").first.inner_text() == code)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    check("Esc again gives the page back", root.get_by_role("button", name="Full screen", exact=True).count() == 1)


def open_trace(gantt, check):
    """Trace Logic opened by a long press on a task bar in sight; None when no bar is."""
    page = gantt.page
    gantt.press("Expand all")
    gantt.pick("Project")
    bar = gantt.root.evaluate(VISIBLE_BAR)
    if bar is None:
        check("a task bar is in sight to hold", False)
        return None
    page.mouse.move(*bar)
    page.mouse.down()
    page.wait_for_timeout(HELD_MS)
    page.mouse.up()
    settle(page)
    return page.locator("#logic_graph")


def trace_moves(gantt, check) -> None:
    """Trace Logic is moved by clicks alone, no drag and no key (WCAG 2.2 SC 2.5.7): each button brings into view
    what lies on its side."""
    trace = open_trace(gantt, check)
    if trace is None:
        return
    # where the task's card goes: the sheet slides away from the side asked for
    for name, x, y in (("Move left", 1, 0), ("Move right", -1, 0), ("Move up", 0, 1), ("Move down", 0, -1)):
        card = trace.locator(".card.center")
        before = card.bounding_box()
        button = trace.get_by_role("button", name=name)
        if not button.count():
            check(f"Trace Logic has a button to {name.lower()}", False)
            continue
        button.click()
        after = card.bounding_box()
        moved = (after["x"] - before["x"], after["y"] - before["y"])
        along, across = moved[0] * x + moved[1] * y, moved[0] * y - moved[1] * x
        check(f"{name}: the sheet moves {moved[0]:.0f}, {moved[1]:.0f} px", along > 50 and abs(across) < 2)
    gantt.page.keyboard.press("Escape")
    gantt.page.wait_for_timeout(500)


HAS_HOVER = "matchMedia('(hover: hover)').matches"


def reach_the_tip(page, tip) -> tuple[bool, str]:
    """The pointer goes from where it is onto the tooltip, slowly: whether it is still there, and its text."""
    box = tip.bounding_box()
    x, y = box["x"] + 30, box["y"] + box["height"] / 2
    start_x, start_y = page.pointer
    for step in range(1, 7):
        page.mouse.move(start_x + (x - start_x) * step / 6, start_y + (y - start_y) * step / 6)
        page.wait_for_timeout(60)
    page.wait_for_timeout(400)
    is_there = tip.is_visible() and tip.bounding_box() == box
    return is_there, tip.inner_text() if tip.is_visible() else ""


def point_at(page, x: float, y: float) -> None:
    page.mouse.move(x, y)
    page.pointer = (x, y)
    page.wait_for_timeout(500)


def wheel_on_the_tip(page, tip, at, delta_px: int, key: str | None = None) -> None:
    """The wheel turned with the pointer on the tooltip that shows at ``at``, ``key`` held."""
    point_at(page, *at)
    reach_the_tip(page, tip)
    if key:
        page.keyboard.down(key)
    page.mouse.wheel(0, delta_px)
    if key:
        page.keyboard.up(key)
    page.wait_for_timeout(500)


def wheel_over_row_tooltip(gantt, check) -> None:
    """The row tooltip takes the pointer, not the wheel: the rows scroll as they do without it."""
    page, tip, scroller = gantt.page, gantt.root.locator(".tip"), gantt.scroller
    for scale, key, side in (("Project", None, "scrollTop"), ("Week", "Shift", "scrollLeft")):
        gantt.pick(scale)
        scroller.evaluate("scroller => { scroller.scrollTop = 0; scroller.scrollLeft = 0; }")
        at = gantt.root.evaluate(VISIBLE_BAR)
        if at is None:
            check(f"a task bar is in sight at {scale} to point at", False)
            continue
        wheel_on_the_tip(page, tip, at, 120, key)
        moved = scroller.evaluate(f"scroller => scroller.{side}")
        name = "Shift and the wheel" if key else "the wheel"
        check(f"{name} on the row's tooltip scrolls the rows ({side} {moved:.0f} px)", abs(moved - 120) < 2)
    scroller.evaluate("scroller => { scroller.scrollTop = 0; scroller.scrollLeft = 0; }")
    gantt.pick("Project")
    page.mouse.move(1, 1)
    page.wait_for_timeout(500)


def gantt_tooltip(gantt, check) -> None:
    """A row's tooltip takes the pointer and leaves at Esc, before the full screen does (WCAG 2.2 SC 1.4.13)."""
    page, root = gantt.page, gantt.root
    tip = root.locator(".tip")
    gantt.press("Expand all")
    gantt.pick("Project")
    if page.evaluate(HAS_HOVER):
        wheel_over_row_tooltip(gantt, check)
    gantt.press("Full screen")
    if page.evaluate(HAS_HOVER):
        wheel_over_row_tooltip(gantt, check)
    bar = root.evaluate(VISIBLE_BAR)
    if bar is None:
        check("a task bar is in sight to point at", False)
        return
    point_at(page, *bar)
    said = tip.inner_text() if tip.is_visible() else ""
    if page.evaluate(HAS_HOVER):  # a finger's taps go through the tooltip (gantt.css)
        held, after = reach_the_tip(page, tip)
        check("the pointer goes onto the row's tooltip, which stays as it was", held and said != "" and after == said)
    point_at(page, *bar)
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    is_full = root.get_by_role("button", name="Exit full screen").count() == 1
    check("Esc closes the tooltip and leaves the chart in full screen", not tip.is_visible() and is_full)
    point_at(page, bar[0] + 3, bar[1])
    check("it stays closed while the pointer is on that row", not tip.is_visible())
    point_at(page, bar[0], bar[1] + ROW_PX)
    check("another row has its tooltip", tip.is_visible())
    page.mouse.move(1, 1)
    page.wait_for_timeout(500)
    check("it goes when the pointer leaves the rows", not tip.is_visible())
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    check("Esc then gives the page back", root.get_by_role("button", name="Full screen", exact=True).count() == 1)


def trace_tooltip(gantt, check) -> None:
    """A tooltip of Trace Logic takes the pointer and leaves at Esc, which leaves the logic open
    (WCAG 2.2 SC 1.4.13)."""
    page = gantt.page
    trace = open_trace(gantt, check)
    if trace is None:
        return
    tip, cards = trace.locator(".tip"), trace.locator(".card")
    name = trace.locator(".card.center .name").bounding_box()
    point_at(page, name["x"] + 20, name["y"] + name["height"] / 2)
    said = tip.inner_text() if tip.is_visible() else ""
    if page.evaluate(HAS_HOVER):
        held, after = reach_the_tip(page, tip)
        check("the pointer goes onto a card's tooltip, which stays as it was", held and said != "" and after == said)
        sheet = trace.locator(".sheet")
        before = sheet.evaluate("sheet => sheet.style.transform")
        wheel_on_the_tip(page, tip, (name["x"] + 20, name["y"] + name["height"] / 2), -120)
        zoomed = sheet.evaluate("sheet => sheet.style.transform")
        check("the wheel on a card's tooltip zooms the logic", zoomed != before and not tip.is_visible())
        page.mouse.move(1, 1)
        name = trace.locator(".card.center .name").bounding_box()
    point_at(page, name["x"] + 20, name["y"] + name["height"] / 2)
    page.keyboard.press("Escape")
    page.wait_for_timeout(400)
    is_open = cards.count() > 0
    check("Esc closes the tooltip and leaves Trace Logic open", is_open and not tip.is_visible())
    page.mouse.move(1, 1)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    check("Esc again closes Trace Logic", cards.count() == 0)


def relationship_changes(gantt, check) -> None:
    """Under History, the count of the relationships changed in an update opens their list, a second press closes
    it: X4030's predecessor C3050 goes from SS+10d to FS in the seventh update, one relationship changed."""
    page, trace = gantt.page, gantt.page.locator("#logic_graph")
    gantt.press("Expand all")
    gantt.root.locator(".gcol .row.task", has_text="X4030").first.click()
    settle(page)
    gantt.press("Open Trace Logic")
    settle(page)
    trace.locator(".history-button").click()
    count, changes = trace.locator(".by-update td button"), trace.locator(".link-changes")
    check(
        f"X4030 has one update with a relationship changed ({count.all_inner_texts()})",
        count.all_inner_texts() == ["Δ1"],
    )
    count.first.focus()
    page.keyboard.press("Enter")
    lines = changes.locator("tr").all_inner_texts()
    check(f"the count opens what changed ({lines})", len(lines) == 1 and "SS+10d → FS · type changed" in lines[0])
    box, view = changes.bounding_box(), page.viewport_size
    check("the list is in the window", box["y"] + box["height"] <= view["height"] and box["x"] >= 0)
    page.keyboard.press("Enter")
    check("a second press closes the list", changes.inner_text() == "")
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)


def bar_on_two_lines(gantt, check) -> None:
    """The bar that wraps on a narrower page takes its second line from the page, not from the rows."""
    page, size = gantt.page, gantt.page.viewport_size
    page.set_viewport_size({"width": 1200, "height": size["height"]})
    open_by_address(page, "tasks")
    open_page(page, "gantt")
    hidden_px = gantt.root.locator(".scroll").evaluate("node => node.scrollHeight - node.clientHeight")
    check(f"every row in sight under a bar on two lines ({hidden_px} px hidden)", hidden_px <= 0)
    page.set_viewport_size(size)


# what a 4K and a 1440p screen scaled at 300 % leave to the page, as on a meeting room's screen, and where the
# rows of the Gantt start at most
BANNER = ".st-key-context_banner button:visible"
SCALED = {"4K at 300 %": (1280, 600, 320), "1440p at 300 %": (853, 400, 392)}
# the texts of the page cut with an ellipsis, a field's own value aside, or running out of their button or of the page
CUT_TEXTS = """() => {
  const rightOf = (node) => node.getBoundingClientRect().right;
  const edge = rightOf(document.querySelector('[data-testid=stMainBlockContainer] > [data-testid=stVerticalBlock]'));
  const isCut = (node) => node.tagName !== 'INPUT' && node.clientWidth && node.scrollWidth > node.clientWidth + 1
    && getComputedStyle(node).textOverflow === 'ellipsis';
  const isOut = (node) => node.matches('button p')
    && (rightOf(node) > rightOf(node.closest('button')) || rightOf(node.closest('button')) > edge + 1);
  return [...document.querySelectorAll('[data-testid=stMain] *')].filter((node) => isCut(node) || isOut(node))
    .map((node) => node.textContent);
}"""


def is_title_clear(page) -> bool:
    """Whether the title and the context line stand apart; a title said to a screen reader alone covers nothing."""
    title, banner = (page.locator(part).first.bounding_box() for part in ("[data-testid=stMain] h1", BANNER))
    return (
        title["width"] <= 1
        or title["x"] + title["width"] <= banner["x"]
        or title["y"] + title["height"] <= banner["y"] + 1
    )


def scaled_pages(gantt, check) -> None:
    """On a screen scaled at 300 % no page cuts or covers a text."""
    page, size = gantt.page, gantt.page.viewport_size
    for path in PAGES:
        open_by_address(page, path)
        for name, (width, height, _) in SCALED.items():
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_timeout(500)
            cut = page.evaluate(CUT_TEXTS)
            check(f"{name}: no text cut on {path or 'overview'} ({cut[:3]})", not cut)
            check(f"{name}: the title stands clear of the context line on {path or 'overview'}", is_title_clear(page))
    page.set_viewport_size(size)
    open_page(page, "gantt")


def scaled_gantt(gantt, check) -> None:
    """On a screen scaled at 300 % the chart keeps most of the page, beside a task's sheet too."""
    page, size = gantt.page, gantt.page.viewport_size
    for name, (width, height, most_px) in SCALED.items():
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(700)
        open_by_address(page, "tasks")
        open_page(page, "gantt")
        top = gantt.root.locator(".gcol .row").first.bounding_box()["y"]
        check(f"{name}: the rows start at {top:.0f} px of {height}", top <= most_px)
        gantt.press("Expand all")
        gantt.root.locator(".gcol .row.task:not(.sel)").first.click()
        settle(page)
        chart_px = gantt.root.bounding_box()["height"]
        check(f"{name}: the whole chart fits the window ({chart_px:.0f} of {height} px)", chart_px <= height)
        scroller, grid = (gantt.root.locator(part).bounding_box()["width"] for part in (".scroll", ".gcol"))
        share = (scroller - grid) / scroller
        check(f"{name}: the timeline keeps its share beside a task's sheet ({share:.0%})", share >= 0.4)
    page.set_viewport_size(size)
    open_page(page, "gantt")


def menu_picks(page, menu, check) -> None:
    """On a phone the menu, which covers the page, closes once an entry is picked, by a tap or with the keyboard,
    and the keyboard goes on from the page; on a desktop it stays. The menu is shut on a phone at the start."""
    is_page_focused = "() => document.activeElement === document.querySelector('[data-testid=stMain]')"
    menu_right = "node => node.getBoundingClientRect().right"
    height = page.viewport_size["height"]
    for name, pick in (("a tap", lambda link: link.click()), ("Enter", lambda link: link.press("Enter"))):
        page.get_by_test_id("stExpandSidebarButton").click()
        page.wait_for_timeout(700)
        check(f"on a phone the menu's button opens it, before {name}", menu.evaluate(menu_right) > 0)
        pick(menu.locator("a").nth(2))
        settle(page)
        page.wait_for_timeout(700)
        right_px, is_focused = menu.evaluate(menu_right), page.evaluate(is_page_focused)
        check(
            f"on a phone {name} on an entry shuts the menu ({right_px:.0f} px), the page has the focus ({is_focused})",
            right_px <= 0 and is_focused,
        )
        if right_px > 0:
            page.get_by_test_id("stSidebarCollapseButton").get_by_role("button").click()
            page.wait_for_timeout(700)
    page.set_viewport_size({"width": 1440, "height": height})
    page.get_by_test_id("stExpandSidebarButton").click()  # the browser keeps the menu shut, whatever the width
    page.wait_for_timeout(700)
    menu.locator("a").nth(2).click()
    settle(page)
    page.wait_for_timeout(700)
    is_beside = menu.evaluate("node => node.getBoundingClientRect().left") >= 0
    check("on a desktop the menu stays beside the page picked", is_beside and not page.evaluate(is_page_focused))
    open_page(page, "gantt")


def menu_and_tabs(gantt, check) -> None:
    """One menu at every width: beside the page on a desktop, behind its button on a phone. The current entry
    and the current tab are in bold, their link says so in words, and a tab opens its page."""
    page = gantt.page
    size, menu, tabs = page.viewport_size, page.locator(".st-key-page_menu"), page.locator(".st-key-section_tabs")
    page.set_viewport_size({"width": 390, "height": size["height"]})
    page.wait_for_timeout(700)
    right_px = menu.evaluate("node => node.getBoundingClientRect().right")
    check(f"on a phone the menu leaves the page free (it ends at {right_px:.0f} px)", right_px <= 0)
    menu_picks(page, menu, check)
    sections = menu.locator("a").all_inner_texts()
    check(f"the menu has six entries ({', '.join(sections)})", len(sections) == 6)
    tabs.get_by_role("link", name="Tasks").click()
    settle(page)
    current = [box.locator("strong").all_inner_texts() for box in (menu, tabs)]
    check(f"the tab Tasks opens its page, still in Schedule ({current})", current == [["Schedule"], ["Tasks"]])
    said = [box.get_by_role("link", name="(current)").count() for box in (menu, tabs)]
    seen_px = tabs.locator("em").evaluate("node => node.getBoundingClientRect().width")
    check(
        f"a screen reader is told the current entry and tab ({said}), unseen ({seen_px} px)",
        (said, seen_px) == ([1, 1], 1),
    )
    page.set_viewport_size(size)
    open_page(page, "gantt")


# Run at the start of every Python process of the slowed app (a sitecustomize module on its path): reading
# the relationships of two updates then takes SLOW_S more, as on a large schedule, so that a click can fall
# while the chart waits for them.
SLOW_S = 3
SLOWED = f"""
import time
from xerscope.analysis.updates import relationship_changes

computed = relationship_changes.relationship_changes


def slowed(*arguments, **options):
    time.sleep({SLOW_S})
    return computed(*arguments, **options)


relationship_changes.relationship_changes = slowed
"""
COUNTED = re.compile(r"Longest path · \d+")  # the link bar once the relationships are there: each choice with its count


@contextlib.contextmanager
def waiting_gantt(browser):
    """(page, the note that the relationships are being computed) of an app of its own, slowed there."""
    with tempfile.TemporaryDirectory() as folder, contextlib.ExitStack() as stack:
        Path(folder, "sitecustomize.py").write_text(SLOWED, encoding="utf-8")
        path = os.pathsep.join(filter(None, [folder, os.environ.get("PYTHONPATH")]))
        address = stack.enter_context(demo_app({"PYTHONPATH": path}))
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(15_000)
        page.goto(address)
        page.wait_for_selector("[data-testid=stSidebar]", timeout=60_000)
        settle(page)
        load_series(page)
        open_by_address(page, "gantt", wait=False)
        waiting = page.locator("#gantt .relations .pending")
        waiting.wait_for(timeout=60_000)
        page.wait_for_timeout(700)  # the run the chart asked for is computing
        yield page, waiting
        page.close()


def links_after_a_click(browser, check) -> None:
    """A click on a filter while the chart waits for its relationships stops the run that computes them: they
    still arrive, and the wait ends."""
    with waiting_gantt(browser) as (page, waiting):
        check("the chart waits for its relationships while they are computed", waiting.count() == 1)
        page.get_by_role("button", name="Filters").click()
        page.get_by_text("Hide LOE").click()
        try:
            waiting.wait_for(state="detached", timeout=(4 * SLOW_S + 10) * 1000)
        except Exception as error:  # still waiting: said below
            print(f"      {type(error).__name__}", flush=True)
        bar = " ".join(page.locator("#gantt .relations").inner_text().split())
        check(f"after a click during the wait, the relationships arrive ({bar})", bool(COUNTED.search(bar)))


def find_through_the_wait(browser, check) -> None:
    """What is typed in "Find a task" while the chart waits for its relationships stays, the keyboard and the
    caret with it, when the page's answer draws the chart again (WCAG 2.2 SC 2.4.3, focus order)."""
    with waiting_gantt(browser) as (page, waiting):
        find = page.locator("#gantt .find")
        find.click()
        page.keyboard.type("Fond")
        page.keyboard.press("ArrowLeft")
        check("the chart still waits once the text is typed", waiting.count() == 1)
        waiting.wait_for(state="detached", timeout=(4 * SLOW_S + 10) * 1000)
        page.wait_for_timeout(600)
        page.keyboard.type("X")
        value = find.input_value()
        check(f"Find keeps its text, focus and caret when the relationships arrive ({value!r})", value == "FonXd")


def whole_project(gantt, check) -> None:
    """Whole project fits the project with every branch open; another scale gives back the scroll,
    the branches and the width."""
    gantt.pick("Week")
    gantt.press("Collapse all")
    gantt.scroll_to(800)
    before = gantt.state()
    gantt.pick("Whole project, names only")
    whole = gantt.state()
    years = gantt.tick_text(lower=False)
    opened = f"{before['rows']} -> {whole['rows']} rows"
    fits = whole["whole"] and whole["overflow"] <= 0 and whole["rows"] > before["rows"]
    check(f"Whole project: fits (overflow {whole['overflow']:.0f} px), branches open ({opened})", fits)
    check(
        f"Whole project: the Project scale (upper ticks {' '.join(years)})",
        all(re.fullmatch(r"20\d\d", y) for y in years),
    )
    gantt.pick("Week")
    back = gantt.state()
    shown = f"scroll {back['scroll']:.0f} (was {before['scroll']:.0f}), {back['rows']} rows (was {before['rows']})"
    same = abs(back["scroll"] - before["scroll"]) <= 2 and back["rows"] == before["rows"]
    check(
        f"Week again: {shown}, grid {back['grid']:.0f} px (was {before['grid']:.0f})",
        same and abs(back["grid"] - before["grid"]) <= 1,
    )
    check(
        "Week again: the Week scale again",
        all(re.fullmatch(r"\d\d", week) for week in gantt.tick_text(lower=True)),
    )


def splitter_and_fit(gantt, check) -> None:
    """Dragging the separator moves the grid and keeps the centre date; Fit names fits the names."""
    page = gantt.page
    gantt.pick("Week")
    gantt.press("Expand all")  # a collapsed tree on a phone leaves the separator a pixel to grab
    gantt.scroll_to(900)
    before, offset = gantt.state(), gantt.offset()
    splitter = gantt.root.locator(".splitter:not(.column)")
    low, high = (int(splitter.get_attribute(f"aria-value{edge}")) for edge in ("min", "max"))
    step = 90 if before["grid"] + 90 <= high else -min(90, before["grid"] - low)  # towards the room there is
    splitter.scroll_into_view_if_needed()
    drag(page, splitter, step)
    page.wait_for_timeout(400)
    after = gantt.state()
    check(
        f"separator dragged {step:+d} px: grid {before['grid']:.0f} -> {after['grid']:.0f} px",
        step != 0 and abs(after["grid"] - before["grid"] - step) <= 2,
    )
    check(
        f"the centre date is kept while the grid moves ({offset:+.1f} -> {gantt.offset():+.1f} px)",
        abs(gantt.offset() - offset) <= 4,
    )
    gantt.press("Fit names")
    check(f"Fit names: grid {gantt.state()['grid']:.0f} px", gantt.state()["grid"] != after["grid"])


# the label of the chart's list that has the keyboard's focus, its choice and whether it is the last one
FOCUSED_LIST = """root => {
  const list = root.getRootNode().activeElement;
  if (!list || list.tagName !== 'SELECT') return { label: list && list.tagName, value: null, isLast: false };
  const label = list.closest('.picker').querySelector('span').textContent;
  return { label, value: list.value, isLast: list.selectedIndex === list.options.length - 1 };
}"""


def lists_keep_focus(gantt, check) -> None:
    """A choice made from the keyboard in Rows, Relationships or Scale leaves the focus on that list, which the
    chart draws again (WCAG 2.2 SC 3.2.2)."""
    page = gantt.page
    for label in ("Rows", "Relationships", "Scale"):
        gantt.root.get_by_role("combobox", name=label).focus()
        before = gantt.root.evaluate(FOCUSED_LIST)
        page.keyboard.press("ArrowUp" if before["isLast"] else "ArrowDown")
        page.wait_for_timeout(500)
        after = gantt.root.evaluate(FOCUSED_LIST)
        said = f"{before['value']} -> {after['value']}, focus on {after['label']}"
        check(
            f"{label} keeps the focus after a choice ({said})", after["label"] == label and after["value"] is not None
        )
    gantt.root.get_by_role("combobox", name="Rows").select_option("wbs")  # the tree's buttons work on it alone
    page.wait_for_timeout(400)


# for each sign drawn, the contrast (WCAG 2.2, contrast ratio) of the colour its extent is read by against the
# page: the frame when it has one, else its fill, with its opacity, painted over the page on a canvas
PAINTED = r"""(root, signs) => {
  const canvas = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const ground = getComputedStyle(root).backgroundColor;
  const luminance = (colour, opacity) => {
    canvas.globalAlpha = 1; canvas.fillStyle = ground; canvas.fillRect(0, 0, 1, 1);
    canvas.globalAlpha = opacity; canvas.fillStyle = colour; canvas.fillRect(0, 0, 1, 1);
    const [r, g, b] = [...canvas.getImageData(0, 0, 1, 1).data].map((value) => value / 255)
      .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  return signs.map((selector) => {
    const node = root.querySelector(selector);
    if (!node) return null;
    const style = getComputedStyle(node);
    const colour = style.boxShadow === 'none' ? style.backgroundColor : style.boxShadow.match(/^[a-z-]+\([^)]*\)/)[0];
    const [high, low] = [luminance(colour, Number(style.opacity)), luminance(ground, 0)].sort((a, b) => b - a);
    return (high + 0.05) / (low + 0.05);
  });
}"""
SIGNS = [
    ".trow .bar:not(.complete)", ".trow .bar.complete", ".trow .diamond.complete", ".trow .outline",
    ".trow .summary", ".legend .swatch.complete",
]  # fmt: skip


def bar_contrast(gantt, check) -> None:
    """The extent of every bar reads at 3:1 on the page (WCAG 2.2 SC 1.4.11)."""
    gantt.press("Expand all")
    gantt.pick("Project")
    for sign, ratio in zip(SIGNS, gantt.root.evaluate(PAINTED, SIGNS), strict=True):
        said = "not drawn" if ratio is None else f"{ratio:.2f}:1"
        check(f"{sign} reaches 3:1 ({said})", ratio is not None and ratio >= 3)


# the grid of rows: whether it has the focus, and what its active row exposes
ACTIVE_ROW = """root => {
  const grid = root.querySelector('[role=treegrid]');
  if (!grid) return null;
  const id = grid.getAttribute('aria-activedescendant');
  const row = id && root.querySelector('#' + CSS.escape(id));
  const view = root.querySelector('.scroll').getBoundingClientRect();
  const box = row && row.getBoundingClientRect();
  return {
    focused: root.getRootNode().activeElement === grid, rows: Number(grid.getAttribute('aria-rowcount')),
    role: row && row.getAttribute('role'), index: row && Number(row.getAttribute('aria-rowindex')),
    level: row && Number(row.getAttribute('aria-level')), expanded: row && row.getAttribute('aria-expanded'),
    selected: row && row.getAttribute('aria-selected'), code: row && row.querySelector('.code')?.textContent,
    isTask: row && row.classList.contains('task'),
    inSight: Boolean(box) && box.top >= view.top + 60 && box.bottom <= view.bottom + 1,
  };
}"""


def tab_to_the_rows(gantt) -> bool:
    """Tab from the box that scrolls the rows until the grid of rows has the focus."""
    gantt.scroller.focus()
    for _ in range(20):
        gantt.page.keyboard.press("Tab")
        state = gantt.root.evaluate(ACTIVE_ROW)
        if state and state["focused"]:
            return True
    return False


def row_keyboard(gantt, check) -> None:
    """The rows from the keyboard, as the WAI-ARIA treegrid: one tab stop, open, close, move and pick, with
    level, open state and selection exposed (WCAG 2.2 SC 2.1.1 and 4.1.2)."""
    page = gantt.page

    def press(key: str) -> dict:
        page.keyboard.press(key)
        page.wait_for_timeout(250)
        return gantt.root.evaluate(ACTIVE_ROW)

    gantt.press("Collapse all")
    if not tab_to_the_rows(gantt):
        check("Tab reaches the rows", False)
        return
    top = press("Home")
    held = (top["role"], top["index"], top["level"], top["expanded"]) == ("row", 1, 1, "false")
    check(f"Tab reaches the rows; Home is a closed row of level 1 (of {top['rows']})", held)
    opened = press("ArrowRight")
    held = opened["expanded"] == "true" and opened["rows"] > top["rows"]
    check(f"Right opens it ({top['rows']} -> {opened['rows']} rows)", held)
    child = press("ArrowRight")
    check(f"Right again goes to its first child (level {child['level']})", (child["index"], child["level"]) == (2, 2))
    parent = press("ArrowLeft")
    check("Left goes back to the parent", parent["index"] == 1)
    closed = press("ArrowLeft")
    check(f"Left closes it ({closed['rows']} rows)", closed["expanded"] == "false" and closed["rows"] == top["rows"])
    gantt.press("Expand all")
    tab_to_the_rows(gantt)
    row = press("Home")
    for _ in range(12):
        row = press("ArrowDown")
        if row["isTask"] and row["selected"] == "false":
            break
    check(f"Down moves to a task ({row['code']})", row["isTask"])
    press("Enter")
    settle(page)
    picked = gantt.root.evaluate(ACTIVE_ROW)
    sheet = gantt.root.locator(".panel .code")
    opened_sheet = sheet.first.inner_text() if sheet.count() else "none"
    held = opened_sheet == row["code"] and picked["selected"] == "true" and picked["focused"]
    held = held and gantt.root.evaluate(FOCUS)["ring"]
    check(f"Enter picks it (sheet of {opened_sheet}), the rows keep the focus and its ring over the rerun", held)
    last = press("End")
    check(f"End brings the last row in sight ({last['index']} of {last['rows']})", last["index"] == last["rows"])
    check("and it is in sight", last["inSight"])
    gantt.scroller.evaluate("scroller => { scroller.scrollTop = 0; }")
    page.wait_for_timeout(300)
    back = press("ArrowUp")
    held = back["index"] == back["rows"] - 1 and back["inSight"]
    check("after a scroll away, Up goes on from the same row and shows it", held)


# where the keyboard is once a click has drawn the chart again, and whether a focus ring shows there
FOCUS = """root => {
  const active = root.getRootNode().activeElement, scroller = root.querySelector('.scroll');
  const rows = root.querySelector('[role=treegrid]');
  return {
    on: active === rows ? 'rows' : active === scroller ? 'timeline' : 'elsewhere',
    ring: Boolean(active?.matches(':focus-visible')), top: scroller.scrollTop,
  };
}"""


def click_a_name(gantt, check, where: str) -> None:
    """A click on the name of a task not picked yet gives the arrow keys to the rows, with no focus ring."""
    page = gantt.page
    gantt.root.locator(".gcol .row.task:not(.sel) .name").first.click()
    settle(page)
    held = gantt.root.evaluate(FOCUS)
    clicked = gantt.root.evaluate(ACTIVE_ROW)["index"]
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(250)
    moved = gantt.root.evaluate(ACTIVE_ROW)["index"]
    detail = f"focus {held['on']}, ring {held['ring']}, row {clicked} -> {moved}"
    check(
        f"{where}: after a click on a name, Down moves over the rows ({detail})",
        held["on"] == "rows" and not held["ring"] and moved == clicked + 1,
    )


def click_keeps_focus(gantt, check) -> None:
    """A pick runs the page again: the keyboard stays where the click put it (WCAG 2.2 SC 2.4.3, focus order),
    on the rows after a click on a name, on the box that scrolls them after a click in the timeline."""
    page = gantt.page
    gantt.press("Expand all")
    gantt.scroller.evaluate("scroller => { scroller.scrollTop = 0; }")
    click_a_name(gantt, check, "Gantt")
    gantt.scroller.evaluate("scroller => { scroller.scrollTop = 0; }")
    index = gantt.root.locator(".gcol .row.task:not(.sel)").first.get_attribute("data-i")
    row = gantt.root.locator(f'.trow[data-i="{index}"]').bounding_box()
    grid = gantt.root.locator(".gcol").bounding_box()
    page.mouse.click(grid["x"] + grid["width"] + 30, row["y"] + row["height"] / 2)
    settle(page)
    held = gantt.root.evaluate(FOCUS)
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(500)
    top = gantt.root.evaluate(FOCUS)["top"]
    detail = f"focus {held['on']}, ring {held['ring']}, rows scrolled {held['top']:.0f} -> {top:.0f} px"
    check(
        f"after a click in the timeline, Down scrolls the rows ({detail})",
        held["on"] == "timeline" and not held["ring"] and top > held["top"],
    )


def find_keeps_its_text(gantt, check) -> None:
    """A pick runs the page again: "Find a task" keeps its text and its place among the matches, so that Enter
    goes on to the next one."""
    page, root = gantt.page, gantt.root
    gantt.press("Expand all")
    find, found = root.locator(".find"), root.locator(".toolbar.views [role=status]")
    find.fill("on")
    find.press("Enter")
    page.wait_for_timeout(500)
    said = found.text_content()
    root.locator(".gcol .row.task:not(.sel) .name").first.click()
    settle(page)
    kept = f"{find.input_value()!r}, {found.text_content()!r}"
    check(f"Find keeps its text and place after a pick ({kept})", kept == f"'on', {said!r}")
    find.press("Enter")
    page.wait_for_timeout(500)
    after = found.text_content()
    check(f"and Enter goes to the next match ({said} -> {after})", after == said.replace("1 of", "2 of"))
    matches_over_a_filter(gantt, check)
    find.fill("")
    find.fill("on")
    page.wait_for_timeout(500)
    count = int(found.text_content().split()[0])
    find.press("Shift+Enter")
    page.wait_for_timeout(500)
    last = found.text_content()
    check(f"Shift+Enter on a text just typed goes to the last match ({last})", last == f"{count} of {count}")
    find_over_the_search_filter(gantt, check)
    find.fill("")


def matches_over_a_filter(gantt, check) -> None:
    """ "k of n" is the place of the match reached, also once a filter has changed the rows: the demo's level of
    effort task, which "Hide LOE" leaves out, holds "on" and stands before the last match."""
    page, root = gantt.page, gantt.root
    find, found = root.locator(".find"), root.locator(".toolbar.views [role=status]")

    def said() -> str:
        page.wait_for_timeout(500)
        return found.text_content()

    def switch_hide_loe() -> str:
        page.get_by_role("button", name="Filters").click()
        page.get_by_text("Hide LOE", exact=True).click()
        page.keyboard.press("Escape")
        settle(page)
        return said()

    find.fill("")
    find.fill("on")
    count = int(said().split()[0])
    for _ in range(count):
        find.press("Enter")
    at_last, shown = said(), switch_hide_loe()
    place = f"{count + 1} of {count + 1}"
    check(f"a task the filter adds before the match moves its place ({at_last} -> {shown})", shown == place)
    find.press("Shift+Enter")
    at_loe, hidden = said(), switch_hide_loe()
    check(f"a match filtered out is not counted ({at_loe} -> {hidden})", hidden == f"{count} found, Enter to go")


def find_over_the_search_filter(gantt, check) -> None:
    """Filters, Search adds a line above the chart: the chart stays in place and Find keeps its text."""
    page, find = gantt.page, gantt.root.locator(".find")

    def search(text: str) -> str:
        page.get_by_role("button", name="Filters").click()
        field = page.get_by_role("textbox", name="Search", exact=True)
        field.fill(text)
        field.press("Enter")
        settle(page)
        page.keyboard.press("Escape")
        settle(page)
        return find.input_value()

    find.fill("on")
    kept = search("a"), search("")
    check(f"Find keeps its text while Filters, Search is typed in and emptied ({kept})", kept == ("on", "on"))


# the control of the chart that has the keyboard: its class and its text or name, "outside" when none has
ON = """root => {
  const active = root.getRootNode().activeElement;
  if (!active || !root.contains(active)) return 'outside';
  return (active.className || active.tagName) + ' ' + (active.getAttribute('aria-label') || active.textContent);
}"""


def focus_after_the_sheet(gantt, check) -> None:
    """A neighbour opened, the sheet closed and full screen left with Esc keep the keyboard in the chart: on the
    new sheet's heading, on the task's row, on the button that opened it (WCAG 2.2 SC 2.4.3, ARIA APG Dialog)."""
    page, root = gantt.page, gantt.root

    def press(control, key: str) -> None:
        control.focus()
        page.keyboard.press(key)
        settle(page)

    gantt.press("Expand all")
    gantt.scroller.evaluate("scroller => { scroller.scrollTop = 0; }")
    card = root.locator(".panel .neighbour:enabled")
    for index in range(1, 12):  # a task with a neighbour
        root.locator(".gcol .row.task .name").nth(index).click()
        settle(page)
        if card.count():
            break
    before = root.locator(".panel .code").inner_text()
    press(card.first, "Enter")
    code, on = root.locator(".panel .code").inner_text(), root.evaluate(ON)
    name = root.locator(".panel h2").inner_text()
    check(f"a neighbour opened ({before} -> {code}): the keyboard is on its name ({on})", code != before and name in on)
    press(root.get_by_role("button", name="Close the task"), "Enter")
    row, on = root.evaluate(ACTIVE_ROW), root.evaluate(ON)
    held = row["focused"] and row["code"] == code and row["inSight"]
    check(f"the sheet closed: the keyboard is on the row of {code} ({on}, row {row['code']})", held)
    for where in (".gcol", ".find"):
        press(root.get_by_role("button", name="Full screen", exact=True), "Enter")
        press(root.locator(where), "Escape")
        on = root.evaluate(ON)
        check(f"Esc in full screen, from {where}: the keyboard is on its button ({on})", on.endswith("Full screen"))


# the column titles, and the columns of the first WBS row and first task, that cannot be read: not drawn, cut, or under
# something once the rows are scrolled sideways to them, the name of the row no longer in place included
UNREAD = """root => {
  const scroller = root.querySelector('.scroll'), shadow = root.getRootNode(), unread = [];
  const rows = ['.ghead', '.gcol .row.wbs', '.gcol .row.task'].map(part => root.querySelector(part));
  for (const row of rows) {
    const [name, ...cells] = row.children;
    cells.filter(cell => cell.textContent).forEach(cell => {
      const kind = row.matches('.ghead') ? 'title' : row.matches('.wbs') ? 'WBS' : 'task';
      const column = kind + ' ' + (cell.getAttribute('aria-label') || cell.textContent);
      if (getComputedStyle(cell).display === 'none') { unread.push(column); return; }
      row.scrollIntoView({block: 'center', inline: 'nearest'});
      scroller.scrollLeft = 0;
      const right = () => scroller.getBoundingClientRect().left + scroller.clientLeft + scroller.clientWidth;
      scroller.scrollLeft = Math.max(0, cell.getBoundingClientRect().right - right());
      const box = cell.getBoundingClientRect(), kept = name.getBoundingClientRect();
      const at = shadow.elementFromPoint(box.right - 8, box.top + box.height / 2);
      const isShort = part => part.clientWidth > 0 && part.scrollWidth > part.clientWidth + 1;
      const isCut = box.right > right() + 1 || [cell, ...cell.children].some(isShort);
      const isNameGone = Math.abs(kept.left - scroller.getBoundingClientRect().left - scroller.clientLeft) > 1;
      if (isCut || isNameGone || !cell.contains(at)) unread.push(column);
    });
  }
  scroller.scrollLeft = 0;
  return unread;
}"""
NARROW_PX = (640, 390, 320)  # 320 px is 1280 px at 400 % zoom (WCAG 2.2 SC 1.4.10)
CRAMPED_PX = (800, 700, 641)  # above the phone's breakpoint, the menu beside: the Tasks grid has less room than columns


def columns_readable(gantt, check, page_name: str, widths: tuple[int, ...] = NARROW_PX) -> None:
    """On a narrow page every column of every row can be read, the name of the row beside it (WCAG 2.2 SC 1.4.10)."""
    page = gantt.page
    size = page.viewport_size
    for width in widths:
        page.set_viewport_size({"width": width, "height": size["height"]})
        page.wait_for_timeout(700)
        unread = gantt.root.evaluate(UNREAD)
        said = ", ".join(unread) or "none"
        check(f"{page_name} at {width} px: every column can be read (not: {said})", not unread)
    page.set_viewport_size(size)
    page.wait_for_timeout(700)


def narrow_columns(gantt, check, phone) -> None:
    """The Gantt on a phone, where the grid keeps the names and the timeline beside them."""
    if not phone:
        return
    gantt.press("Expand all")
    columns_readable(gantt, check, "Gantt")
    # a task's sheet open: the state in which a narrow chart drops the columns of a wide one
    gantt.root.locator(".gcol .row.task .name").first.click()
    settle(gantt.page)
    columns_readable(gantt, check, "Gantt with a task's sheet")
    gantt.root.get_by_role("button", name="Close the task").click()
    settle(gantt.page)


def scrolled_sideways(gantt, check) -> None:
    """The Tasks grid on a phone: its columns scroll sideways by the finger and by the arrow keys, and the place
    is kept over the arrow keys of the tree grid and over a pick."""
    page, scroller = gantt.page, gantt.scroller

    def left() -> float:
        return scroller.evaluate("scroller => scroller.scrollLeft")

    scroller.focus()
    for _ in range(3):
        page.keyboard.press("ArrowRight")
    page.wait_for_timeout(500)
    by_keys = left()
    check(f"Tasks page: ArrowRight on the box of the rows scrolls the columns ({by_keys:.0f} px)", by_keys > 0)
    tab_to_the_rows(gantt)  # Tab goes through the column edges, which scroll into sight
    scroller.evaluate("(scroller, left) => { scroller.scrollLeft = left; }", by_keys)
    before = gantt.root.evaluate(ACTIVE_ROW)["index"]
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(300)
    moved = gantt.root.evaluate(ACTIVE_ROW)["index"]
    said = f"row {before} -> {moved}, {left():.0f} px"
    check(f"Tasks page: Down moves over the rows, the columns stay ({said})", moved == before + 1 and left() == by_keys)
    scroller.evaluate("(scroller, left) => { scroller.scrollLeft = left; }", by_keys)
    # by the pointer, where the name stands: a locator's click would first scroll to where its row begins
    name = gantt.root.locator(".gcol .row.task:not(.sel) .name").first
    name.evaluate("name => name.scrollIntoView({block: 'center', inline: 'nearest'})")
    at = name.bounding_box()
    page.mouse.click(at["x"] + 60, at["y"] + at["height"] / 2)
    settle(page)
    check(f"Tasks page: a pick keeps the columns scrolled ({left():.0f} px)", left() == by_keys)
    box, before = scroller.bounding_box(), left()
    swipe_left(page, box["x"] + box["width"] - 30, box["y"] + 100, 80)
    page.wait_for_timeout(500)
    check(f"Tasks page: a touch swipe scrolls the columns ({before:.0f} -> {left():.0f} px)", left() > before)


def keyboard_and_touch(gantt, check, phone) -> None:
    """The scroller takes the arrow keys, and a finger on the timeline scrolls it."""
    page = gantt.page
    gantt.pick("Week")
    gantt.scroll_to(0)
    gantt.scroller.focus()
    for _ in range(3):
        page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    keys = gantt.state()["scroll"]
    check(f"ArrowRight x3 scrolls the timeline ({keys:.0f} px)", keys > 0)
    if phone:
        box = gantt.scroller.bounding_box()
        swipe_left(page, box["x"] + box["width"] - 40, box["y"] + 100)
        page.wait_for_timeout(500)
        check(
            f"a touch swipe scrolls the timeline ({keys:.0f} -> {gantt.state()['scroll']:.0f} px)",
            gantt.state()["scroll"] > keys + 50,
        )


UNSAID_WIDTH = '[role="separator"]:not([aria-valuenow])'  # a separator a screen reader reads without its width
# the width of the grid, of the name and of the column titled "Float (wd)", in px
COLUMN_WIDTHS = """root => {
  const width = node => Math.round(node.getBoundingClientRect().width);
  const [name, float] = root.querySelector('.ghead').children;
  return { grid: width(root.querySelector('.ghead')), name: width(name), float: width(float) };
}"""


# the figures of "Figures" whose box leaves their panel, by label
FIGURES_CUT = """panel => {
  const right = panel.getBoundingClientRect().right;
  return [...panel.querySelectorAll('[data-testid="stMetric"]')]
    .filter(metric => metric.getBoundingClientRect().right > right + 1)
    .map(metric => metric.querySelector('[data-testid="stMetricLabel"]').textContent);
}"""
FIGURES_PX = (1920, 1440, 1400, 1100, 1000, 800, 390)


def figures_in_their_panel(gantt, check) -> None:
    """Every figure of "Figures" stands inside its panel, whatever the width: they wrap."""
    page = gantt.page
    size = page.viewport_size
    page.get_by_text("Figures", exact=True).click()
    panel = page.locator(".st-key-gantt_hero")
    panel.wait_for()
    for width in FIGURES_PX:
        page.set_viewport_size({"width": width, "height": 900})
        page.wait_for_timeout(700)
        cut = ", ".join(panel.evaluate(FIGURES_CUT)) or "none"
        check(f"Figures at {width} px: every figure is in its panel (cut: {cut})", cut == "none")
    page.set_viewport_size(size)
    page.wait_for_timeout(700)
    page.get_by_text("Figures", exact=True).click()


# whether the page's name and the context banner share any pixel
TITLE_OVER_BANNER = """() => {
  const name = document.querySelector('.st-key-gantt_page h1').getBoundingClientRect();
  const banner = document.querySelector('.st-key-context_banner').getBoundingClientRect();
  return name.right > banner.left && banner.right > name.left && name.bottom > banner.top && banner.bottom > name.top;
}"""
TITLE_PX = (1440, 700, 390, 320)


def title_clear_of_the_banner(gantt, check) -> None:
    """The page's name and the context banner do not overlap, beside each other or one under the other."""
    page = gantt.page
    size = page.viewport_size
    for width in TITLE_PX:
        page.set_viewport_size({"width": width, "height": 900})
        page.wait_for_timeout(700)
        over = page.evaluate(TITLE_OVER_BANNER)
        check(f"at {width} px the page's name stands clear of the context banner", not over)
    page.set_viewport_size(size)
    page.wait_for_timeout(700)


def columns_resize(gantt, check, phone) -> None:
    """The edge of a column follows the pointer and the arrow keys, the name takes the rest, the grid keeps its
    width; a pick, which draws the chart again, keeps the column; a double click gives its first width back."""
    if phone:  # the names alone there
        return
    gantt.press("Expand all")  # a task to pick
    page, root = gantt.page, gantt.root
    unsaid = root.locator(UNSAID_WIDTH).count()
    check(f"every separator says its width before any focus ({unsaid} do not)", unsaid == 0)
    edge = root.get_by_role("separator", name="Width of the column Float (wd)")
    first = root.evaluate(COLUMN_WIDTHS)
    drag(page, edge, -30)
    page.wait_for_timeout(200)
    dragged = root.evaluate(COLUMN_WIDTHS)
    widths = f"column {first['float']} -> {dragged['float']} px, name {first['name']} -> {dragged['name']} px"
    is_moved = abs(dragged["float"] - first["float"] - 30) <= 2 and abs(first["name"] - dragged["name"] - 30) <= 2
    check(f"a column's edge dragged 30 px widens it ({widths})", is_moved and dragged["grid"] == first["grid"])
    edge.press("ArrowRight")
    narrowed = root.evaluate(COLUMN_WIDTHS)
    check(f"the right arrow moves the edge right ({narrowed['float']} px)", narrowed["float"] < dragged["float"])
    check("the edge says its width", edge.get_attribute("aria-valuenow") == str(narrowed["float"]))
    root.locator(".gcol .row.task").first.click()
    settle(page)
    check("the column keeps its width after a pick", root.evaluate(COLUMN_WIDTHS)["float"] == narrowed["float"])
    edge.dblclick()
    page.wait_for_timeout(200)
    back = root.evaluate(COLUMN_WIDTHS)["float"]
    check(f"a double click gives its first width back ({back} px)", back == first["float"])


# counts the listeners the chart leaves on the window, in window.scrollListeners
COUNT_LISTENERS = """() => {
  window.scrollListeners = 0;
  for (const [name, step] of [['addEventListener', 1], ['removeEventListener', -1]]) {
    const original = window[name];
    window[name] = function (type, ...rest) {
      if (type === 'scroll') window.scrollListeners += step;
      return original.call(this, type, ...rest);
    };
  }
}"""


def leaves_nothing_behind(gantt, check) -> None:
    """Each pick draws the chart again: the drawing before is let go, not kept by a listener of the window."""
    gantt.press("Expand all")
    gantt.page.evaluate(COUNT_LISTENERS)
    for index in range(3):
        gantt.root.locator(".gcol .row.task:not(.sel)").nth(index).click()
        settle(gantt.page)
    added = gantt.page.evaluate("window.scrollListeners")
    check(f"three picks leave no listener behind ({added} more)", added <= 0)


# what the browser keeps of the drawing sent (gantt.js: host.xsDrawn): marked, read or lost
DRAWN = """(root, action) => {
  let host = root;
  while (!host.xsDrawn) host = host.parentNode;
  if (action === 'mark') host.xsDrawn.isMarked = true;
  if (action === 'lose') host.xsDrawn = { drawing: 'another' };
  return Boolean(host.xsDrawn.isMarked);
}"""


def rows_sent_once(gantt, check) -> None:
    """A pick keeps the rows the browser holds; a browser that lost them asks for them, and the chart is drawn."""
    gantt.press("Expand all")
    tasks = gantt.root.locator(".gcol .row.task:not(.sel)")
    gantt.root.evaluate(DRAWN, "mark")
    tasks.first.click()
    settle(gantt.page)
    check("a pick does not send the rows again", gantt.root.evaluate(DRAWN, "read"))
    gantt.root.evaluate(DRAWN, "lose")
    code = tasks.nth(1).locator(".code").inner_text()
    tasks.nth(1).click()
    settle(gantt.page)
    picked = gantt.root.locator(".gcol .row.sel .code").inner_text()
    check(f"the rows lost are sent again: {code} is picked ({picked})", picked == code)
    check("and only then", not gantt.root.evaluate(DRAWN, "read"))


ANSWER_MS = 250  # a click is marked before the page has answered, which takes it longer on a large schedule


def click_a_task(gantt) -> tuple[str, int]:
    """Click the first task that is not selected; return its Task ID and the milliseconds until its row is
    marked and its sheet open (5,000 at most). Every branch is opened first; the page's run is not waited for."""
    gantt.press("Expand all")
    row = gantt.root.locator(".gcol .row.task:not(.sel)").first
    code = row.locator(".code").inner_text()
    waited_ms = row.evaluate("""async row => {
      const start = performance.now(), root = row.getRootNode();
      const code = row.querySelector('.code').textContent;
      row.click();
      while (root.querySelector('.panel .code')?.textContent !== code || !root.querySelector('.row.sel')) {
        if (performance.now() - start > 5000) break;
        await new Promise(requestAnimationFrame);
      }
      return Math.round(performance.now() - start);
    }""")
    return code, waited_ms


def answers_at_once(gantt, check) -> None:
    """A click on a task marks its row and opens its sheet in the browser, without waiting for the page's run."""
    code, waited_ms = click_a_task(gantt)
    check(f"a click on {code} is marked and its sheet opened in {waited_ms} ms", waited_ms <= ANSWER_MS)
    settle(gantt.page)
    titles = gantt.root.locator(".panel .side-title").all_inner_texts()
    check(f"its relationships follow ({', '.join(titles)})", len(titles) == 2)


def tasks_page(page, check) -> None:
    """The Tasks page keeps its grid alone (no timeline, no sideways scroll, no separator) and its rows at a click."""
    size = page.viewport_size
    page.set_viewport_size({"width": 1440, "height": 900})  # the sidebar, shut on a phone, is at hand
    open_page(page, "tasks")
    page.set_viewport_size(size)
    page.wait_for_timeout(700)
    gantt = Gantt(page)
    state = gantt.state()
    shown = gantt.root.locator(".tcol").evaluate("node => getComputedStyle(node).display")
    separators = gantt.root.locator(".splitter:not(.column)").count()
    unsaid = gantt.root.locator(UNSAID_WIDTH).count()
    check(f"Tasks page: every column says its width before any focus ({unsaid} do not)", unsaid == 0)
    wide = state["grid"] > 0.8 * gantt.root.bounding_box()["width"]
    is_narrow = size["width"] <= NARROW_PX[0]  # the columns scroll sideways there
    detail = f"timeline {shown}, overflow {state['overflow']:.0f} px, {state['rows']} rows, {separators} separator"
    check(
        f"Tasks page: the grid alone, across the page ({detail}, grid {state['grid']:.0f} px)",
        shown == "none" and (is_narrow or state["overflow"] <= 0) and state["rows"] > 0 and not separators and wide,
    )
    gantt.press("Expand all")
    gantt.root.evaluate("root => { window.keptRows = root.getRootNode().xsDrawn.rows; }")
    click_a_name(gantt, check, "Tasks page")
    page.get_by_role("button", name="Next task").click()
    settle(page)
    are_kept = gantt.root.evaluate("root => root.getRootNode().xsDrawn.rows === window.keptRows")
    picked = gantt.root.locator(".gcol .row.task.sel").count()
    check(f"Tasks page: a click and Next task send no row again ({picked} picked)", are_kept and picked == 1)
    if is_narrow:
        columns_readable(gantt, check, "Tasks page")
        scrolled_sideways(gantt, check)
    else:
        columns_readable(gantt, check, "Tasks page", CRAMPED_PX)
    if page.evaluate(HAS_HOVER):
        wheel_over_tasks_tooltip(gantt, check)


def wheel_over_tasks_tooltip(gantt, check) -> None:
    """The Tasks grid at 800 px has less room than its columns: the wheel over a tooltip scrolls them sideways."""
    page, tip = gantt.page, gantt.root.locator(".tip")
    size = page.viewport_size
    page.set_viewport_size({"width": 800, "height": 700})
    page.wait_for_timeout(700)
    cut = gantt.state()["overflow"]
    check(f"Tasks page at 800 px: the columns scroll sideways ({cut:.0f} px)", cut > 0)
    name = gantt.root.locator(".gcol .row.task .name").nth(1).bounding_box()
    at = (name["x"] + 60, name["y"] + name["height"] / 2)
    for gesture, key, turn in (("Shift and the wheel", "Shift", (0, 120)), ("the wheel sideways", None, (120, 0))):
        gantt.scroller.evaluate("scroller => { scroller.scrollLeft = 0; scroller.scrollTop = 0; }")
        page.mouse.move(1, 1)
        page.wait_for_timeout(500)
        point_at(page, *at)
        reach_the_tip(page, tip)
        shown = tip.is_visible()
        if key:
            page.keyboard.down(key)
        page.mouse.wheel(*turn)
        if key:
            page.keyboard.up(key)
        page.wait_for_timeout(500)
        moved = gantt.state()["scroll"]
        check(f"{gesture} on a Tasks tooltip scrolls the columns ({moved} px)", shown and moved > 0)
    page.set_viewport_size(size)
    page.wait_for_timeout(700)


def run_suite(browser, address, theme, size, shots, check, only=None, units=1) -> list[str]:
    """Every check on a freshly opened Gantt page, in one theme at one size; returns the console errors."""
    width, height = WIDTHS[size]
    errors = []
    phone = size == "phone"
    context = browser.new_context(viewport={"width": 1440, "height": 900}, color_scheme=theme, has_touch=phone)
    page = context.new_page()
    page.set_default_timeout(15_000)
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(address)
    page.wait_for_selector("[data-testid=stSidebar]", timeout=60_000)
    settle(page)
    load_series(page)
    open_page(page, "gantt")  # the sidebar is at hand on a desktop; the phone is sized after
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(700)
    gantt = Gantt(page)
    groups = [
        (centred_on_opening, (gantt, check)),
        (scales, (gantt, check, shots, f"{theme}-{size}", phone or units > 1)),
        (upper_labels, (gantt, check)),
        (tick_labels, (gantt, check)),
        (scrollbar_room, (gantt, check)),
        (moves_together, (gantt, check)),
        (keeps_the_centre, (gantt, check, phone)),
        (keyboard_and_touch, (gantt, check, phone)),
        (narrow_columns, (gantt, check, phone)),
        (picked_stays_in_sight, (gantt, check)),
        (bar_brought_in_sight, (gantt, check)),
        (stays_aligned, (gantt, check)),
        (whole_project, (gantt, check)),
        (splitter_and_fit, (gantt, check)),
        (columns_resize, (gantt, check, phone)),
        (figures_in_their_panel, (gantt, check)),
        (title_clear_of_the_banner, (gantt, check)),
        (answers_at_once, (gantt, check)),
        (leaves_nothing_behind, (gantt, check)),
        (rows_sent_once, (gantt, check)),
        (full_screen, (gantt, check)),
        (trace_logic, (gantt, check)),
        (trace_moves, (gantt, check)),
        (gantt_tooltip, (gantt, check)),
        (trace_tooltip, (gantt, check)),
        (relationship_changes, (gantt, check)),
        (bar_on_two_lines, (gantt, check)),
        (lists_keep_focus, (gantt, check)),
        (row_keyboard, (gantt, check)),
        (click_keeps_focus, (gantt, check)),
        (find_keeps_its_text, (gantt, check)),
        (focus_after_the_sheet, (gantt, check)),
        (bar_contrast, (gantt, check)),
        (menu_and_tabs, (gantt, check)),
        *([] if phone else [(scaled_pages, (gantt, check)), (scaled_gantt, (gantt, check))]),
        (tasks_page, (page, check)),
    ]
    for group, arguments in groups:
        if only not in (None, "all") and group.__name__ != only:
            continue
        print(f"-- {theme} {size}: {group.__name__}", flush=True)
        try:
            group(*arguments)
        except Exception as error:  # a check that cannot run is a failed check, the others still run
            check(f"{group.__name__} could not run: {type(error).__name__} {str(error).splitlines()[0]}", False)
    context.close()
    return errors


def main(argv=None) -> int:
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--address", help="the address of an app already running on the demo series")
    parser.add_argument("--shots", type=Path, help="a folder for a picture of each scale")
    parser.add_argument("--only", help="the name of one group of checks, for work on it")
    parser.add_argument("--theme", choices=THEMES, help="one theme alone, to run the suites side by side")
    parser.add_argument("--size", choices=list(WIDTHS), help="one size alone, likewise")
    parser.add_argument("--units", type=int, default=1, help="process units of the demo project (xerscope sample)")
    parser.add_argument("--chromium", help="path of a Chromium executable, when Playwright's own is not installed")
    args = parser.parse_args(argv)
    results = []

    def check(what: str, held: bool) -> None:
        results.append(held)
        print(("ok    " if held else "FAIL  ") + what, flush=True)

    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    with contextlib.ExitStack() as stack:
        address = args.address or stack.enter_context(demo_app(units=args.units))
        playwright = stack.enter_context(sync_playwright())
        # classic scrollbars, as on a desktop: the sideways one takes room from the rows
        browser = playwright.chromium.launch(
            executable_path=args.chromium, args=["--no-sandbox"], ignore_default_args=["--hide-scrollbars"]
        )
        errors = [
            error
            for theme in ([args.theme] if args.theme else THEMES)
            for size in ([args.size] if args.size else WIDTHS)
            for error in run_suite(browser, address, theme, size, args.shots, check, args.only, args.units)
        ]
        for alone in (links_after_a_click, find_through_the_wait):  # each its own app, slowed
            if args.only in (None, "all", alone.__name__):
                print(f"-- {alone.__name__}", flush=True)
                alone(browser, check)
        browser.close()
    if not results:  # --only named no group, or one that the size left out
        check("no group of checks ran", False)
    check(f"no console error ({len(errors)}){': ' + errors[0] if errors else ''}", not errors)
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
