"""scripts/gantt_check.py: a run that checks nothing fails. No browser is opened here."""

import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import gantt_check  # noqa: E402


class _Playwright:
    """Stands for sync_playwright(): a browser that only launches and closes."""

    def __enter__(self):
        browser = types.SimpleNamespace(close=lambda: None)
        return types.SimpleNamespace(chromium=types.SimpleNamespace(launch=lambda **options: browser))

    def __exit__(self, *error):
        return False


@pytest.mark.oracle("property")
def test_a_run_in_which_no_group_of_checks_ran_fails(monkeypatch, capsys):
    """--only with a name no group has, or with one the phone size leaves out, runs nothing."""
    fake = types.ModuleType("playwright.sync_api")
    fake.sync_playwright = _Playwright
    monkeypatch.setitem(sys.modules, "playwright", types.ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", fake)
    monkeypatch.setattr(gantt_check, "run_suite", lambda *arguments: [])  # no group matched: no check
    assert gantt_check.main(["--address", "http://app", "--only", "scaled_pages", "--size", "phone"]) == 1
    assert "FAIL  no group of checks ran" in capsys.readouterr().out
