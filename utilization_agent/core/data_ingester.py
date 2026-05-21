"""
data_ingester.py — Reads RIS, timesheet, and utilization dump Excel files.
Source files are never written or modified.
"""
from __future__ import annotations
import logging
import os
from typing import Any, Dict, Tuple

import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


def ingest_all(
    config: Dict[str, Any],
    data_dir: str = None,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Read all three source Excel files. Strictly read-only.

    Returns:
        df_ris    — Employee org context
        df_ts     — Timesheet records (raw hours)
        df_utl    — Pre-computed utilization dump (benchmark only)
    """
    sources = config.get("data_sources", {})
    base_dir = data_dir or _find_data_dir()

    ris_path = os.path.join(base_dir, sources.get("ris", "RIS_Synthetic.xlsx"))
    ts_path = os.path.join(base_dir, sources.get("timesheet", "ts_master_Synthetic.xlsx"))
    utl_path = os.path.join(base_dir, sources.get("utilization_dump", "utl_Synthetic.xlsx"))

    df_ris = _read_ris(ris_path, config)
    df_ts = _read_timesheet(ts_path, config)
    df_utl = _read_utilization_dump(utl_path, config)

    logger.info(
        f"[Ingest] RIS: {len(df_ris)} rows | "
        f"Timesheet: {len(df_ts)} rows | "
        f"Util Dump: {len(df_utl)} rows"
    )
    return df_ris, df_ts, df_utl


def _read_ris(path: str, config: Dict) -> pd.DataFrame:
    """Read RIS_Synthetic.xlsx and normalise columns."""
    logger.info(f"[Ingest] Reading RIS: {path}")
    _assert_exists(path, "RIS")

    df = pd.read_excel(path, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]

    col_map = config.get("ris_columns", {})

    # RIS has no standalone numeric ID — build employee_id from Employee Name
    # and store a normalised lookup key for timesheet matching.
    name_col = col_map.get("employee_name", "Employee Name")
    if name_col in df.columns:
        df["employee_name_raw"] = df[name_col].str.strip()
        df["employee_id"] = df[name_col].str.strip().str.upper().str.replace(" ", "_")
        df["name_lookup"] = df[name_col].str.strip().str.lower()
    else:
        df["employee_id"] = [f"EMP_{i:05d}" for i in range(len(df))]
        df["name_lookup"] = df["employee_id"].str.lower()

    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].str.strip() if hasattr(df[col], "str") else df[col]

    rename = {v: k for k, v in col_map.items() if v in df.columns}
    df = df.rename(columns=rename)

    for c in ["location_category", "country", "city", "rm", "ssl", "sl", "grade"]:
        if c in df.columns:
            df[c] = df[c].str.strip() if hasattr(df[c], "str") else df[c]

    bench_col = "current_or_future_bench"
    bench_vals = [str(v).lower() for v in config.get("bench_values", ["yes", "y", "true"])]
    if bench_col in df.columns:
        df["bench_flag"] = df[bench_col].str.lower().isin(bench_vals)
    else:
        df["bench_flag"] = False

    logger.info(f"[Ingest] RIS loaded: {len(df)} rows, {len(df.columns)} columns")
    return df


def _read_timesheet(path: str, config: Dict) -> pd.DataFrame:
    """
    Read ts_master_Synthetic.xlsx and normalise columns.
    Derives period (YYYY-MM) from Date Reported.
    Classifies rows as billable / non_billable / leave via Billing Action.
    """
    logger.info(f"[Ingest] Reading Timesheet: {path}")
    _assert_exists(path, "Timesheet")

    df = pd.read_excel(path, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]

    col_map = config.get("ts_columns", {})
    rename = {v: k for k, v in col_map.items() if v in df.columns}
    df = df.rename(columns=rename)

    date_col = "date_reported"
    if date_col in df.columns:
        df[date_col] = pd.to_datetime(df[date_col], errors="coerce", dayfirst=False)
        df["period"] = df[date_col].dt.to_period("M").astype(str)
    else:
        logger.warning("[Ingest] 'date_reported' column not found — period will be null.")
        df["period"] = pd.NA

    if "time_quantity" in df.columns:
        df["time_quantity"] = pd.to_numeric(df["time_quantity"], errors="coerce").fillna(0.0)
    else:
        df["time_quantity"] = 0.0

    df["hour_type"] = df.apply(
        lambda row: _classify_hour_type(
            str(row.get("billing_action", "") or ""),
            str(row.get("activity_description", "") or ""),
            config,
            str(row.get("project_type", "") or ""),
        ),
        axis=1,
    )

    if "time_report_status" in df.columns:
        df["time_report_status"] = df["time_report_status"].str.strip()
    else:
        df["time_report_status"] = "Unknown"

    if "employee_id" in df.columns:
        df["employee_id"] = df["employee_id"].str.strip().str.upper()
    elif "Empl ID" in df.columns:
        df = df.rename(columns={"Empl ID": "employee_id"})
        df["employee_id"] = df["employee_id"].str.strip().str.upper()

    logger.info(f"[Ingest] Timesheet loaded: {len(df)} rows, {len(df.columns)} columns")
    logger.info(f"[Ingest] Approval status values: {df['time_report_status'].value_counts().to_dict()}")
    logger.info(f"[Ingest] Hour types: {df['hour_type'].value_counts().to_dict()}")
    return df


def _classify_hour_type(billing_action: str, activity_desc: str, config: Dict, project_type: str = "") -> str:
    """
    Classify a timesheet row as: billable / non_billable / leave / bench / unknown.

    Classification priority:
    1. Activity description keywords (leave detection)
    2. Explicit leave billing action values
    3. Project Type (most reliable: BENCH, DEPT, INV, BILL, etc.)
    4. Billing Action (T&M, FP = billable project types)
    5. Config-based fallback values
    """
    ba = billing_action.lower().strip()
    ad = activity_desc.lower().strip()
    pt = project_type.lower().strip()

    leave_keywords = [v.lower() for v in config.get("activity_leave_keywords", ["leave", "vacation", "pto"])]
    if any(kw in ad for kw in leave_keywords):
        return "leave"

    leave_vals = [v.lower() for v in config.get("billing_action_leave", ["leave"])]
    if any(ba == v for v in leave_vals):
        return "leave"

    if pt == "bench":
        return "bench"

    non_billable_project_types = {"dept", "inv", "acmgt", "rmpup", "od"}
    billable_project_types = {"bill", "bdmgt", "fi", "se", "de", "dlmgt"}

    if pt in non_billable_project_types:
        return "non_billable"
    if pt in billable_project_types:
        return "billable"

    if "t&m" in ba or "fp" in ba:
        return "billable"

    billable_vals = [v.lower() for v in config.get("billing_action_billable", ["billable"])]
    non_billable_vals = [v.lower() for v in config.get("billing_action_non_billable", ["non-billable"])]

    if any(ba == v for v in billable_vals) or "bill" in ba:
        return "billable"
    if any(ba == v for v in non_billable_vals) or "non" in ba or "internal" in ba:
        return "non_billable"

    return "non_billable"


MONTH_COLUMNS = [
    "April Utilization%", "May Utilization%", "June Utilization%",
    "July Utilization%", "August Utilization%", "September Utilization%",
    "October Utilization%", "November Utilization%", "December Utilization%",
    "January Utilization%", "February Utilization%", "March Utilization%",
]

MONTH_TO_NUM = {
    "April": "04", "May": "05", "June": "06", "July": "07",
    "August": "08", "September": "09", "October": "10", "November": "11",
    "December": "12", "January": "01", "February": "02", "March": "03",
}


def _read_utilization_dump(path: str, config: Dict) -> pd.DataFrame:
    """
    Read utl_Synthetic.xlsx (wide format with month columns).
    Melts to long format: one row per employee per month.
    Used for benchmark comparison only — not authoritative.
    """
    logger.info(f"[Ingest] Reading Utilization Dump: {path}")
    _assert_exists(path, "Utilization Dump")

    df = pd.read_excel(path, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]

    id_col = next((c for c in df.columns if "employee id" in c.lower()), None)
    if id_col:
        df["employee_id"] = df[id_col].str.strip().str.upper()
    else:
        name_col = next((c for c in df.columns if "name" in c.lower()), None)
        df["employee_id"] = df[name_col].str.strip().str.upper().str.replace(" ", "_") if name_col else "UNKNOWN"

    present_months = [m for m in MONTH_COLUMNS if m in df.columns]
    id_vars = ["employee_id"]
    if "Employee Name" in df.columns:
        id_vars.append("Employee Name")

    df_long = df[id_vars + present_months].melt(
        id_vars=id_vars, var_name="month_col", value_name="dump_utilization_pct"
    )

    df_long["month_name"] = df_long["month_col"].str.replace(" Utilization%", "").str.strip()
    df_long["month_num"] = df_long["month_name"].map(MONTH_TO_NUM)
    df_long["period_month"] = df_long["month_num"]

    df_long["dump_utilization_pct"] = pd.to_numeric(
        df_long["dump_utilization_pct"], errors="coerce"
    )

    df_long = df_long.dropna(subset=["dump_utilization_pct"])
    logger.info(f"[Ingest] Utilization Dump loaded (long): {len(df_long)} rows")
    return df_long


def _assert_exists(path: str, label: str) -> None:
    if not os.path.isfile(path):
        raise FileNotFoundError(
            f"[Ingest] {label} source file not found: {path}\n"
            "Source files must exist and are read-only."
        )


def _find_data_dir() -> str:
    """Search for Excel source files upward from CWD."""
    for candidate in [
        os.getcwd(),
        os.path.join(os.getcwd(), ".."),
        os.path.dirname(__file__),
        os.path.join(os.path.dirname(__file__), ".."),
        os.path.join(os.path.dirname(__file__), "..", ".."),
    ]:
        if not os.path.exists(candidate):
            continue
        candidate = os.path.normpath(candidate)
        files = os.listdir(candidate)
        if any("RIS_Synthetic" in f or "ts_master_Synthetic" in f for f in files):
            return candidate
    return os.getcwd()
