import pandas as pd
import streamlit as st

from xerscope.app.base import ui
from xerscope.app.base.session import counted
from xerscope.app.baseline.baseline_file import (
    baseline_files_tag,
    baseline_items_read,
)
from xerscope.app.page.cache import (
    memo,
)
from xerscope.app.page.downloads import (
    anonymizer,
    built_download,
    download,
    source_raws,
)
from xerscope.app.page.state import (
    page_header,
    require_store,
)
from xerscope.export import Fmt, export_tables, zip_tables
from xerscope.xer.model import XerError, read_header
from xerscope.xer.parser import RawXer, parse_bytes

store = require_store()
page_header(
    "Export for Power BI",
    store,
    store.latest,
    lead="Star schema: relate dim_snapshot to every fact table on snapshot_idx, and fact_activity to "
    "fact_assignment on activity_key; task_code follows a task across weeks. Parquet keeps column types; "
    "CSV opens anywhere.",
)

tables = memo(("export",), export_tables, store, baseline=False)
ui.table(
    pd.DataFrame(
        [{"table": name, "rows": len(frame), "columns": len(frame.columns)} for name, frame in tables.items()]
    ),
    # the Debug costs table writes its rows column as text, so COLUMNS holds no rows: its label and format stay here
    overrides=ui.number_columns("thousands", rows="Rows"),
    key="export_tables",
    reading="export_tables",
)

table_formats: list[Fmt] = ["parquet", "csv"]
table_format = st.radio(
    "Format",
    table_formats,
    horizontal=True,
    **ui.kept("export_format"),
    help="Parquet keeps the column types (dates, numbers) for Power BI; CSV opens anywhere. "
    "Pick Parquet for Power BI, CSV for a spreadsheet.",
)
download(
    f"Download {table_format.upper()} tables (.zip)",
    f"{store.latest.project_code}_xerscope_{table_format}.zip",
    "application/zip",
    lambda: zip_tables(store, table_format),
    lambda anonymous: memo(
        ("export_anonymised", table_format), zip_tables, store, table_format, anonymous.frame, baseline=False
    ),
    prepare_key="powerbi",
    anonymous_file_name=f"xerscope_{table_format}.zip",  # the project code would name the project
    type="primary",
)

with st.expander("Preview fact_activity"):
    ui.table(
        tables["fact_activity"].head(200),
        max_height=ui.TABLE_LONG,
        key="export_fact_activity",
        reading="export_fact_activity",
    )


def _named_baseline(raw: RawXer, project_id: str | None) -> tuple[RawXer, pd.Timestamp | None, str | None]:
    """Return a baseline's tables with the status date and project code it is named by in the zip.

    Those of the project read, as the model reads them from PROJECT and TASK: the series does not hold them.
    A baseline with no header to read (no activity, in a P6 XML export) is named without a date.
    """
    try:
        header = read_header(raw, project_id)
    except XerError:
        return raw, None, None
    return raw, header.data_date, header.project_code


ui.section("Anonymized XER extract")
data_dates = {snapshot.source: snapshot.data_date for snapshot in store}
items = st.session_state.get("items") or []
baselines = baseline_items_read(st.session_state)  # the separate baseline file, each baseline of an XML
# built for the loaded files and the baseline file of that time: another baseline file asks for a new one
extract = built_download(
    "anon_extract",
    baseline_files_tag(st.session_state),
    "Build anonymized extract",
    "Download anonymized XER (.zip)",
    "xerscope_anonymised_xer.zip",
    "application/zip",
    None,
    lambda anonymous: anonymous.zip_xers(
        [
            *((parse_bytes(data, source=name), data_dates.get(name)) for name, data in items),
            *(
                _named_baseline(raw, project_id)
                for name, data, project_id in baselines
                for raw in source_raws(name, data)
            ),
        ]
    ),
    None,
    key="anon_download",
    build_key="anon_build",
    icon=":material/visibility_off:",
    help_text="Rebuilds every loaded file and the separate baseline file with new Task IDs, WBS, project, "
    "resource, calendar and unit of measure names; dates, durations, units and logic unchanged, costs 0. Use it "
    "to share a schedule P6 and xerscope compute the same dates, floats and checks on, save DCMA-10 on a task "
    "loaded by cost alone.",
    spinner=f"Anonymizing {counted(len(items) + len(baselines), 'file')}…",
    anonymous=True,
    suffix=False,
)
if extract is not None and not extract.refused:
    built = anonymizer()
    report = built.report if built is not None else None
    if report is not None and (report.dropped_tables or report.emptied_columns):
        st.caption(
            "Left out: tables "
            + (", ".join(map(ui.md_text, sorted(report.dropped_tables))) or "none")
            + "; columns emptied "
            + (", ".join(map(ui.md_text, sorted(report.emptied_columns))) or "none")
            + "."
        )
