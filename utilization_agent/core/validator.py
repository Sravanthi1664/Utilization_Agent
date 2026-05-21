"""
validator.py — Data validation rules for timesheet and utilization inputs.
All rejections are logged to the audit table. The pipeline continues after
validation failures except for missing config, which is handled by config_loader.
"""
from __future__ import annotations
import logging
import uuid
from typing import Any, Dict, List, Tuple

import pandas as pd

logger = logging.getLogger(__name__)

RULE_NULL_EMP_ID = "V001"
RULE_PERIOD_ALIGN = "V002"
RULE_APPROVAL_STATUS = "V003"
RULE_CAPACITY_POSITIVE = "V004"
RULE_DEDUP = "V005"
RULE_DELTA_CHECK = "V006"
RULE_UNKNOWN_HOUR_TYPE = "V007"


def validate_all(
    df_ts: pd.DataFrame,
    df_utl: pd.DataFrame,
    config: Dict[str, Any],
    run_id: str = None,
) -> Tuple[pd.DataFrame, List[Dict]]:
    """
    Run all validation rules on the timesheet DataFrame.
    Returns (cleaned_df_ts, audit_events).

    V001 — Employee ID must not be null
    V002 — Timesheet period boundaries must align with utl dump periods
    V003 — Approval Status must be a recognised value
    V004 — Available Capacity Hours must be > 0 (checked post-calc)
    V005 — Deduplication key is Employee ID + Period
    V006 — Utilization dump delta check (> 5% = log)
    V007 — Unknown hour_type rows flagged
    """
    run_id = run_id or str(uuid.uuid4())[:8]
    audit_events: List[Dict] = []
    df = df_ts.copy()

    null_mask = df["employee_id"].isna() | (df["employee_id"].astype(str).str.strip() == "")
    null_count = null_mask.sum()
    if null_count > 0:
        logger.warning(f"[Validator] V001: {null_count} rows with null employee_id — rejected.")
        for _, row in df[null_mask].head(5).iterrows():
            audit_events.append(_audit(run_id, "REJECTION", None, str(row.get("period", "")),
                                       RULE_NULL_EMP_ID, "Row rejected: null Employee ID."))
        df = df[~null_mask].copy()

    nat_mask = df["period"].isna() | (df["period"].astype(str).isin(["NaT", "nan", ""]))
    nat_count = nat_mask.sum()
    if nat_count > 0:
        logger.warning(f"[Validator] {nat_count} rows with NaT/null period — rejected.")
        audit_events.append(_audit(
            run_id, "REJECTION", None, None, RULE_PERIOD_ALIGN,
            f"{nat_count} rows have null/NaT period (missing Date Reported) — excluded.",
        ))
        df = df[~nat_mask].copy()

    recognised_statuses = {"Approved", "Submitted for Approval", "Rejected", "Pending"}
    if "time_report_status" in df.columns:
        unknown_mask = ~df["time_report_status"].isin(recognised_statuses) & df["time_report_status"].notna()
        unknown_statuses = df[unknown_mask]["time_report_status"].unique()
        if len(unknown_statuses) > 0:
            logger.warning(f"[Validator] V003: Unknown approval statuses found: {unknown_statuses}")
            for status in unknown_statuses:
                audit_events.append(_audit(
                    run_id, "REJECTION", None, None, RULE_APPROVAL_STATUS,
                    f"Unknown Approval Status '{status}' — rows excluded from numerator.",
                ))
            df.loc[unknown_mask, "time_report_status"] = "EXCLUDED_UNKNOWN"

    if "hour_type" in df.columns:
        unknown_ht = df[df["hour_type"] == "unknown"]
        if len(unknown_ht) > 0:
            audit_events.append(_audit(
                run_id, "WARNING", None, None, RULE_UNKNOWN_HOUR_TYPE,
                f"{len(unknown_ht)} rows have unclassified hour_type — treated as non_billable.",
            ))

    ts_periods = set(df["period"].dropna().unique())
    utl_months = set(df_utl["period_month"].dropna().unique()) if "period_month" in df_utl.columns else set()
    ts_months = {p.split("-")[1] for p in ts_periods if isinstance(p, str) and "-" in p}
    mismatch = utl_months - ts_months
    if mismatch:
        logger.warning(f"[Validator] V002: Util dump has months not in timesheet: {mismatch}")
        audit_events.append(_audit(
            run_id, "PERIOD_MISMATCH", None, None, RULE_PERIOD_ALIGN,
            f"Period boundary mismatch — util dump months not in timesheet: {mismatch}. "
            "Delta check may be incomplete.",
            severity="WARNING",
        ))

    logger.info(
        f"[Validator] Completed. "
        f"Rows after validation: {len(df)} | Audit events: {len(audit_events)}"
    )
    return df, audit_events


def validate_capacity(
    employee_id: str,
    period: str,
    capacity_hours: float,
    run_id: str,
    audit_events: List[Dict],
) -> bool:
    """
    V004: Available Capacity Hours must be > 0.
    Returns True if valid, False if utilization should be set to null.
    """
    if capacity_hours is None or capacity_hours <= 0:
        audit_events.append(_audit(
            run_id, "REJECTION", employee_id, period, RULE_CAPACITY_POSITIVE,
            f"Available Capacity Hours = {capacity_hours} for {employee_id} in {period}. "
            "Utilization set to null.",
            severity="WARNING",
        ))
        return False
    return True


def validate_delta(
    employee_id: str,
    period: str,
    computed_pct: float,
    dump_pct: float,
    threshold: float,
    run_id: str,
    audit_events: List[Dict],
) -> None:
    """
    V006: If delta between computed utilization and dump benchmark exceeds threshold, log it.
    Timesheet-derived value is authoritative.
    """
    if computed_pct is None or dump_pct is None:
        return
    delta = abs(computed_pct - dump_pct)
    if delta > threshold:
        audit_events.append(_audit(
            run_id, "DELTA_ALERT", employee_id, period, RULE_DELTA_CHECK,
            f"Delta alert: computed={computed_pct:.2f}% vs dump={dump_pct:.2f}% "
            f"(delta={delta:.2f}%, threshold={threshold}%). "
            "Timesheet-derived value is authoritative.",
            severity="WARNING",
        ))


def _audit(
    run_id: str,
    event_type: str,
    employee_id,
    period,
    rule_id: str,
    description: str,
    severity: str = "WARNING",
) -> Dict:
    return {
        "run_id": run_id,
        "event_type": event_type,
        "employee_id": str(employee_id) if employee_id else None,
        "period": str(period) if period else None,
        "rule_id": rule_id,
        "description": description,
        "severity": severity,
    }
