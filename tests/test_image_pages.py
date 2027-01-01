"""scripts/image_pages.py, which the container job runs inside the image: it fails when a page does not run.

Run here on the installed packages; the image itself is built in CI only.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from xerscope.cli import main

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts" / "image_pages.py"
PAGES = sorted(path.name for path in (ROOT / "src" / "xerscope" / "app" / "views").glob("*.py"))


@pytest.fixture(scope="module")
def demo(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("demo")
    assert main(["sample", "--out", str(folder)]) == 0
    return folder


def run(demo: Path, packages: list[Path]) -> subprocess.CompletedProcess:
    """Run the script as the job does, from standard input, with ``packages`` first on the path."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("XERSCOPE_")}
    env |= {"XERSCOPE_DATA": str(demo), "PYTHONPATH": os.pathsep.join(map(str, packages))}
    return subprocess.run(
        [sys.executable, "-"],
        input=SCRIPT.read_text(encoding="utf-8"),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


@pytest.mark.oracle("property")
def test_every_page_runs_on_the_demo_files(demo):
    result = run(demo, [ROOT / "src"])
    assert result.returncode == 0, result.stdout + result.stderr
    assert [line.removesuffix(": ran") for line in result.stdout.splitlines()[:-1]] == [
        page
        for page in PAGES
        if page != "sessions.py"  # the menu of a signed-in reader alone holds it
    ]


@pytest.mark.oracle("property")
def test_a_package_that_does_not_import_fails(demo, tmp_path):
    """A wheel that is there and does not load: the health address and `xerscope info` both still answer."""
    (tmp_path / "plotly").mkdir()
    (tmp_path / "plotly" / "__init__.py").write_text("raise ImportError('no plotly in this image')\n")
    result = run(demo, [tmp_path, ROOT / "src"])
    assert result.returncode != 0 and "no plotly in this image" in result.stderr


@pytest.mark.oracle("property")
def test_a_page_that_raises_after_the_first_fails_and_is_named(demo, tmp_path):
    shutil.copytree(ROOT / "src" / "xerscope", tmp_path / "xerscope", ignore=shutil.ignore_patterns("__pycache__"))
    with (tmp_path / "xerscope" / "app" / "views" / "tasks.py").open("a", encoding="utf-8") as page:
        page.write("\nraise RuntimeError('broken page')\n")
    result = run(demo, [tmp_path])
    assert result.returncode != 0 and "tasks.py: ['broken page']" in result.stderr
