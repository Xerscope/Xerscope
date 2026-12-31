"""How was the result of a check computed, in words a reviewer can redo: the arithmetic and what was counted.

The app shows it next to every check. Worked example (P6-01 "Logic", target "< 5%", on 4 activities: A, B, C
linked finish to start, D not linked, none started):

    explanation = explain(result)
    explanation.formula     # "3 open-ended / 4 checked = 75.0 %"
    explanation.verdict     # "75.0 % misses the target < 5 %."
    explanation.population  # ["Excludes: completed tasks.", "No predecessor required for: started tasks."]

The words "open-ended" and "checked", and the two population lines, come from the header of the rule's
docstring. The other sentences of the population are written from the parameters the check ran with.

Nothing here recomputes a result: it only reads the CheckResult and the metric's parameters, so the
explanation can never disagree with the number.

Read in this order:

1. ``explanation``: what is shown for one result.
2. ``arithmetic``: the formula, the verdict, and what passes.
3. ``settings``: the sentences written from the parameters: what is left out, what is flagged.
4. ``rule_notes``: the sentences particular to one rule.
5. ``words``: the labels shared by the sentences.
6. ``critical``: what "critical" means in an update.
"""

from ..checks import fmt_value
from .critical import critical_definition
from .explanation import Explanation, explain
from .settings import settings_lines
from .words import LINKS_TEXT, noun

__all__ = ["LINKS_TEXT", "Explanation", "critical_definition", "explain", "fmt_value", "noun", "settings_lines"]
