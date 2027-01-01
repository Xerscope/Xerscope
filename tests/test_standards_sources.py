"""Each rule names its source (CONTRIBUTING.md, Rules: "`source` field of the TOML").

Checked on every metric of the standards xerscope ships in src/xerscope/standards/. The user's
template (custom-template.toml) is left out: its metrics are the user's own.
"""

import re
import tomllib
from pathlib import Path

import pytest

from xerscope.analysis.quality.rules import RULES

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


QUOTED_LINE = re.compile(r"""['"]((?:Invalid Progress|Activities|Tasks)[^'"]*)['"]""")
# the metrics whose docstring quotes a line of P6's report or scheduling log, not a sentence of its help
QUOTING = {
    "p6": ("P6-10a", "P6-10b", "P6-15", "P6-16", "P6-17"),
    "integrity": ("INT-04", "INT-05", "INT-06", "INT-07", "INT-08"),
}


@pytest.mark.oracle("property")
@pytest.mark.parametrize("standard_name", ["p6", "integrity"])
def test_a_line_a_rule_quotes_from_p6_is_written_as_p6_writes_it(standard_name):
    """A P6 report or log line between quotation marks in a docstring is one its standard file holds: P6 says
    Activities and Data Date where xerscope says tasks and status date, and a reader searches for P6's words."""
    path = STANDARDS / f"{standard_name}.toml"
    written = " ".join(path.read_text(encoding="utf-8").split())
    quoted = [
        (metric["id"], line)
        for metric in metrics_of(standard_name)
        if metric["id"] in QUOTING[standard_name]
        for line in QUOTED_LINE.findall(" ".join(RULES[metric["rule"]].function.__doc__.split()))
    ]
    assert quoted
    assert [(metric_id, line) for metric_id, line in quoted if line not in written] == []
