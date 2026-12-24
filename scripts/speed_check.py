"""How fast the app answers in a browser, on a project of over 3,000 activities.

Starts the app on the demo series (scripts/accessibility.py: demo_app, 120 process units), reads it and
times in a headless Chromium:

- each page: from the click that asks for it to the end of the last script run it starts (the Gantt asks
  for a second one, for its links), once its analyses are cached (the median of REPEATS openings); the
  first opening, which computes them, is one sample: it is shown and not judged;
- the Gantt, where the browser answers alone: a click on a task until its sheet is open, and the timeline
  scrolled sideways one step per frame (the frame time 19 frames in 20 stay under).

    uv sync --locked --group accessibility
    uv run playwright install chromium
    uv run python scripts/speed_check.py --json head.json [--source base/src] [--against base.json]
        [--markdown FILE] [--units UNITS] [--chromium PATH]

A time depends on the machine: a run is judged against another run made on the same machine, never
against figures kept in the repository. ``--source`` runs the app from the ``src`` of another checkout (the
base of a pull request); ``--against`` compares with the figures of such a run and exits 1 when a measure
of a kind FLOOR_MS names is slower than ``allowance`` lets it be. The ``speed`` workflow does both on
each pull request that touches the app.

Not seen: the time to read the files, a phone, and what a slower network would add (the app is local).
"""

import argparse
import contextlib
import json
import statistics
import sys
from pathlib import Path

from accessibility import PAGES, demo_app, open_by_address, settle
from gantt_check import Gantt, click_a_task, load_series, open_page

UNITS = 120  # process units of the demo project: over 3,000 activities (xerscope sample)
REPEATS = 3  # openings of each page after the first one
SCROLL_FRAMES = 120
TOLERANCE = 0.30  # a measure may be this much slower than the base: two runs on one machine differ
FLOOR_MS = {"page": 100.0, "gantt": 16.0}  # and by this many milliseconds more: a short time varies most
QUIET_MS = 400  # a page is drawn once no script run has started for this long after the last one ended
OPENED_MS = """([name, quietMs]) => new Promise(done => {
  const app = document.querySelector('[data-testid=stApp]'), start = performance.now();
  let ended = 0, quiet = 0;
  const watch = new MutationObserver(() => {
    clearTimeout(quiet);
    if (app.getAttribute('data-test-script-state') !== 'notRunning') return;
    ended = performance.now() - start;
    quiet = setTimeout(() => { watch.disconnect(); done(ended); }, quietMs);
  });
  watch.observe(app, {attributes: true, attributeFilter: ['data-test-script-state']});
  history.pushState({}, '', '/' + name);
  dispatchEvent(new PopStateEvent('popstate'));
})"""
FRAMES_MS = """async (scroller, frames) => {
  const times = [];
  let last = performance.now();
  for (let frame = 0; frame < frames; frame++) {
    scroller.scrollLeft += 30;
    await new Promise(requestAnimationFrame);
    const now = performance.now();
    times.push(now - last);
    last = now;
  }
  return times;
}"""


def allowance(name: str, base_ms: float) -> float:
    """The slowest time the measure ``name`` may take when the base took ``base_ms``."""
    return base_ms * (1 + TOLERANCE) + FLOOR_MS[name.split(" ", 1)[0]]


def is_judged(name: str) -> bool:
    """Say whether the measure ``name`` is compared with the base: its first word is a kind of FLOOR_MS."""
    return name.split(" ", 1)[0] in FLOOR_MS


def slower_measures(base: dict[str, float], head: dict[str, float]) -> list[str]:
    """The judged measures of ``head`` slower than their allowance, one line each; a measure ``base`` lacks is new."""
    return [
        f"{name}: {base[name]:.0f} -> {time_ms:.0f} ms (allowed {allowance(name, base[name]):.0f})"
        for name, time_ms in head.items()
        if is_judged(name) and name in base and time_ms > allowance(name, base[name])
    ]


def markdown(head: dict[str, float], base: dict[str, float] | None) -> str:
    """The measures as a table, beside those of ``base`` when there is one."""
    lines = ["| Measure | Base (ms) | Now (ms) |", "|---|---:|---:|"]
    for name, time_ms in head.items():
        before = f"{base[name]:.0f}" if base and name in base else "–"
        lines.append(f"| {name} | {before} | {time_ms:.0f} |")
    return "\n".join(lines) + "\n"


def page_times(page) -> dict[str, float]:
    """Open every page REPEATS + 1 times, in the menu's order; return the median without the first time, and
    the first time under a name that is not judged."""
    times: dict[str, list[float]] = {name: [] for name in PAGES}
    for _ in range(REPEATS + 1):
        for name in PAGES:
            times[name].append(page.evaluate(OPENED_MS, [name, QUIET_MS]))
    measures = {}
    for name, opened in times.items():
        title = name or "overview"
        measures[f"page {title}"] = statistics.median(opened[1:])
        measures[f"first opening of {title}"] = opened[0]
    return measures


def gantt_times(page) -> dict[str, float]:
    """Time what the Gantt does without a run of the page: a click on a task, and a sideways scroll."""
    open_page(page, "gantt")
    gantt = Gantt(page)
    _, click_ms = click_a_task(gantt)
    settle(page)
    gantt.pick("Week")  # the scale that scrolls the furthest
    frames = gantt.scroller.evaluate(FRAMES_MS, SCROLL_FRAMES)
    return {
        "gantt click to sheet": float(click_ms),
        "gantt scroll frame, 95th percentile": statistics.quantiles(frames, n=20)[-1],
    }


def measure(address: str, chromium: str | None) -> dict[str, float]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chromium, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(address)
        settle(page)
        load_series(page)
        open_by_address(page, PAGES[-1])  # the first timed opening is a change of page like the others
        measures = page_times(page) | gantt_times(page)
        browser.close()
    return measures


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--json", type=Path, required=True, help="where to write the measures")
    parser.add_argument("--source", type=Path, help="the src folder of another checkout, to run its app")
    parser.add_argument("--against", type=Path, help="the measures of a base run, to compare with")
    parser.add_argument("--markdown", type=Path, help="a file the table is added to")
    parser.add_argument("--units", type=int, default=UNITS, help="process units of the demo project")
    parser.add_argument("--chromium", help="path of a Chromium executable, when Playwright's own is not installed")
    args = parser.parse_args(argv)
    source = {"PYTHONPATH": str(args.source.resolve())} if args.source else None
    with contextlib.ExitStack() as stack:
        address = stack.enter_context(demo_app(source, units=args.units))
        head = measure(address, args.chromium)
    args.json.write_text(json.dumps(head, indent=1) + "\n", encoding="utf-8")
    base = json.loads(args.against.read_text(encoding="utf-8")) if args.against else None
    table = markdown(head, base)
    print(table, flush=True)
    if args.markdown:
        with args.markdown.open("a", encoding="utf-8") as summary:
            summary.write(table)
    slower = slower_measures(base, head) if base else []
    for line in slower:
        print("SLOWER  " + line, flush=True)
    return 1 if slower else 0


if __name__ == "__main__":
    sys.exit(main())
