"""Star-schema export for Power BI (or any BI tool).

    dim_snapshot (snapshot_idx)  1─*  fact_activity     (snapshot_idx, task_code; activity_key)
                                 1─*  fact_relationship (snapshot_idx, pred_code, succ_code)
                                 1─*  fact_assignment   (snapshot_idx, taskrsrc_id; task_code, activity_key)

Relate on snapshot_idx. Join assignments to their activity on activity_key, one value per activity and update:
a join on task_code adds up every update. task_code follows one activity across weeks.
"""

from __future__ import annotations

import io
import os
import zipfile
from collections.abc import Callable
from itertools import dropwhile
from pathlib import Path
from typing import Literal

import pandas as pd

from .config import DATETIME_FMT
from .csv_safe import csv_safe
from .store import SnapshotStore

Fmt = Literal["parquet", "csv"]


def export_tables(store: SnapshotStore) -> dict[str, pd.DataFrame]:
    return {name: _with_activity_key(table) for name, table in _store_tables(store).items()}


def _with_activity_key(table: pd.DataFrame) -> pd.DataFrame:
    """Return the table of activities or assignments with ``activity_key``, "<snapshot_idx>|<task_code>", last:
    a Power BI relationship takes one column (Microsoft Learn, star schema). Another table as it is."""
    if "task_code" not in table.columns:
        return table
    keys = table["snapshot_idx"].astype(str) + "|" + table["task_code"].astype(str)
    return table.assign(activity_key=keys)


def _store_tables(store: SnapshotStore) -> dict[str, pd.DataFrame]:
    return {
        "dim_snapshot": store.summary,
        "fact_activity": store.history,
        "fact_relationship": store.relationship_history,
        "fact_assignment": store.assignment_history,
    }


CSV_FLOAT_FORMAT = "%.4f"  # hours to the minute (0.0167 h): no float noise (12345.999999, a gap of 1e-13)


def csv_bytes(frame: pd.DataFrame, *, index: bool = False) -> bytes:
    """The one CSV writer of xerscope (app downloads, plain or anonymised, alone or zipped; Power BI
    tables; CLI files): UTF-8 with BOM (Excel), floats to 4 decimals, dates as P6 writes them; csv_safe
    keeps a text cell of the file from running as a formula. Lines end with a line feed on every system:
    pandas takes the one of the machine otherwise, and the same export differs on Windows."""
    text = csv_safe(frame).to_csv(
        index=index, float_format=CSV_FLOAT_FORMAT, date_format=DATETIME_FMT, lineterminator="\n"
    )
    return text.encode("utf-8-sig")


def open_owner_only(path: str, flags: int) -> int:
    """The ``opener`` of a file written from a schedule: a new one is readable by its owner only, one already there
    keeps its mode (docs/engineering-standards.md, ADP-15)."""
    return os.open(path, flags, 0o600)


def make_owner_only_folder(folder: Path) -> None:
    """Make ``folder`` and each missing parent with access for the owner only; one already there is left as it is."""
    from_the_root = reversed((folder, *folder.parents))
    for level in dropwhile(Path.is_dir, from_the_root):  # mkdir(parents=True) gives the parents the default mode
        level.mkdir(mode=0o700, exist_ok=True)


def write_output(path: str | Path, data: bytes) -> None:
    """Write ``data``, taken from a schedule, to ``path`` (``open_owner_only``)."""
    with open(path, "wb", opener=open_owner_only) as output:
        output.write(data)


def _file_bytes(table: pd.DataFrame, fmt: Fmt) -> bytes:
    """Return the file that holds ``table``."""
    if fmt == "csv":
        return csv_bytes(table)
    file = io.BytesIO()
    table.to_parquet(file, index=False)
    return file.getvalue()


def write_tables(store: SnapshotStore, out_dir: str | Path, fmt: Fmt = "parquet") -> list[Path]:
    out = Path(out_dir)
    make_owner_only_folder(out)
    paths = []
    for name, table in export_tables(store).items():
        path = out / f"{name}.{fmt}"
        write_output(path, _file_bytes(table, fmt))
        paths.append(path)
    return paths


def zip_tables(
    store: SnapshotStore, fmt: Fmt = "parquet", transform: Callable[[pd.DataFrame], pd.DataFrame] | None = None
) -> bytes:
    """The export tables in one zip; ``transform`` (e.g. ``Anonymizer.frame``) is applied to each, before
    ``activity_key`` is made: it holds the Activity IDs as the table then writes them."""
    tables = _store_tables(store)
    return zip_frames(
        {name: _with_activity_key(transform(table) if transform else table) for name, table in tables.items()}, fmt
    )


def zip_frames(frames: dict[str, pd.DataFrame], fmt: Fmt = "csv") -> bytes:
    """One ``<name>.<fmt>`` file per frame, in one zip."""
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, frame in frames.items():
            archive.writestr(f"{name}.{fmt}", _file_bytes(frame, fmt))
    return file.getvalue()
