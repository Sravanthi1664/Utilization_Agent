"""
calculator.py — M1 (Historical Utilization) and M2 (Trend) computation engine.
"""
from __future__ import annotations
import calendar
import logging
from datetime import datetime, date
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from core.validator import validate_capacity, validate_delta

logger = logging.getLogger(__name__)

WEEKDAYS = {0, 1, 2, 3, 4}  # Monday=0 ... Friday=4


def compute_m1(
    df_ts: pd.DataFrame,
    df_ris: pd.DataFrame,
    df_utl: pd.DataFrame,
    config: Dict[str, Any],
    run_id: str,
    audit_events: List[Dict],
) -> List[Dict]:
    """
    Compute utilization % per employee per month.

    Formula:
        Utilization % = ((Approved Billable Hours + Approved Non-Billable Hours)
                         / Available Capacity Hours) × 100

    Available Capacity Hours = (Working Days in Month × 8) - Approved Leave Hours

    Rules:
    - Only rows with Approval Status == 'Approved' count
    - Multi-assignment employees: aggregate all projects before formula
    - Bench employees: numerator = 0, capacity computed normally
    - If capacity <= 0: utilization = null (flagged)
    - Dedup key: employee_id + period
    """
    approved_status = config.get("approved_status_value", "Approved")
    under_thresh = config.get("underutilization_pct", 75)
    over_thresh = config.get("over_utilization_pct", 110)
    hours_per_day = config.get("working_hours_per_day", 8)
    delta_thresh = config.get("delta_alert_threshold_pct", 5.0)
    include_overtime = config.get("include_overtime", False)
    formula_version = config.get("formula_version", "1.0")
    run_date = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    df_approved = df_ts[df_ts["time_report_status"] == approved_status].copy()

    logger.info(
        f"[Calc M1] Total timesheet rows: {len(df_ts)} | "
        f"Approved: {len(df_approved)} | "
        f"Periods: {df_approved['period'].nunique()}"
    )

    results = []
    grouped = df_approved.groupby(["employee_id", "period"])

    for (emp_id, period), grp in grouped:
        emp_id = str(emp_id)
        period_str = str(period)

        billable_hours = grp.loc[grp["hour_type"] == "billable", "time_quantity"].sum()
        non_billable_hours = grp.loc[grp["hour_type"] == "non_billable", "time_quantity"].sum()
        leave_hours_approved = grp.loc[grp["hour_type"] == "leave", "time_quantity"].sum()

        if include_overtime:
            overtime_hours = grp.loc[grp["hour_type"] == "overtime", "time_quantity"].sum()
            billable_hours += overtime_hours

        numerator = billable_hours + non_billable_hours

        working_days = _working_days_in_period(period_str)
        capacity_hours = (working_days * hours_per_day) - leave_hours_approved
        capacity_hours = max(capacity_hours, 0)

        emp_name = grp["employee_name"].iloc[0] if "employee_name" in grp.columns else None
        ris_row = _get_ris_row(df_ris, emp_id, emp_name)
        bench_flag = bool(ris_row.get("bench_flag", False))

        bench_hours = grp.loc[grp["hour_type"] == "bench", "time_quantity"].sum()
        if bench_hours > 0:
            bench_flag = True

        capacity_valid = validate_capacity(emp_id, period_str, capacity_hours, run_id, audit_events)

        if not capacity_valid or capacity_hours <= 0:
            util_pct = None
            billable_util_pct = None
            billable_split_pct = None
        else:
            util_pct = round((numerator / capacity_hours) * 100, 2)
            billable_util_pct = round((billable_hours / capacity_hours) * 100, 2)
            total_approved = billable_hours + non_billable_hours
            billable_split_pct = round((billable_hours / total_approved * 100), 2) if total_approved > 0 else 0.0

        low_flag = (util_pct is not None) and (util_pct < under_thresh)
        over_flag = (util_pct is not None) and (util_pct > over_thresh)
        util_gap = round(max(under_thresh - (util_pct or 0), 0), 2)

        dump_pct = _get_dump_pct(df_utl, emp_id, period_str)
        if dump_pct is not None and util_pct is not None:
            validate_delta(emp_id, period_str, util_pct, dump_pct, delta_thresh, run_id, audit_events)

        period_label = _period_to_label(period_str)

        results.append({
            "employee_id": emp_id,
            "employee_name": ris_row.get("employee_name", emp_id),
            "period": period_str,
            "period_label": period_label,
            "utilization_pct": util_pct,
            "billable_utilization_pct": billable_util_pct,
            "billable_split_pct": billable_split_pct,
            "billable_hours_approved": round(billable_hours, 2),
            "non_billable_hours_approved": round(non_billable_hours, 2),
            "available_capacity_hours": round(capacity_hours, 2),
            "low_utilization_flag": low_flag,
            "over_utilization_flag": over_flag,
            "utilization_gap": util_gap,
            "trend_direction": None,
            "trend_basis_periods": 0,
            "sl": ris_row.get("resource_based_sl") or ris_row.get("sl"),
            "ssl": ris_row.get("resource_based_ssl") or ris_row.get("ssl"),
            "rm": ris_row.get("rm"),
            "location_category": ris_row.get("location_category"),
            "country": ris_row.get("country"),
            "city": ris_row.get("city"),
            "grade": ris_row.get("grade"),
            "project_id": ris_row.get("project_id"),
            "project_name": ris_row.get("project_name"),
            "project_role": ris_row.get("project_role"),
            "project_status": ris_row.get("project_status"),
            "billing_type": ris_row.get("billing_type"),
            "allocation_pct": _to_float(ris_row.get("allocation_pct")),
            "bench_flag": bench_flag,
            "bench_aging": ris_row.get("bench_aging"),
            "improvement_opportunity_category": "N/A",
            "run_date": run_date,
            "formula_version": formula_version,
            "data_source": "Based on submitted timesheet data — not verified actuals",
        })

    logger.info(f"[Calc M1] Computed {len(results)} employee-period records.")
    return results


def compute_m2(
    utilization_records: List[Dict],
    config: Dict[str, Any],
) -> Tuple[List[Dict], List[Dict]]:
    """
    Compute trend direction per org slice (RM, SSL, Location, Grade).

    Trend:
      Improving  → latest period avg > prior periods avg
      Declining  → latest period avg < prior periods avg
      Stable     → within ±2% of prior average
    Minimum 2 months of data required.

    Returns:
        (updated_utilization_records, trend_records)
    """
    stable_band = config.get("trend_stable_band_pct", 2.0)
    run_date = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    df = pd.DataFrame(utilization_records)
    if df.empty or "period" not in df.columns:
        return utilization_records, []

    periods_sorted = sorted(df["period"].dropna().unique())
    if len(periods_sorted) < 2:
        logger.info("[Calc M2] Less than 2 periods — trend cannot be computed.")
        return utilization_records, []

    latest_period = periods_sorted[-1]
    trend_records = []

    dimensions = {
        "rm": "rm",
        "ssl": "ssl",
        "location": "location_category",
        "grade": "grade",
    }

    for dim_key, dim_col in dimensions.items():
        if dim_col not in df.columns:
            continue

        for dim_value in df[dim_col].dropna().unique():
            subset = df[df[dim_col] == dim_value].copy()
            subset_periods = sorted(subset["period"].dropna().unique())

            if len(subset_periods) < 2:
                continue

            latest_avg = subset[subset["period"] == subset_periods[-1]]["utilization_pct"].dropna().mean()
            prior_avg = subset[subset["period"].isin(subset_periods[:-1])]["utilization_pct"].dropna().mean()

            if pd.isna(latest_avg) or pd.isna(prior_avg):
                continue

            diff = latest_avg - prior_avg
            if diff > stable_band:
                direction = "Improving"
            elif diff < -stable_band:
                direction = "Declining"
            else:
                direction = "Stable"

            trend_records.append({
                "period": latest_period,
                "dimension": dim_key,
                "dimension_value": str(dim_value),
                "trend_direction": direction,
                "latest_avg_utilization": round(latest_avg, 2),
                "prior_avg_utilization": round(prior_avg, 2),
                "basis_periods": len(subset_periods),
                "run_date": run_date,
            })

    # Attach employee-level trend to each employee's latest record
    emp_trends = {}
    for emp_id in df["employee_id"].unique():
        emp_df = df[df["employee_id"] == emp_id].sort_values("period")
        emp_periods = emp_df["period"].dropna().unique()
        if len(emp_periods) >= 2:
            lat = emp_df[emp_df["period"] == emp_periods[-1]]["utilization_pct"].mean()
            pri = emp_df[emp_df["period"].isin(emp_periods[:-1])]["utilization_pct"].mean()
            if not (pd.isna(lat) or pd.isna(pri)):
                diff = lat - pri
                emp_trends[emp_id] = ("Improving" if diff > stable_band
                                      else "Declining" if diff < -stable_band
                                      else "Stable", len(emp_periods))

    for rec in utilization_records:
        emp_id = rec.get("employee_id")
        if emp_id in emp_trends:
            rec["trend_direction"], rec["trend_basis_periods"] = emp_trends[emp_id]

    logger.info(f"[Calc M2] Computed {len(trend_records)} trend records across {len(dimensions)} dimensions.")
    return utilization_records, trend_records


def _working_days_in_period(period: str) -> int:
    """
    Count working days (Mon-Fri) in a given YYYY-MM period.
    Holidays are excluded via approved leave in the numerator.
    """
    try:
        year, month = map(int, period.split("-"))
        _, days_in_month = calendar.monthrange(year, month)
        return sum(
            1 for d in range(1, days_in_month + 1)
            if date(year, month, d).weekday() in WEEKDAYS
        )
    except Exception:
        logger.warning(f"[Calc] Could not parse period '{period}' — defaulting to 22 working days.")
        return 22


def _get_ris_row(df_ris: pd.DataFrame, emp_id: str, emp_name: str = None) -> Dict:
    """Return first RIS row for employee as dict. Empty dict if not found.
    Tries: 1) exact employee_id match, 2) name_lookup match."""
    if df_ris.empty:
        return {}
    match = df_ris[df_ris["employee_id"] == emp_id]
    if not match.empty:
        return match.iloc[0].to_dict()
    if emp_name and "name_lookup" in df_ris.columns:
        name_key = str(emp_name).strip().lower()
        match = df_ris[df_ris["name_lookup"] == name_key]
        if not match.empty:
            return match.iloc[0].to_dict()
    return {}


def _get_dump_pct(df_utl: pd.DataFrame, emp_id: str, period: str) -> Optional[float]:
    """Get pre-computed utilization % from the dump for delta check."""
    if df_utl.empty or "period_month" not in df_utl.columns:
        return None
    month = period.split("-")[1] if "-" in period else None
    if not month:
        return None
    match = df_utl[
        (df_utl["employee_id"] == emp_id) &
        (df_utl["period_month"] == month)
    ]
    if match.empty:
        return None
    return match["dump_utilization_pct"].iloc[0]


def _period_to_label(period: str) -> str:
    """Convert YYYY-MM to 'Jan 2025' label."""
    try:
        return datetime.strptime(period, "%Y-%m").strftime("%b %Y")
    except Exception:
        return period


def _to_float(val) -> Optional[float]:
    try:
        return float(val)
    except (TypeError, ValueError):
        return None
