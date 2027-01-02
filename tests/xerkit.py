"""Build tiny XER files in tests, so every expected number can be checked by hand."""

from __future__ import annotations

from xerscope.xer import Snapshot, build_snapshot, parse_text

DD = "2026-03-02 08:00"  # Monday


def clndr_data(days: range, periods: list[tuple[str, str]], holidays: tuple[int, ...] = ()) -> str:
    """A P6 CALENDAR.clndr_data blob: working ``periods`` on ``days`` (1 = Sunday .. 7 = Saturday)."""
    work = "".join(f"(0||{i}(s|{a}|f|{b})())" for i, (a, b) in enumerate(periods))
    week = "".join(f"(0||{d}()({work if d in days else ''}))" for d in range(1, 8))
    exc = "".join(f"(0||{i}(d|{h})())" for i, h in enumerate(holidays))
    return f"(0||CalendarData()((0||DaysOfWeek()({week}))(0||Exceptions()({exc}))))"


# Written out in full, so any reader (xerscope, MPXJ, P6) sees the same working time.
MON_FRI_8H = clndr_data(range(2, 7), [("08:00", "12:00"), ("13:00", "17:00")], (46115,))  # 46115 = Fri 2026-04-03
MON_FRI_10H = clndr_data(range(2, 7), [("08:00", "18:00")])
SEVEN_DAYS_8H = clndr_data(range(1, 8), [("08:00", "16:00")])

# the project node P6 writes in every export's PROJWBS; `lexicon build` refuses a file without PROJWBS
ROOT_WBS = ({"wbs_id": "10", "proj_id": "1", "wbs_short_name": "T", "wbs_name": "T", "proj_node_flag": "Y"},)
TASK_DEFAULTS = {
    "proj_id": "1",
    "task_type": "TT_Task",
    "status_code": "TK_NotStart",
    "clndr_id": "C8",
    "target_drtn_hr_cnt": "80",
    "remain_drtn_hr_cnt": "80",
    "total_float_hr_cnt": "0",
    "early_start_date": "2026-03-02 08:00",
    "early_end_date": "2026-03-13 17:00",
    "target_start_date": "",
    "target_end_date": "",
    "act_start_date": "",
    "act_end_date": "",
    "cstr_type": "",
    "cstr_date": "",
    "cstr_type2": "",
    "driving_path_flag": "N",
    "complete_pct_type": "CP_Drtn",
    "phys_complete_pct": "0",
    "wbs_id": "",
    "target_work_qty": "",
    "act_work_qty": "",
    "remain_work_qty": "",
}


# Tests name calendars and resources (C8, C7D, R1...); the file carries numeric ids, as P6
# writes them (MPXJ, like P6's own import, reads these keys as integers).
CALENDAR_IDS = {"C8": "8", "C10": "10", "C7D": "7"}


def _key(col: str, v: object) -> object:
    if col == "clndr_id" and v in CALENDAR_IDS:
        return CALENDAR_IDS[v]
    if col == "rsrc_id" and isinstance(v, str) and v[:1] == "R" and v[1:].isdigit():
        return str(900 + int(v[1:]))
    return v


def _table(name: str, rows: list[dict]) -> list[str]:
    cols = list(dict.fromkeys(k for r in rows for k in r))
    return [f"%T\t{name}", "%F\t" + "\t".join(cols)] + [
        "%R\t" + "\t".join(str(_key(c, r.get(c, ""))) for c in cols) for r in rows
    ]


def xer_text(
    tasks: list[dict],
    preds=(),
    *,
    data_date: str = DD,
    rsrc=(),
    costs=(),
    project: dict | None = None,
    wbs=(),
    sched: dict | None = None,
    assign=(),
    resources=(),
    codes=(),
    user_fields=(),
    calendars=(),
    header: str = "23.12\t2026-03-02",
) -> str:
    """tasks: dicts with at least task_code; preds: (pred, succ, type, lag_hours[, pred_proj]).

    ``rsrc``: activity codes given one plain labour assignment each. ``assign``: full
    TASKRSRC rows (``task_code`` instead of task_id); ``resources``: RSRC rows. ``costs``: an
    activity code per PROJCOST row, or a dict (``task_code`` plus the row's columns). ``codes``:
    P6 activity code assignments ``(task_code, code type, "B1/L2")``, a path of values, each
    value the child of the one before it (ACTVTYPE, ACTVCODE, TASKACTV). ``user_fields``:
    text user defined fields of the tasks, ``(task_code, title, text)`` (UDFTYPE, UDFVALUE);
    ``with_user_fields`` writes the other shapes. ``calendars``: more CALENDAR rows, after C8, C10 and C7D.
    """
    ids = {}
    task_rows = []
    for i, t in enumerate(tasks, start=1):
        row = {"task_id": str(i), **TASK_DEFAULTS, "task_name": t["task_code"], **t}
        ids[row["task_code"]] = row["task_id"]
        task_rows.append(row)
    proj = {
        "proj_id": "1",
        "proj_short_name": "T",
        "last_recalc_date": data_date,
        "plan_start_date": data_date,
        "clndr_id": "C8",
        **(project or {}),
    }
    lines = [f"ERMHDR\t{header}"]
    lines += _table(
        "CALENDAR",
        [
            {
                "clndr_id": "C8",
                "clndr_name": "Mon-Fri 8h",
                "day_hr_cnt": "8",
                "week_hr_cnt": "40",
                "clndr_data": MON_FRI_8H,
            },
            {
                "clndr_id": "C10",
                "clndr_name": "Mon-Fri 10h",
                "day_hr_cnt": "10",
                "week_hr_cnt": "50",
                "clndr_data": MON_FRI_10H,
            },
            {
                "clndr_id": "C7D",
                "clndr_name": "7 days 8h",
                "day_hr_cnt": "8",
                "week_hr_cnt": "56",
                "clndr_data": SEVEN_DAYS_8H,
            },
            *calendars,
        ],
    )
    lines += _table("PROJECT", [proj])
    if sched:
        lines += _table("SCHEDOPTIONS", [{"schedoptions_id": "1", "proj_id": "1", **sched}])
    if wbs:
        lines += _table("PROJWBS", list(wbs))
    lines += _table("TASK", task_rows)
    if preds:
        rows = []
        for k, p in enumerate(preds, start=1):
            pred, succ, typ, lag = p[:4]
            pred_proj = p[4] if len(p) > 4 else "1"
            rows.append(
                {
                    "task_pred_id": str(k),
                    "task_id": ids[succ],
                    "pred_task_id": ids.get(pred, pred),
                    "proj_id": "1",
                    "pred_proj_id": pred_proj,
                    "pred_type": f"PR_{typ}",
                    "lag_hr_cnt": str(lag),
                }
            )
        lines += _table("TASKPRED", rows)
    if resources:
        lines += _table("RSRC", list(resources))
    if rsrc or assign:
        rows = [
            {"taskrsrc_id": str(k), "task_id": ids[c], "proj_id": "1", "rsrc_id": "R1", "target_qty": "80"}
            for k, c in enumerate(rsrc, start=1)
        ]
        rows += [
            {
                "taskrsrc_id": str(100 + k),
                "proj_id": "1",
                "task_id": ids[a["task_code"]],
                **{key: v for key, v in a.items() if key != "task_code"},
            }
            for k, a in enumerate(assign, start=1)
        ]
        lines += _table("TASKRSRC", rows)
    if codes:
        lines += _code_tables(codes, ids)
    if user_fields:
        type_ids = {title: str(70 + i) for i, title in enumerate(dict.fromkeys(title for _, title, _ in user_fields))}
        lines += _user_field_tables(
            [(type_id, title, "TASK", "FT_TEXT") for title, type_id in type_ids.items()],
            [(type_ids[title], ids[task_code], "1", {"udf_text": text}) for task_code, title, text in user_fields],
        )
    if costs:
        lines += _table(
            "PROJCOST",
            [
                {"cost_item_id": str(k), "task_id": ids[c["task_code"] if isinstance(c, dict) else c], "proj_id": "1"}
                | ({key: v for key, v in c.items() if key != "task_code"} if isinstance(c, dict) else {})
                for k, c in enumerate(costs, start=1)
            ],
        )
    lines.append("%E")  # P6 ends every export with it; build_snapshot refuses a file without it
    return "\n".join(lines) + "\n"


def _code_tables(codes, ids: dict[str, str]) -> list[str]:
    """ACTVTYPE, ACTVCODE and TASKACTV for ``(task_code, code type, "parent/child")`` triples."""
    types: dict[str, str] = {}
    values: dict[tuple[str, str], dict] = {}  # (type, path) -> ACTVCODE row
    links = []
    for task_code, code_type, path in codes:
        type_id = types.setdefault(code_type, str(700 + len(types)))
        parent = ""
        parts = path.split("/")
        for depth in range(len(parts)):
            key = (code_type, "/".join(parts[: depth + 1]))
            if key not in values:
                values[key] = {
                    "actv_code_id": str(7000 + len(values)),
                    "parent_actv_code_id": parent,
                    "actv_code_type_id": type_id,
                    "actv_code_name": f"{code_type} {key[1]}",
                    "short_name": parts[depth],
                    "seq_num": str(len(values)),
                }
            parent = values[key]["actv_code_id"]
        links.append({"task_id": ids[task_code], "actv_code_type_id": type_id, "actv_code_id": parent, "proj_id": "1"})
    type_rows = [
        {
            "actv_code_type_id": i,
            "seq_num": str(n),
            "actv_code_type": name,
            "proj_id": "1",
            "actv_code_type_scope": "AS_Project",
        }
        for n, (name, i) in enumerate(types.items())
    ]
    return _table("ACTVTYPE", type_rows) + _table("ACTVCODE", list(values.values())) + _table("TASKACTV", links)


def _user_field_tables(fields, values) -> list[str]:
    """UDFTYPE and UDFVALUE, with the columns of the Oracle data map that ``model._udf_fields`` cites."""
    type_rows = [
        {"udf_type_id": type_id, "table_name": table, "udf_type_label": title, "logical_data_type": data_type}
        for type_id, title, table, data_type in fields
    ]
    no_value = {"udf_date": "", "udf_number": "", "udf_text": "", "udf_code_id": ""}
    value_rows = [
        {"udf_type_id": type_id, "fk_id": object_id, "proj_id": project_id, **no_value, **value}
        for type_id, object_id, project_id, value in values
    ]
    return (_table("UDFTYPE", type_rows) if type_rows else []) + (_table("UDFVALUE", value_rows) if value_rows else [])


def with_user_fields(text: str, fields, values) -> str:
    """``text`` plus user defined fields ``(udf_type_id, title, table_name, logical_data_type)`` and their
    values ``(udf_type_id, fk_id, proj_id, {"udf_text": ...})``, before the end line."""
    tables = "\n".join(_user_field_tables(fields, values))
    return text.removesuffix("%E\n") + tables + "\n%E\n"


def snap(tasks, preds=(), **kw) -> Snapshot:
    return build_snapshot(parse_text(xer_text(tasks, preds, **kw), source="test.xer"))


def with_second_project(main: str, code: str, task_codes: list[str], data_date: str) -> str:
    """``main`` plus a second PROJECT (proj_id 2) owning ``task_codes``, as P6 writes a file
    exported with a baseline copy or a second project."""
    extra = xer_text(
        [{"task_code": c, "task_id": str(100 + i), "proj_id": "2"} for i, c in enumerate(task_codes)],
        data_date=data_date,
        project={"proj_id": "2", "proj_short_name": code},
    ).splitlines()
    project_row = extra[extra.index("%T\tPROJECT") + 2]
    task_rows = [line for line in extra[extra.index("%T\tTASK") + 2 :] if line.startswith("%R")]
    lines = main.splitlines()
    lines.insert(lines.index("%T\tPROJECT") + 3, project_row)
    end = lines.index("%T\tTASK") + 2
    while end < len(lines) and lines[end].startswith("%R"):
        end += 1
    lines[end:end] = task_rows
    return "\n".join(lines) + "\n"


def done(code: str, **kw) -> dict:
    return {
        "task_code": code,
        "status_code": "TK_Complete",
        "remain_drtn_hr_cnt": "0",
        "total_float_hr_cnt": "",
        "act_start_date": "2026-02-02 08:00",
        "act_end_date": "2026-02-13 17:00",
        **kw,
    }


def active(code: str, **kw) -> dict:
    return {
        "task_code": code,
        "status_code": "TK_Active",
        "remain_drtn_hr_cnt": "40",
        "act_start_date": "2026-02-23 08:00",
        **kw,
    }


def todo(code: str, **kw) -> dict:
    return {"task_code": code, **kw}


def labour_assignment(task_code: str, rsrc_id: str, units: float, units_per_hour: float = 1) -> dict:
    """A driving TASKRSRC row for ``snap(..., assign=[...])``: ``units`` planned and remaining at
    ``units_per_hour``, no actual units, no lag."""
    return {
        "task_code": task_code, "rsrc_id": rsrc_id, "target_qty": f"{units:g}", "remain_qty": f"{units:g}",
        "act_reg_qty": "0", "act_ot_qty": "0", "target_qty_per_hr": f"{units_per_hour:g}",
        "remain_qty_per_hr": f"{units_per_hour:g}", "target_lag_drtn_hr_cnt": "0", "relag_drtn_hr_cnt": "0",
        "rollup_dates_flag": "Y",
    }  # fmt: skip


def hours(duration: int) -> dict:
    """Original and remaining duration in hours, for ``todo(..., **hours(8))``."""
    return dict(target_drtn_hr_cnt=str(duration), remain_drtn_hr_cnt=str(duration))


FM = dict(task_type="TT_FinMile", target_drtn_hr_cnt="0", remain_drtn_hr_cnt="0")
SM = dict(task_type="TT_Mile", target_drtn_hr_cnt="0", remain_drtn_hr_cnt="0")
CONSTRAINT_TYPES = [
    "CS_MSOA",
    "CS_MEOB",
    "CS_MSO",
    "CS_MEO",
    "CS_MSOB",
    "CS_MEOA",
    "CS_ALAP",
    "CS_MANDSTART",
    "CS_MANDFIN",
]
# Start no earlier than Tue 08:00 and finish no later than Tue 12:00, on an 8 h activity.
SECONDARY_CONSTRAINTS = dict(
    cstr_type="CS_MSOA",
    cstr_date="2026-03-03 08:00",
    cstr_type2="CS_MEOB",
    cstr_date2="2026-03-03 12:00",
    **hours(8),
)
