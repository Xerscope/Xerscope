"""How the baseline of an update relates to it (``Baseline.kind``), as the app chose it.

The kind is shown with every result. Only "in file" and "exact" are what P6 measured against.
"""

KIND_IN_FILE = "in file"  # the P6 Project Baseline held by the update's own file
KIND_EXACT = "exact"  # the baseline the update names, read from the P6 XML export
KIND_PROBABLE = "probable"  # a copy of the same generation, or the loaded update the pointer names
KIND_CHOSEN = "chosen"  # one of the candidates of an undecided update, chosen in the window
KIND_FALLBACK = "fallback"  # the window's "When a file has no baseline"
KIND_PLANNED = "planned"  # the planned dates (target_*) of the update itself
KIND_PICKED = "picked"  # picked in the window for the latest update: a separate file or a loaded update
KIND_NONE = "none"  # no baseline
KIND_TEXT = {  # how the app and the reports name each kind
    KIND_IN_FILE: "the baseline of its file",
    KIND_EXACT: "the baseline it names, from the export",
    KIND_PROBABLE: "an uncertain baseline",
    KIND_CHOSEN: "a baseline chosen in the window",
    KIND_FALLBACK: "the fallback",
    KIND_PLANNED: "its planned dates",
    KIND_PICKED: "the baseline picked for it",
    KIND_NONE: "no baseline",
}
