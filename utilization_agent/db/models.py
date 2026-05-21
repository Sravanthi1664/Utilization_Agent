"""
models.py — SQLAlchemy ORM models for the Utilization Agent.
"""
from sqlalchemy import (
    Column, String, Float, Boolean, Integer,
    DateTime, Text, create_engine
)
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime
import os

Base = declarative_base()


class UtilizationAnalytics(Base):
    """Primary analytics table — one row per employee per period."""
    __tablename__ = "utilization_analytics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(String(64), nullable=False, index=True)
    employee_name = Column(String(256))
    period = Column(String(7), nullable=False, index=True)      # YYYY-MM
    period_label = Column(String(32))                           # "Jan 2025"

    # M1 — Historical Utilization
    utilization_pct = Column(Float)
    billable_utilization_pct = Column(Float)
    billable_hours_approved = Column(Float, default=0.0)
    non_billable_hours_approved = Column(Float, default=0.0)
    available_capacity_hours = Column(Float)
    low_utilization_flag = Column(Boolean, default=False)
    over_utilization_flag = Column(Boolean, default=False)
    utilization_gap = Column(Float, default=0.0)

    # M2 — Trend
    trend_direction = Column(String(16))        # Improving / Stable / Declining
    trend_basis_periods = Column(Integer, default=0)

    # Org Context
    sl = Column(String(128))
    ssl = Column(String(128))
    rm = Column(String(256))
    location_category = Column(String(128))
    country = Column(String(128))
    city = Column(String(128))
    grade = Column(String(64))

    # Project Context
    project_id = Column(String(128))
    project_name = Column(String(256))
    project_role = Column(String(128))
    project_status = Column(String(64))
    billing_type = Column(String(64))

    # Allocation
    allocation_pct = Column(Float)
    bench_flag = Column(Boolean, default=False)
    bench_aging = Column(String(64))

    # M5 Insight
    improvement_opportunity_category = Column(String(256), default="N/A")

    # Audit
    run_date = Column(String(32))
    formula_version = Column(String(16), default="1.0")
    data_source = Column(Text, default="Based on submitted timesheet data — not verified actuals")
    created_at = Column(DateTime, default=datetime.utcnow)


class AuditLog(Base):
    """Validation rejections, delta alerts, and pipeline events."""
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(64), index=True)
    event_type = Column(String(32))     # REJECTION / DELTA_ALERT / PERIOD_MISMATCH / ERROR
    employee_id = Column(String(64))
    period = Column(String(7))
    rule_id = Column(String(16))
    description = Column(Text)
    severity = Column(String(16), default="WARNING")
    created_at = Column(DateTime, default=datetime.utcnow)


class TrendSummary(Base):
    """M2 trend direction per org slice per period."""
    __tablename__ = "trend_summary"

    id = Column(Integer, primary_key=True, autoincrement=True)
    period = Column(String(7), index=True)
    dimension = Column(String(32))          # rm / ssl / location / grade
    dimension_value = Column(String(256))
    trend_direction = Column(String(16))
    latest_avg_utilization = Column(Float)
    prior_avg_utilization = Column(Float)
    basis_periods = Column(Integer)
    run_date = Column(String(32))
    created_at = Column(DateTime, default=datetime.utcnow)


class UtilizationForecast(Base):
    """M3/M4 Forecast — projected utilization per org slice."""
    __tablename__ = "utilization_forecast"

    id = Column(Integer, primary_key=True, autoincrement=True)
    period = Column(String(7), index=True)      # YYYY-MM (future period)
    dimension = Column(String(32))              # overall / rm / ssl / location / project
    dimension_value = Column(String(256))
    projected_utilization_pct = Column(Float)
    projected_bench_headcount = Column(Float)
    projected_available_capacity_hours = Column(Float)
    confidence_score = Column(Float)            # 0.0 to 1.0
    confidence_label = Column(String(16))       # High / Medium / Low
    basis_history_periods = Column(Integer)
    forecast_method = Column(String(64), default="Linear Extrapolation")

    # M4 Risk Flags
    projected_utilization_risk = Column(Boolean, default=False)
    upcoming_rolloff_flag = Column(Boolean, default=False)
    likely_bench_transition_flag = Column(Boolean, default=False)
    risk_category = Column(String(32))          # HIGH / MEDIUM / LOW / NONE
    rolloff_headcount = Column(Integer, default=0)
    avg_allocation_pct = Column(Float)
    trend_direction = Column(String(16))        # Improving / Stable / Declining

    run_date = Column(String(32))
    label = Column(Text, default="PROJECTED — Not actuals.")

    # LLM Forecast Intelligence
    llm_narrative = Column(Text)
    llm_intervention = Column(Text)
    llm_urgency = Column(String(32))
    llm_enriched = Column(Boolean, default=False)

    created_at = Column(DateTime, default=datetime.utcnow)


class InsightRecord(Base):
    """M5 — Improvement opportunities (LLM-generated or rule-based)."""
    __tablename__ = "insight_record"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(64), index=True)

    category = Column(String(64))
    description = Column(Text)
    recommended_action = Column(Text)
    source = Column(String(32))                  # M5_LLM / M5_RULE_BASED

    affected_group = Column(String(256))
    affected_headcount = Column(Integer, default=0)
    utilization_gap_pct = Column(Float, default=0.0)

    priority_score = Column(Float, default=0.0)
    priority_rank = Column(Integer, default=0)

    run_date = Column(String(32))
    created_at = Column(DateTime, default=datetime.utcnow)


def get_engine(db_url: str = None):
    """Return SQLAlchemy engine. Reads DATABASE_URL from environment."""
    if db_url is None:
        db_url = os.environ.get(
            "DATABASE_URL",
            "sqlite:///./utilization_agent.db"
        )
    return create_engine(db_url, echo=False)


def get_session(engine=None):
    if engine is None:
        engine = get_engine()
    Session = sessionmaker(bind=engine)
    return Session()


def init_db(engine=None):
    """Create all tables if they don't exist."""
    if engine is None:
        engine = get_engine()
    Base.metadata.create_all(engine)
    print("[DB] Tables initialised.")
    return engine
