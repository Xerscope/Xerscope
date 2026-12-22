"""Each rule names its source (CONTRIBUTING.md, Rules: "`source` field of the TOML").

Checked on every metric of the standards xerscope ships in src/xerscope/standards/. The user's
template (custom-template.toml) is left out: its metrics are the user's own.
"""

import tomllib
from pathlib import Path

import pytest

STANDARDS = Path(__file__).parents[1] / "src" / "xerscope" / "standards"
SHIPPED = ("dcma", "decm", "integrity", "p6")


def metrics_of(standard_name):
    """The ``[[metric]]`` tables of one shipped standard, as the TOML writes them."""
    text = (STANDARDS / f"{standard_name}.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)["metric"]


def has_source(metric):
    """Whether the metric's ``source`` field holds text."""
    return bool(str(metric.get("source", "")).strip())


@pytest.mark.oracle("property")
def test_the_shipped_standards_are_the_ones_listed_here():
    """A standard added to the folder enters SHIPPED, so that the test below reads it."""
    found = {path.stem for path in STANDARDS.glob("*.toml")}
    assert found == {*SHIPPED, "custom-template"}


@pytest.mark.oracle("property")
@pytest.mark.parametrize("standard_name", SHIPPED)
def test_every_metric_of_a_shipped_standard_names_its_source(standard_name):
    metrics = metrics_of(standard_name)
    assert metrics, f"{standard_name}.toml holds no metric"
    without_source = [metric["id"] for metric in metrics if not has_source(metric)]
    assert not without_source, f"{standard_name}.toml, no `source`: {without_source}"
