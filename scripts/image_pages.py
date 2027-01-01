"""Run every page of the app on the demo files with the Python of the image, and fail on the first that raises.

    docker run --rm -i -v exports:/data:ro -e XERSCOPE_DATA=/data/sample \
      --entrypoint /app/.venv/bin/python IMAGE - < scripts/image_pages.py

The health address answers without running a page, so an image whose pages do not run passes it
(Streamlit runs the script for a session only). Streamlit's AppTest runs the app's script in this
process: the image's packages are exercised, its port and WebSocket are not. XERSCOPE_DATA holds the
files of `xerscope sample`. The script is read from standard input: the image holds no copy of it.
"""

import os
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

import xerscope

APP = Path(xerscope.__file__).parent / "app"
SIGNED_IN_ONLY = {"sessions.py"}  # in the menu of the remote stack's signed-in readers alone
TIMEOUT_S = 120


def stop_on_exception(at: AppTest, what: str) -> None:
    """Exit with the error when the run of the page raised."""
    if at.exception:
        sys.exit(f"{what}: {[error.value for error in at.exception]}")


def click(at: AppTest, key: str) -> None:
    at.button(key=key).click()
    at.run()
    stop_on_exception(at, f"after the button {key}")


def read_demo_files(at: AppTest) -> None:
    """Tick every file of the folder, then measure against the first update, as a reader does."""
    click(at, "files_button")
    for box in at.checkbox:
        if box.key and box.key.startswith("read:"):
            box.check()
    at.run()
    click(at, "files_done")
    choice = next(box for box in at.selectbox if box.key and box.key.startswith("baseline:bl_choice@"))
    choice.select_index(1)  # the first update: the demo files hold no baseline, and 0 asks for another file
    at.run()
    click(at, "files_done")


def main() -> None:
    os.environ["XERSCOPE_SYNC_LOAD"] = "1"  # the files are read within the run: AppTest returns when it ends
    at = AppTest.from_file(str(APP / "streamlit_app.py"), default_timeout=TIMEOUT_S).run()
    stop_on_exception(at, "first page")
    read_demo_files(at)
    if not at.metric:
        sys.exit("the overview shows no figure: the demo files were not read")
    pages = sorted(page.name for page in (APP / "views").glob("*.py") if page.name not in SIGNED_IN_ONLY)
    for page in pages:
        at.switch_page(f"views/{page}").run()
        stop_on_exception(at, page)
        print(f"{page}: ran")
    print(f"{len(pages)} pages ran")


if __name__ == "__main__":
    main()
