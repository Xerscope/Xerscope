"""The Ask field of a page, in parts.

``text`` (folding, tokens, typo distance), ``lexicon`` and ``generated`` (a company's trade words, the files'
variants), ``glossary`` (generic trade words in both languages), ``grammar`` (the phrase table and the expression
tree), ``clauses`` (dates, comparisons), ``vocab`` (the file's own labels), ``lexer`` (tokens to items), ``parser``
(items to expressions), ``names`` (where the file holds a word), ``labels`` (an expression in words), ``funnel`` (the
tasks it names), ``proposals`` (what each word may mean, the tasks the reader's picks give).
``analysis.query`` is the one entry point the rest of xerscope imports.
"""
