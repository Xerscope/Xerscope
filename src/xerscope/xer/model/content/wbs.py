"""The WBS of the project, each element with its path from the top level.

Example: under the project node, "ENG" (seq_num 2, name Engineering) holds "DWG" (seq_num 10). DWG has
``wbs_code`` "ENG.DWG", ``wbs_l1`` "ENG · Engineering" and ``wbs_sort`` "000002.000010".
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ... import validate
from ...load_warnings import STRUCTURE, LoadWarning
from ...parser import RawXer, XerError
from ..cells import ensure_columns, require_columns, require_unique

WBS_COLUMNS_OF_A_FILE_WITHOUT_WBS = [
    "wbs_id",
    "wbs_code",
    "wbs_name",
    "wbs_l1",
    "wbs_sort",
    "ev_compute_type",
    "ev_user_pct",
    "ev_etc_compute_type",
    "ev_etc_user_value",
]

# P6 allows 50 WBS levels (P6 Professional help, Data Limits: 1-50); the margin is for other tools. A
# deeper tree costs the square of its depth, a level of each path at a time.
MAX_WBS_DEPTH = 500


@dataclass(frozen=True)
class _Tree:
    """PROJWBS by wbs_id, as plain lookups.

    The walk up the tree reads dicts: one .loc per node and level cost ~10-16 us each, 0.25 s on a
    WBS of 1 000 nodes. No wbs_id is repeated: require_unique refuses such a file, or a dict would
    keep the last row.
    """

    parent: dict
    is_project_node: dict
    short_name: dict
    name: dict
    sequence: pd.Series


def wbs_table(raw: RawXer, project_id: str, warnings: list[LoadWarning]) -> tuple[pd.DataFrame, str | None]:
    """Return PROJWBS of the project with ``wbs_code``, ``wbs_l1`` and ``wbs_sort``, and the project's name.

    The project's own node is left out of the paths; its name is the project name, None without one.
    """
    wbs = raw.table("PROJWBS")
    if wbs.empty:
        return pd.DataFrame(columns=WBS_COLUMNS_OF_A_FILE_WITHOUT_WBS), None
    wbs = _project_wbs(wbs, raw.source, project_id)
    project_node = wbs.loc[wbs["proj_node_flag"] == "Y"]
    project_name = project_node["wbs_name"].iloc[0] if not project_node.empty else None
    _add_paths(wbs, raw.source, warnings)
    return wbs, project_name


def _project_wbs(wbs: pd.DataFrame, source: str, project_id: str) -> pd.DataFrame:
    require_columns(wbs, source, "PROJWBS", ["proj_id", "wbs_id"])
    require_unique(wbs, source, "PROJWBS", "wbs_id")
    wbs = wbs[wbs["proj_id"] == project_id]
    return ensure_columns(
        wbs.copy(),
        [
            "parent_wbs_id",
            "proj_node_flag",
            "seq_num",
            "wbs_short_name",
            "wbs_name",
            "ev_compute_type",
            "ev_user_pct",
            "ev_etc_compute_type",
            "ev_etc_user_value",
        ],
    )


def _add_paths(wbs: pd.DataFrame, source: str, warnings: list[LoadWarning]) -> None:
    """Add ``wbs_code`` ("A.B"), ``wbs_l1`` ("A · name") and ``wbs_sort`` to ``wbs``, in place."""
    tree = _tree(wbs, source, warnings)
    in_loop: set[str] = set()  # P6 refuses a hierarchy loop (error PRM 009009044): a damaged file
    codes, top_levels, sort_keys = [], [], []
    for wbs_id in wbs["wbs_id"]:
        path, loop = _path_from_top(wbs_id, tree)
        if len(path) > MAX_WBS_DEPTH:
            raise XerError(f"{source}: PROJWBS: more than {MAX_WBS_DEPTH} levels; P6 allows 50")
        in_loop.update(loop)
        codes.append(".".join(tree.short_name[node] for node in path))
        # P6 orders WBS siblings by seq_num, not alphabetically. The key sorts as text, which holds
        # for 0-999999 (the reference exports: 0-26381); a negative or 7-digit seq_num would not.
        sort_keys.append(".".join(f"{tree.sequence[node]:06d}" for node in path))
        top = path[0] if path else None
        top_levels.append(f"{tree.short_name[top]} · {tree.name[top]}" if top else "")
    if in_loop:
        message = f"WBS loop through {sorted(in_loop)[:5]}: their paths and top levels are not reliable"
        warnings.append(LoadWarning(STRUCTURE, message, source))
    wbs["wbs_code"] = codes
    wbs["wbs_l1"] = top_levels
    wbs["wbs_sort"] = sort_keys


def _tree(wbs: pd.DataFrame, source: str, warnings: list[LoadWarning]) -> _Tree:
    by_id = wbs.set_index("wbs_id")
    return _Tree(
        parent=by_id["parent_wbs_id"].to_dict(),
        is_project_node=(by_id["proj_node_flag"] == "Y").to_dict(),
        short_name=by_id["wbs_short_name"].to_dict(),
        name=by_id["wbs_name"].to_dict(),
        sequence=validate.bounded_sequence(by_id["seq_num"], "PROJWBS", source, warnings),
    )


def _path_from_top(wbs_id: str, tree: _Tree) -> tuple[list[str], list[str]]:
    """Return the nodes from the top level down to ``wbs_id``, the project node left out.

    With them, when the way up comes back on a node already passed, the nodes of that loop.
    """
    path: list[str] = []
    passed: set[str] = set()
    while wbs_id in tree.parent and wbs_id not in passed and len(path) <= MAX_WBS_DEPTH:
        passed.add(wbs_id)
        if tree.is_project_node[wbs_id]:
            break
        path.append(wbs_id)
        wbs_id = tree.parent[wbs_id]
    came_back = wbs_id in passed and not tree.is_project_node[wbs_id]
    loop = path[path.index(wbs_id) :] if came_back else []
    return path[::-1], loop
