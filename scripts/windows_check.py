"""The Files window in a browser: what it shows is what the server counts.

Starts the app on the demo series (like scripts/accessibility.py) and replays the scenario of the bug
AppTest cannot see, because it has no browser-side widget state: tick three files, Done, Esc on the
Baseline window the app opens by itself (the page then stops with st.stop()), reopen the Baseline window
(B), pick "Separate baseline file", go to the Files window by its link, where
Done waits for that file; pick another baseline, Done. At each step the counter
("3 of 8 ticked") must equal the boxes ticked in the page, and Done must not unload the series. A tick
made in the Files window must still be there after a visit to the Baseline window and back. Clear must
disable Done while a series is loaded. Before that, files uploaded and cancelled by Esc must leave no box
in the reopened window and not be read. A truncated file and the double of a status date, uploaded, have
their box disabled; a box focused with the keyboard shows a ring; Done's Ctrl+Enter badge shows on a desktop
and is hidden on a phone. On a screen scaled at 300 % the Files window lists several files at once, and the
Baseline window shows its fields and Done without a scroll.

    uv sync --locked --group accessibility
    uv run playwright install chromium
    uv run python scripts/windows_check.py

Exit status 0 when every check holds, 1 otherwise; each check prints one line.
"""

import argparse
import re
import sys
import tempfile
from pathlib import Path

from accessibility import demo_app, pick_baseline, settle
from gantt_check import SCALED

TICKED = 3
UPLOAD_BOXES = "[role=dialog] .st-key-files_list_upload [data-testid=stCheckbox] input"
BOXES = "[role=dialog] .st-key-files_list_folder [data-testid=stCheckbox] input"
DONE_BADGE = "[role=dialog] .st-key-files_done button kbd"
RING = "input => getComputedStyle(input.closest('label').querySelector('span + div')).outlineStyle"
OTHER_WINDOW = re.compile("›$")  # the link of each window's foot to the other
BASELINE_BOXES = 2  # of the Baseline window: the link by GUID, the comparison
FILES_AT_ONCE = 5  # rows of the file list in sight on opening, on a screen scaled at 300 %
# how many boxes of the open window stand whole between the top of the screen and the foot (Done), and where Done ends
IN_SIGHT = """() => {
  const foot = document.querySelector('.st-key-xd_foot').getBoundingClientRect();
  const boxes = [...document.querySelectorAll('[role=dialog] [data-testid=stCheckbox]')];
  const places = boxes.map(box => box.getBoundingClientRect());
  const shown = places.filter(box => box.top >= 0 && box.bottom <= foot.top).length;
  return {shown, of: boxes.length, floor: foot.bottom};
}"""
COUNTER = re.compile(r"(\d+) of (\d+) ticked")


def counted_and_ticked(page) -> tuple[int, int]:
    """(the number the counter says, the number of boxes ticked in the page) of the open window."""
    caption = page.locator("[role=dialog] [data-testid=stCaptionContainer]", has_text="ticked").first.inner_text()
    ticked = page.locator(BOXES).evaluate_all("boxes => boxes.filter(box => box.checked).length")
    return int(COUNTER.search(caption).group(1)), ticked


def files_line(page) -> str:
    return page.locator(".st-key-files_button").first.inner_text().split("\n")[0]


def uploads_cancelled(page, uploads: list[str], check) -> None:
    """Upload files with nothing loaded, Esc: the reopened window holds no box of them and Done reads nothing.

    The page stops under the window, so the server keeps the upload the browser forgot.
    """
    page.keyboard.press("f")
    settle(page)
    page.locator("[role=dialog] [data-testid=stFileUploader] input[type=file]").set_input_files(uploads)
    settle(page)
    shown = page.locator(UPLOAD_BOXES).count()
    check(f"the two uploaded files are listed ({shown} boxes)", shown == len(uploads))
    page.keyboard.press("Escape")
    settle(page)
    page.keyboard.press("f")
    settle(page)
    ghosts = page.locator(UPLOAD_BOXES).count()
    check(f"window reopened after Esc: no box of the cancelled uploads ({ghosts} left)", ghosts == 0)
    page.get_by_role("button", name="Done").click()
    settle(page)
    check(f"Done reads nothing ({files_line(page)!r})", "none read" in files_line(page))


def badge_shown(page) -> bool:
    """Whether Done's Ctrl+Enter badge takes room (the button holds a second, zero-width copy for its tooltip)."""
    return page.locator(DONE_BADGE).evaluate_all(
        "badges => badges.some(badge => badge.getBoundingClientRect().width > 0)"
    )


def planted_uploads(page, planted: list[str], check) -> None:
    """Upload a good file, its double and a truncated copy: only the good one can be ticked, and it shows a ring.

    ``planted``: the good file, a copy of it under another name, a cut of it (no %E line).
    """
    page.keyboard.press("f")
    settle(page)
    check("Done's Ctrl+Enter badge shows on a desktop", badge_shown(page))
    page.locator("[role=dialog] [data-testid=stFileUploader] input[type=file]").set_input_files(planted)
    settle(page)
    disabled = page.locator(UPLOAD_BOXES).evaluate_all("boxes => boxes.map(box => box.disabled)")
    check(f"the double and the truncated upload have their box disabled ({disabled})", disabled == [False, True, True])
    page.keyboard.press("Tab")
    first = page.locator(UPLOAD_BOXES).first
    first.focus()
    ring = first.evaluate(RING)
    check(f"a checkbox focused with the keyboard shows a ring (outline {ring})", ring == "solid")
    page.keyboard.press("Escape")
    settle(page)


def scaled_windows(page, check) -> None:
    """The two windows on a screen scaled at 300 %, the Files one open; it is open again at the end."""
    size = page.viewport_size
    for name, (width, height, _) in SCALED.items():
        page.set_viewport_size({"width": width, "height": height})
        settle(page)
        files = page.evaluate(IN_SIGHT)
        check(f"{name}: {files['shown']} of {files['of']} files in sight", files["shown"] >= FILES_AT_ONCE)
        page.locator("[role=dialog]").get_by_role("button", name=OTHER_WINDOW).click()
        settle(page)
        baseline = page.evaluate(IN_SIGHT)  # its boxes are under the other fields
        is_whole = baseline["shown"] == baseline["of"] == BASELINE_BOXES and baseline["floor"] <= height
        check(f"{name}: the Baseline window whole (Done ends at {baseline['floor']:.0f} px of {height})", is_whole)
        page.locator("[role=dialog]").get_by_role("button", name=OTHER_WINDOW).click()
        settle(page)
    page.set_viewport_size(size)
    settle(page)


def replay(page, uploads: list[str], planted: list[str]) -> list[tuple[str, bool]]:
    """Run the scenarios; return (what was checked, whether it held)."""
    results = []

    def check(what: str, held: bool) -> None:
        results.append((what, held))
        print(("ok    " if held else "FAIL  ") + what, flush=True)

    planted_uploads(page, planted, check)
    uploads_cancelled(page, uploads, check)
    page.keyboard.press("f")
    settle(page)
    for index in range(TICKED):
        page.locator(BOXES).nth(index).locator("xpath=ancestor::label").click()
        settle(page)
    page.get_by_role("button", name="Done").click()
    page.wait_for_selector("[role=dialog]", timeout=120_000)  # the Baseline window, opened by the app
    settle(page)
    page.keyboard.press("Escape")
    settle(page)
    page.locator(".st-key-baseline_button button").first.click()
    settle(page)
    check("the Baseline line opens the Baseline window alone", page.locator(BOXES).count() == 0)
    check("no baseline is chosen, Done waits for one", page.get_by_role("button", name="Done").is_disabled())
    pick_baseline(page, "Separate baseline file")
    page.locator("[role=dialog]").get_by_role("button", name=OTHER_WINDOW).click()
    settle(page)
    counted, ticked = counted_and_ticked(page)
    check(
        f"Files window after the link: counter {counted} equals the {ticked} boxes ticked", counted == ticked == TICKED
    )
    page.locator(BOXES).nth(TICKED).locator("xpath=ancestor::label").click()
    settle(page)
    page.locator("[role=dialog]").get_by_role("button", name=OTHER_WINDOW).click()
    settle(page)
    page.locator("[role=dialog]").get_by_role("button", name=OTHER_WINDOW).click()
    settle(page)
    counted, ticked = counted_and_ticked(page)
    check(f"tick kept over a visit to Baseline: counter {counted}, {ticked} boxes", counted == ticked == TICKED + 1)
    page.locator(BOXES).nth(TICKED).locator("xpath=ancestor::label").click()
    settle(page)
    check(
        "a separate baseline without its file keeps Done waiting", page.get_by_role("button", name="Done").is_disabled()
    )
    page.locator("[role=dialog]").get_by_role("button", name=OTHER_WINDOW).click()
    settle(page)
    pick_baseline(page, "Planned dates in each file")
    page.get_by_role("button", name="Done").click()
    settle(page)
    check(f"Done keeps the series ({files_line(page)!r})", f"{TICKED} files" in files_line(page))
    page.keyboard.press("f")
    settle(page)
    scaled_windows(page, check)
    page.get_by_role("button", name="Clear").click()
    settle(page)
    check("Clear then Done is disabled while a series is loaded", page.get_by_role("button", name="Done").is_disabled())
    page.set_viewport_size({"width": 390, "height": 844})
    settle(page)
    bottom = page.get_by_role("button", name="Done").bounding_box()
    check("Done's Ctrl+Enter badge is hidden on a phone", not badge_shown(page))
    check(f"Done in view on a phone without scrolling (bottom at {bottom['y'] + bottom['height']:.0f} of 844)",
          bottom["y"] + bottom["height"] <= 844)  # fmt: skip
    return results


def plant(good: Path, folder: Path) -> list[str]:
    """Write the double and the truncated copy of ``good`` in ``folder``; return the three paths, good first."""
    double, cut = folder / "zz-double.xer", folder / "zz-cut.xer"
    double.write_bytes(good.read_bytes())
    cut.write_bytes(good.read_bytes().rsplit(b"%E", 1)[0])
    return [str(good), str(double), str(cut)]


def main(argv=None) -> int:
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--chromium", help="path of a Chromium executable, when Playwright's own is not installed")
    args = parser.parse_args(argv)
    from xerscope.sample import generate

    with demo_app() as address, sync_playwright() as playwright, tempfile.TemporaryDirectory() as folder:
        generate(folder, weeks=2)
        uploads = sorted(str(path) for path in Path(folder).glob("*.xer"))
        planted = plant(Path(uploads[0]), Path(folder))
        browser = playwright.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"])
        page = browser.new_context(viewport={"width": 1440, "height": 1400}).new_page()
        page.goto(address)
        page.wait_for_selector("[data-testid=stSidebar]", timeout=60_000)
        settle(page)
        results = replay(page, uploads, planted)
        browser.close()
    return 0 if all(held for _, held in results) else 1


if __name__ == "__main__":
    sys.exit(main())
