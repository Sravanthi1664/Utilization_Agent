"""
store.py — DB read/write helpers (PostgreSQL, SQLite-compatible).
"""
from __future__ import annotations
import logging
from typing import Any, Dict, List, Optional
import pandas as pd
from sqlalchemy.orm import Session
from sqlalchemy import text

from db.models import (
    UtilizationAnalytics, AuditLog, TrendSummary, UtilizationForecast,
    InsightRecord, get_engine, get_session, init_db
)

logger = logging.getLogger(__name__)


def ensure_db(db_url: str = None) -> None:
    """Initialise DB tables if not yet created."""
    engine = get_engine(db_url)
    init_db(engine)
    return engine


def upsert_utilization_records(records: List[Dict], db_url: str = None) -> int:
    """
    Upsert a list of utilization dicts into utilization_analytics.
    Uses DELETE + INSERT pattern (works with both SQLite and PostgreSQL).
    Returns count of rows written.
    """
    if not records:
        logger.warning("[Store] No utilization records to write.")
        return 0

    engine = get_engine(db_url)
    init_db(engine)
    session: Session = get_session(engine)

    written = 0
    try:
        for rec in records:
            emp_id = str(rec.get("employee_id", ""))
            period = str(rec.get("period", ""))

            session.query(UtilizationAnalytics).filter_by(
                employee_id=emp_id, period=period
            ).delete()

            row = UtilizationAnalytics(**{
                k: v for k, v in rec.items()
                if hasattr(UtilizationAnalytics, k)
            })
            session.add(row)
            written += 1

        session.commit()
        logger.info(f"[Store] Wrote {written} utilization records.")
    except Exception as e:
        session.rollback()
        logger.error(f"[Store] Failed to write utilization records: {e}")
        raise
    finally:
        session.close()

    return written


def upsert_trend_records(records: List[Dict], db_url: str = None) -> int:
    """Upsert trend summary records."""
    if not records:
        return 0

    engine = get_engine(db_url)
    session: Session = get_session(engine)

    written = 0
    try:
        for rec in records:
            session.query(TrendSummary).filter_by(
                period=rec.get("period"),
                dimension=rec.get("dimension"),
                dimension_value=rec.get("dimension_value"),
            ).delete()
            row = TrendSummary(**{
                k: v for k, v in rec.items()
                if hasattr(TrendSummary, k)
            })
            session.add(row)
            written += 1
        session.commit()
    except Exception as e:
        session.rollback()
        logger.error(f"[Store] Failed to write trend records: {e}")
        raise
    finally:
        session.close()

    return written


def upsert_forecast_records(records: List[Dict], db_url: str = None) -> int:
    """Upsert M3/M4 forecast records."""
    if not records:
        return 0

    engine = get_engine(db_url)
    session: Session = get_session(engine)

    written = 0
    try:
        for rec in records:
            session.query(UtilizationForecast).filter_by(
                period=rec.get("period"),
                dimension=rec.get("dimension"),
                dimension_value=rec.get("dimension_value"),
            ).delete()
            row = UtilizationForecast(**{
                k: v for k, v in rec.items()
                if hasattr(UtilizationForecast, k)
            })
            session.add(row)
            written += 1
        session.commit()
        logger.info(f"[Store] Wrote {written} forecast records.")
    except Exception as e:
        session.rollback()
        logger.error(f"[Store] Failed to write forecast records: {e}")
        raise
    finally:
        session.close()

    return written


def log_audit_events(events: List[Dict], db_url: str = None) -> int:
    """Append audit log events."""
    if not events:
        return 0

    engine = get_engine(db_url)
    session: Session = get_session(engine)

    written = 0
    try:
        for ev in events:
            row = AuditLog(**{
                k: v for k, v in ev.items()
                if hasattr(AuditLog, k)
            })
            session.add(row)
            written += 1
        session.commit()
    except Exception as e:
        session.rollback()
        logger.error(f"[Store] Failed to write audit events: {e}")
        raise
    finally:
        session.close()

    return written


def query_utilization(
    dimension: str = "project",
    period: Optional[str] = None,
    time_grain: str = "1m",
    filters: Optional[Dict] = None,
    db_url: str = None,
) -> List[Dict]:
    """
    Query utilization_analytics with optional filters.
    dimension: project / rm / ssl / location / employee / grade
    time_grain: 1m / 2m / quarter
    """
    engine = get_engine(db_url)
    session: Session = get_session(engine)

    try:
        q = session.query(UtilizationAnalytics)

        if period:
            if time_grain == "1m":
                q = q.filter(UtilizationAnalytics.period == period)
            elif time_grain == "2m":
                periods = _get_prior_periods(period, 2)
                q = q.filter(UtilizationAnalytics.period.in_(periods))
            elif time_grain == "quarter":
                periods = _get_quarter_periods(period)
                q = q.filter(UtilizationAnalytics.period.in_(periods))

        if filters:
            if filters.get("rm"):
                q = q.filter(UtilizationAnalytics.rm == filters["rm"])
            if filters.get("ssl"):
                q = q.filter(UtilizationAnalytics.ssl == filters["ssl"])
            if filters.get("grade"):
                q = q.filter(UtilizationAnalytics.grade == filters["grade"])
            if filters.get("location"):
                q = q.filter(UtilizationAnalytics.location_category == filters["location"])
            if filters.get("bench_only"):
                q = q.filter(UtilizationAnalytics.bench_flag == True)
            if filters.get("low_util_only"):
                q = q.filter(UtilizationAnalytics.low_utilization_flag == True)

        rows = q.all()
        return [_row_to_dict(r) for r in rows]
    finally:
        session.close()


def query_summary(dimension: str = "rm", period: str = None, time_grain: str = "1m", db_url: str = None) -> List[Dict]:
    """Aggregated summary grouped by dimension."""
    engine = get_engine(db_url)
    session: Session = get_session(engine)

    dim_col_map = {
        "rm": "rm", "ssl": "ssl", "grade": "grade",
        "location": "location_category", "project": "project_name",
        "employee": "employee_name",
    }
    col = dim_col_map.get(dimension, "rm")

    try:
        where = ""
        if period:
            if time_grain == "1m":
                where = f"WHERE period = '{period}'"
            elif time_grain == "2m":
                periods = _get_prior_periods(period, 2)
                p_list = ", ".join(f"'{p}'" for p in periods)
                where = f"WHERE period IN ({p_list})"
            elif time_grain == "quarter":
                periods = _get_quarter_periods(period)
                p_list = ", ".join(f"'{p}'" for p in periods)
                where = f"WHERE period IN ({p_list})"

        sql = f"""
            SELECT
                {col} as dimension_value,
                COUNT(DISTINCT employee_id) as headcount,
                ROUND(AVG(utilization_pct), 2) as avg_utilization_pct,
                ROUND(AVG(billable_utilization_pct), 2) as avg_billable_utilization_pct,
                ROUND(SUM(billable_hours_approved), 2) as total_billable_hours,
                ROUND(SUM(non_billable_hours_approved), 2) as total_non_billable_hours,
                ROUND(SUM(available_capacity_hours), 2) as total_capacity_hours,
                SUM(CASE WHEN bench_flag = TRUE THEN 1 ELSE 0 END) as bench_count,
                SUM(CASE WHEN low_utilization_flag = 1 THEN 1 ELSE 0 END) as low_util_count,
                SUM(CASE WHEN over_utilization_flag = 1 THEN 1 ELSE 0 END) as over_util_count,
                ROUND(AVG(utilization_gap), 2) as avg_utilization_gap
            FROM utilization_analytics
            {where}
            GROUP BY {col}
            ORDER BY avg_utilization_pct DESC
        """
        result = session.execute(text(sql))
        return [dict(zip(result.keys(), row)) for row in result]
    finally:
        session.close()


def query_available_periods(db_url: str = None) -> List[str]:
    """Return sorted list of available periods."""
    engine = get_engine(db_url)
    session: Session = get_session(engine)
    try:
        result = session.execute(
            text("SELECT DISTINCT period FROM utilization_analytics ORDER BY period DESC")
        )
        return [row[0] for row in result]
    finally:
        session.close()


def query_audit_log(run_id: str = None, limit: int = 500, db_url: str = None) -> List[Dict]:
    """Fetch audit log events."""
    engine = get_engine(db_url)
    session: Session = get_session(engine)
    try:
        q = session.query(AuditLog)
        if run_id:
            q = q.filter(AuditLog.run_id == run_id)
        q = q.order_by(AuditLog.created_at.desc()).limit(limit)
        return [_row_to_dict(r) for r in q.all()]
    finally:
        session.close()


def query_trend(period: str = None, dimension: str = None, db_url: str = None) -> List[Dict]:
    """Fetch M2 trend records."""
    engine = get_engine(db_url)
    session: Session = get_session(engine)
    try:
        q = session.query(TrendSummary)
        if period:
            q = q.filter(TrendSummary.period == period)
        if dimension:
            q = q.filter(TrendSummary.dimension == dimension)
        return [_row_to_dict(r) for r in q.all()]
    finally:
        session.close()


def query_forecast(
    period: str = None,
    dimension: str = None,
    dimension_value: str = None,
    db_url: str = None
) -> List[Dict]:
    """Fetch M3/M4 forecast records."""
    engine = get_engine(db_url)
    session: Session = get_session(engine)
    try:
        q = session.query(UtilizationForecast)
        if period:
            q = q.filter(UtilizationForecast.period == period)
        if dimension:
            q = q.filter(UtilizationForecast.dimension == dimension)
        if dimension_value:
            q = q.filter(UtilizationForecast.dimension_value == dimension_value)
        return [_row_to_dict(r) for r in q.all()]
    finally:
        session.close()


def query_forecast_risk(
    dimension: str = None,
    risk_category: str = None,
    db_url: str = None,
) -> List[Dict]:
    """Fetch forecast records with active risk flags, optionally filtered by dimension and risk_category."""
    engine = get_engine(db_url)
    session: Session = get_session(engine)
    try:
        q = session.query(UtilizationForecast).filter(
            (UtilizationForecast.projected_utilization_risk == True) |
            (UtilizationForecast.upcoming_rolloff_flag == True) |
            (UtilizationForecast.likely_bench_transition_flag == True)
        )
        if dimension:
            q = q.filter(UtilizationForecast.dimension == dimension)
        if risk_category:
            q = q.filter(UtilizationForecast.risk_category == risk_category.upper())

        rows = q.order_by(UtilizationForecast.risk_category.asc()).all()
        return [_row_to_dict(r) for r in rows]
    finally:
        session.close()


def query_forecast_rolloff(db_url: str = None) -> List[Dict]:
    """Fetch forecast records with upcoming roll-off flags, ordered by rolloff_headcount."""
    engine = get_engine(db_url)
    session: Session = get_session(engine)
    try:
        q = session.query(UtilizationForecast).filter(
            UtilizationForecast.upcoming_rolloff_flag == True
        ).order_by(UtilizationForecast.rolloff_headcount.desc())
        return [_row_to_dict(r) for r in q.all()]
    finally:
        session.close()


def upsert_insight_records(records: List[Dict], db_url: str = None) -> int:
    """
    Write M5 insight records to the insight_record table.
    Clears previous insights for the same run_id before writing.
    """
    if not records:
        return 0

    engine = get_engine(db_url)
    session: Session = get_session(engine)
    try:
        run_id = records[0].get("run_id", "")
        if run_id:
            session.query(InsightRecord).filter(
                InsightRecord.run_id == run_id
            ).delete()

        for rec in records:
            row = InsightRecord(
                run_id=rec.get("run_id", ""),
                category=rec.get("category", "General"),
                description=rec.get("description", ""),
                recommended_action=rec.get("recommended_action", ""),
                source=rec.get("source", "M5_RULE_BASED"),
                affected_group=rec.get("affected_group", ""),
                affected_headcount=rec.get("affected_headcount", 0),
                utilization_gap_pct=rec.get("utilization_gap_pct", 0.0),
                priority_score=rec.get("priority_score", 0.0),
                priority_rank=rec.get("priority_rank", 0),
                run_date=rec.get("run_date", ""),
            )
            session.add(row)

        session.commit()
        count = len(records)
        logger.info(f"[Store] Wrote {count} insight records.")
        return count
    except Exception as e:
        session.rollback()
        logger.error(f"[Store] Insight write failed: {e}")
        raise
    finally:
        session.close()


def query_insights(
    category: str = None,
    source: str = None,
    run_id: str = None,
    db_url: str = None,
) -> List[Dict]:
    """Fetch M5 insight records, optionally filtered. Ordered by priority_score descending."""
    engine = get_engine(db_url)
    session: Session = get_session(engine)
    try:
        q = session.query(InsightRecord)
        if category:
            q = q.filter(InsightRecord.category == category)
        if source:
            q = q.filter(InsightRecord.source == source)
        if run_id:
            q = q.filter(InsightRecord.run_id == run_id)

        rows = q.order_by(InsightRecord.priority_score.desc()).all()
        return [_row_to_dict(r) for r in rows]
    finally:
        session.close()


def _row_to_dict(row) -> Dict:
    """Convert SQLAlchemy model instance to dict."""
    return {col.name: getattr(row, col.name) for col in row.__table__.columns}


def _get_prior_periods(current_period: str, n: int) -> List[str]:
    """Return list of n most recent months up to current_period."""
    from datetime import datetime
    from dateutil.relativedelta import relativedelta
    base = datetime.strptime(current_period, "%Y-%m")
    return [(base - relativedelta(months=i)).strftime("%Y-%m") for i in range(n)]


def _get_quarter_periods(period: str) -> List[str]:
    """Return the 3 months of the quarter containing period."""
    from datetime import datetime, date
    base = datetime.strptime(period, "%Y-%m")
    quarter_start = ((base.month - 1) // 3) * 3 + 1
    return [
        date(base.year, quarter_start, 1).strftime("%Y-%m"),
        date(base.year, quarter_start + 1, 1).strftime("%Y-%m"),
        date(base.year, quarter_start + 2, 1).strftime("%Y-%m"),
    ]
