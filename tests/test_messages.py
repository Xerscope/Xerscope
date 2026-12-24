"""The messages of the app: one short sentence each, in the words of the reader, the cause under a "Why" button."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import xerscope

pytestmark = pytest.mark.oracle("standard")


def _sentences() -> list[tuple[str, str]]:
    """Each sentence given to ``ui.Notice`` in the app, a value put in it read as one word, and where it is."""
    found = []
    for path in sorted((Path(xerscope.__file__).parent / "app").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            is_notice = isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "Notice"
            named = isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "sentence"
            text = node.args[0] if is_notice else node.value if named else None
            if isinstance(text, ast.Constant):
                found.append((f"{path.name}:{node.lineno}", text.value))
            if isinstance(text, ast.JoinedStr):
                parts = [part.value if isinstance(part, ast.Constant) else "X" for part in text.values]
                found.append((f"{path.name}:{node.lineno}", "".join(parts)))
    return found


def test_a_message_is_one_short_sentence_in_the_words_of_the_reader():
    """docs/refactor-front-plan.md, P18: at most 15 words, none of the tool's own; the cause goes under "Why"."""
    sentences = _sentences()
    assert len(sentences) >= 15
    own_words = ("fallback", "undecided", "probable", "block", "flag", "proj_id", "window's choice")
    wrong = [
        (where, text)
        for where, text in sentences
        if len(text.split()) > 15 or any(word in text.lower() for word in own_words)
    ]
    assert not wrong
