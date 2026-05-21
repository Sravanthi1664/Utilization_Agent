"""
schema.py — Pydantic models for LangGraph state and DB entities.
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from datetime import datetime


class AgentState(BaseModel):
    """Shared state passed through all LangGraph nodes."""

    config: Dict[str, Any] = Field(default_factory=dict)
    config_loaded: bool = False

    df_ris_records: List[Dict] = Field(default_factory=list)
    df_ts_records: List[Dict] = Field(default_factory=list)
    df_utl_records: List[Dict] = Field(default_factory=list)
    data_loaded: bool = False

    validation_errors: List[Dict] = Field(default_factory=list)
    rejected_row_count: int = 0
    period_mismatch_flagged: bool = False
    data_validated: bool = False

    utilization_records: List[Dict] = Field(default_factory=list)
    trend_records: List[Dict] = Field(default_factory=list)
    forecast_records: List[Dict] = Field(default_factory=list)
    rolloff_records: List[Dict] = Field(default_factory=list)
    metrics_computed: bool = False

    records_written: int = 0
    audit_events_written: int = 0
    db_stored: bool = False

    improvement_opportunities: List[Dict] = Field(default_factory=list)
    llm_insights_generated: bool = False

    run_id: str = ""
    run_date: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    formula_version: str = "1.0"
    pipeline_error: Optional[str] = None
    pipeline_complete: bool = False


class EmployeeUtilizationRecord(BaseModel):
    """One row per employee per period — primary analytics output."""

    employee_id: str
    employee_name: str

    period: str           # YYYY-MM
    period_label: str     # e.g. "Jan 2025"

    # M1 — Historical Utilization
    utilization_pct: Optional[float] = None
    billable_utilization_pct: Optional[float] = None
    billable_hours_approved: float = 0.0
    non_billable_hours_approved: float = 0.0
    available_capacity_hours: Optional[float] = None
    low_utilization_flag: bool = False
    over_utilization_flag: bool = False
    utilization_gap: float = 0.0

    # M2 — Trend
    trend_direction: Optional[str] = None   # Improving / Stable / Declining
    trend_basis_periods: int = 0

    # Org Context
    sl: Optional[str] = None
    ssl: Optional[str] = None
    rm: Optional[str] = None
    location_category: Optional[str] = None
    country: Optional[str] = None
    city: Optional[str] = None
    grade: Optional[str] = None

    # Project Context
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    project_role: Optional[str] = None
    project_status: Optional[str] = None
    billing_type: Optional[str] = None

    # Allocation
    allocation_pct: Optional[float] = None
    bench_flag: bool = False
    bench_aging: Optional[str] = None

    improvement_opportunity_category: Optional[str] = "N/A"

    run_date: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    formula_version: str = "1.0"
    data_source: str = "Based on submitted timesheet data — not verified actuals"


class AuditLogRecord(BaseModel):
    """Validation rejection, delta alert, or pipeline event."""

    run_id: str
    event_type: str        # REJECTION / DELTA_ALERT / PERIOD_MISMATCH / ERROR
    employee_id: Optional[str] = None
    period: Optional[str] = None
    rule_id: str
    description: str
    severity: str = "WARNING"
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class TrendRecord(BaseModel):
    """M2 trend direction per org slice."""

    period: str
    dimension: str          # rm / ssl / location / grade
    dimension_value: str
    trend_direction: str    # Improving / Stable / Declining
    latest_avg_utilization: float
    prior_avg_utilization: float
    basis_periods: int
    run_date: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
