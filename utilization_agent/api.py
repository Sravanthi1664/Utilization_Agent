
from __future__ import annotations
import logging
import os
import sys
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, BackgroundTasks, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from contextlib import asynccontextmanager

# Load .env file before anything reads os.environ
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass

# Ensure project root is in path
sys.path.insert(0, os.path.dirname(__file__))

from db.store import (
    query_utilization, query_summary, query_available_periods,
    query_audit_log, query_trend, query_forecast,
    query_forecast_risk, query_forecast_rolloff, query_insights, ensure_db
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        ensure_db()
        logger.info("[API] DB initialised.")
    except Exception as e:
        logger.error(f"[API] DB init failed: {e}")
    yield

# ─────────────────────────────────────────────
# App Setup
# ─────────────────────────────────────────────

app = FastAPI(
    title="Utilization Agent API",
    description=(
        "Agent 10 | ITC Infotech Hackathon 2026 | Historical Analytics.\n\n"
        "**TC5**: All data is based on submitted timesheet data — not verified actuals."
    ),
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DISCLAIMER = "Based on submitted timesheet data — not verified actuals"


# ─────────────────────────────────────────────
# Request / Response Models
# ─────────────────────────────────────────────

class PipelineResponse(BaseModel):
    status: str
    run_id: Optional[str] = None
    records_written: int = 0
    audit_events: int = 0
    opportunities_count: int = 0
    error: Optional[str] = None
    disclaimer: str = DISCLAIMER


class UtilizationResponse(BaseModel):
    data: List[Dict]
    count: int
    disclaimer: str = DISCLAIMER


class SummaryResponse(BaseModel):
    dimension: str
    period: Optional[str]
    data: List[Dict]
    disclaimer: str = DISCLAIMER


# ─────────────────────────────────────────────
# Pipeline Trigger
# ─────────────────────────────────────────────

_pipeline_status: Dict[str, Any] = {"status": "idle", "last_run": None}


@app.post("/run-pipeline", response_model=PipelineResponse, tags=["Pipeline"])
def run_pipeline_endpoint(background_tasks: BackgroundTasks):
    """
    Trigger the full LangGraph utilization pipeline.
    Runs data ingestion → validation → M1/M2 calculation → DB write.
    """
    if _pipeline_status.get("status") == "running":
        raise HTTPException(status_code=409, detail="Pipeline is already running.")

    _pipeline_status["status"] = "running"

    def _run():
        import time
        try:
            from agents.utilization_agent.agent import build_agent
            from agents.utilization_agent.schema import AgentState
            agent = build_agent()
            state = AgentState()
            
            final_state = None
            for output in agent.stream(state):
                node_name = list(output.keys())[0]
                _pipeline_status["status"] = f"running: {node_name}"
                final_state = output[node_name]
                time.sleep(0.5)  # UX delay so frontend can stream status
                
            _pipeline_status["status"] = "complete"
            
            res = final_state if isinstance(final_state, dict) else final_state.dict()
            _pipeline_status["last_result"] = res
            _pipeline_status["last_run"] = res.get("run_date")
        except Exception as e:
            _pipeline_status["status"] = "failed"
            _pipeline_status["error"] = str(e)
            logger.error(f"[API] Pipeline error: {e}", exc_info=True)

    background_tasks.add_task(_run)
    return PipelineResponse(
        status="started",
        disclaimer=DISCLAIMER,
    )


@app.get("/pipeline-status", tags=["Pipeline"])
def get_pipeline_status():
    """Get the status of the last pipeline run."""
    result = _pipeline_status.get("last_result", {})
    return {
        "status": _pipeline_status.get("status", "idle"),
        "last_run": _pipeline_status.get("last_run"),
        "records_written": result.get("records_written", 0) if isinstance(result, dict) else 0,
        "error": _pipeline_status.get("error"),
        "disclaimer": DISCLAIMER,
    }


# ─────────────────────────────────────────────
# Utilization Data
# ─────────────────────────────────────────────

@app.get("/utilization", response_model=UtilizationResponse, tags=["Analytics"])
def get_utilization(
    dimension: str = Query("project", description="project|rm|ssl|location|employee|grade"),
    period: Optional[str] = Query(None, description="YYYY-MM, e.g. 2025-01"),
    time_grain: str = Query("1m", description="1m|2m|quarter"),
    rm: Optional[str] = Query(None),
    ssl: Optional[str] = Query(None),
    grade: Optional[str] = Query(None),
    bench_only: bool = Query(False),
    low_util_only: bool = Query(False),
):
    """
    Query utilization data with optional filters.
    TC5: Response includes disclaimer.
    """
    filters = {
        "rm": rm, "ssl": ssl, "grade": grade,
        "bench_only": bench_only, "low_util_only": low_util_only,
    }
    try:
        data = query_utilization(
            dimension=dimension, period=period,
            time_grain=time_grain, filters=filters,
        )
        return UtilizationResponse(data=data, count=len(data))
    except Exception as e:
        logger.error(f"[API] /utilization error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/utilization/summary", response_model=SummaryResponse, tags=["Analytics"])
def get_summary(
    dimension: str = Query("rm", description="rm|ssl|grade|location|project|employee"),
    period: Optional[str] = Query(None, description="YYYY-MM"),
    time_grain: str = Query("1m", description="1m|2m|quarter"),
):
    """
    Aggregated utilization summary grouped by dimension.
    Used for dashboard KPI cards and bar charts.
    """
    try:
        data = query_summary(dimension=dimension, period=period, time_grain=time_grain)
        return SummaryResponse(dimension=dimension, period=period, data=data)
    except Exception as e:
        logger.error(f"[API] /utilization/summary error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/utilization/periods", tags=["Analytics"])
def get_periods():
    """List all available periods in the analytics table."""
    try:
        periods = query_available_periods()
        return {"periods": periods, "count": len(periods), "disclaimer": DISCLAIMER}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────
# Trend (M2)
# ─────────────────────────────────────────────

@app.get("/utilization/trend", tags=["Analytics"])
def get_trend(
    period: Optional[str] = Query(None),
    dimension: Optional[str] = Query(None, description="rm|ssl|location|grade"),
):
    """M2 trend direction per org slice."""
    try:
        data = query_trend(period=period, dimension=dimension)
        return {"data": data, "count": len(data), "disclaimer": DISCLAIMER}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────
# Forecast (M3/M4)
# ─────────────────────────────────────────────

@app.get("/forecast", tags=["Forecast"])
def get_forecast(
    dimension: Optional[str] = Query(None, description="overall|rm|ssl|location|project"),
    period: Optional[str] = Query(None, description="YYYY-MM (future period)")
):
    """
    M3/M4 Forecast — Projected utilization and capacity (FC3: labelled as Projected).
    Requires pipeline to have been run first.
    """
    try:
        data = query_forecast(period=period, dimension=dimension)
        return {
            "data": data,
            "count": len(data),
            "label": "PROJECTED — Not actuals. Based on trend extrapolation.",
            "disclaimer": DISCLAIMER,
        }
    except Exception as e:
        logger.error(f"[API] /forecast error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/forecast/risk", tags=["Forecast"])
def get_forecast_risk(
    dimension: Optional[str] = Query(None, description="overall|rm|ssl|location|project"),
    risk_category: Optional[str] = Query(None, description="HIGH|MEDIUM|LOW|NONE"),
):
    """
    M4 — Employees/groups at risk of underutilization.
    Returns forecast records with projected_utilization_risk, upcoming_rolloff_flag,
    or likely_bench_transition_flag.
    FC3: Labelled as PROJECTED.
    """
    try:
        data = query_forecast_risk(dimension=dimension, risk_category=risk_category)
        return {
            "data": data,
            "count": len(data),
            "label": "PROJECTED — Not actuals. Based on trend extrapolation.",
            "disclaimer": DISCLAIMER,
        }
    except Exception as e:
        logger.error(f"[API] /forecast/risk error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/forecast/rolloff", tags=["Forecast"])
def get_forecast_rolloff():
    """
    M4 — Upcoming roll-offs within 30/60/90 days.
    Returns forecast records with upcoming_rolloff_flag = True.
    FC3: Labelled as PROJECTED.
    """
    try:
        data = query_forecast_rolloff()
        return {
            "data": data,
            "count": len(data),
            "label": "PROJECTED — Not actuals. Based on RIS allocation data.",
            "disclaimer": DISCLAIMER,
        }
    except Exception as e:
        logger.error(f"[API] /forecast/rolloff error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────
# Insights (M5)
# ─────────────────────────────────────────────

@app.get("/insights", tags=["Insights"])
def get_insights(
    category: Optional[str] = Query(None, description="Bench Deployment|Underutilization|Cross-Training|Reallocation"),
    source: Optional[str] = Query(None, description="M5_LLM|M5_RULE_BASED"),
    run_id: Optional[str] = Query(None, description="Pipeline run ID"),
):
    """
    M5 — Improvement opportunities.
    Returns persisted insight records from DB, filterable by category, source, or run_id.
    Results are ranked by priority_score (headcount × utilization gap).
    """
    try:
        data = query_insights(category=category, source=source, run_id=run_id)
        return {
            "data": data,
            "count": len(data),
            "disclaimer": DISCLAIMER,
        }
    except Exception as e:
        logger.error(f"[API] /insights error: {e}")
        # Fallback to in-memory pipeline results if DB query fails
        result = _pipeline_status.get("last_result", {})
        opportunities = result.get("improvement_opportunities", []) if isinstance(result, dict) else []
        return {
            "data": opportunities,
            "count": len(opportunities),
            "disclaimer": DISCLAIMER,
        }


@app.get("/insights/export", tags=["Insights"])
def export_insights(
    category: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
):
    """
    M5 — Export improvement opportunities as JSON for downstream use.
    Returns a clean, export-ready list without internal metadata.
    """
    try:
        data = query_insights(category=category, source=source)
        export_data = [
            {
                "priority_rank": d.get("priority_rank"),
                "category": d.get("category"),
                "description": d.get("description"),
                "recommended_action": d.get("recommended_action"),
                "source": d.get("source"),
                "affected_group": d.get("affected_group"),
                "affected_headcount": d.get("affected_headcount"),
                "utilization_gap_pct": d.get("utilization_gap_pct"),
                "priority_score": d.get("priority_score"),
            }
            for d in data
        ]
        return {
            "data": export_data,
            "count": len(export_data),
            "format": "export",
            "disclaimer": DISCLAIMER,
        }
    except Exception as e:
        logger.error(f"[API] /insights/export error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────
# Audit Log
# ─────────────────────────────────────────────

@app.get("/audit-log", tags=["Audit"])
def get_audit_log(
    run_id: Optional[str] = Query(None),
    limit: int = Query(500, le=2000),
):
    """Validation rejections, delta alerts, and pipeline events."""
    try:
        data = query_audit_log(run_id=run_id, limit=limit)
        return {"data": data, "count": len(data)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────
# Health
# ─────────────────────────────────────────────

@app.get("/health", tags=["System"])
def health():
    return {
        "status": "ok",
        "agent": "Utilization Agent (Agent 10)",
        "formula_version": "1.0",
        "disclaimer": DISCLAIMER,
    }


# ─────────────────────────────────────────────
# Time Series (billable / non-billable monthly)
# ─────────────────────────────────────────────

@app.get("/utilization/timeseries", tags=["Analytics"])
def get_timeseries(
    dimension: str = Query("overall", description="overall|rm|ssl|project"),
    dimension_value: Optional[str] = Query(None),
):
    """
    Monthly billable vs non-billable utilization over time.
    Returns one row per period with avg billable %, non-billable %, and total headcount.
    Used for stacked area charts and period-over-period comparisons.
    """
    try:
        data = query_utilization(dimension="employee", period=None, time_grain="1m", filters={})
        from collections import defaultdict
        period_stats = defaultdict(lambda: {
            "billable_total": 0, "nonbillable_total": 0,
            "util_total": 0, "count": 0, "bench": 0, "flagged": 0,
        })
        for rec in data:
            p = rec.get("period", "")
            if not p or p == "NaT":
                continue
            # Optional filter by dimension
            if dimension != "overall" and dimension_value:
                if rec.get(dimension, "") != dimension_value:
                    continue
            s = period_stats[p]
            s["billable_total"] += rec.get("billable_utilization_pct") or 0
            s["nonbillable_total"] += max(0, (rec.get("utilization_pct") or 0) - (rec.get("billable_utilization_pct") or 0))
            s["util_total"] += rec.get("utilization_pct") or 0
            s["count"] += 1
            if rec.get("bench_flag"):
                s["bench"] += 1
            if rec.get("low_utilization_flag"):
                s["flagged"] += 1

        result = []
        for p in sorted(period_stats.keys()):
            s = period_stats[p]
            n = s["count"] or 1
            result.append({
                "period": p,
                "avg_billable_pct": round(s["billable_total"] / n, 1),
                "avg_nonbillable_pct": round(s["nonbillable_total"] / n, 1),
                "avg_utilization_pct": round(s["util_total"] / n, 1),
                "headcount": s["count"],
                "bench_count": s["bench"],
                "flagged_count": s["flagged"],
            })
        return {"data": result, "count": len(result), "disclaimer": DISCLAIMER}
    except Exception as e:
        logger.error(f"[API] /utilization/timeseries error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────
# Employee Drill-Down
# ─────────────────────────────────────────────

@app.get("/utilization/employees", tags=["Analytics"])
def get_employees(
    rm: Optional[str] = Query(None),
    ssl: Optional[str] = Query(None),
    project_name: Optional[str] = Query(None),
    grade: Optional[str] = Query(None),
    location: Optional[str] = Query(None),
    period: Optional[str] = Query(None),
    time_grain: str = Query("1m", description="1m|2m|quarter"),
    bench_only: bool = Query(False),
    low_util_only: bool = Query(False),
    limit: int = Query(100, le=500),
):
    """
    Employee-level drill-down. Returns individual employee records
    filtered by RM, SSL, grade, location, project, or flags.
    """
    try:
        filters = {
            "rm": rm, "ssl": ssl, "grade": grade, "location": location,
            "bench_only": bench_only, "low_util_only": low_util_only,
        }
        data = query_utilization(
            dimension="employee", period=period, time_grain=time_grain, filters=filters,
        )
        # Additional client-side filter for project
        if project_name:
            data = [d for d in data if (d.get("project_name") or "").lower() == project_name.lower()]
        data = data[:limit]
        return {"data": data, "count": len(data), "disclaimer": DISCLAIMER}
    except Exception as e:
        logger.error(f"[API] /utilization/employees error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────
# HR Executive Endpoints
# ─────────────────────────────────────────────

@app.get("/hr/bench-capacity", tags=["HR Executive"])
def get_bench_capacity(
    period: Optional[str] = Query(None, description="YYYY-MM. Defaults to latest period."),
    limit: int = Query(50, le=200),
):
    """
    Returns employees currently on the bench, sorted by grade seniority.
    Used by HR to identify immediately deployable headcount.
    """
    try:
        data = query_utilization(dimension="employee", period=period, time_grain="1m", filters={"bench_only": True})
        # Sort by grade seniority (A1 > A2 > B1... heuristic: shorter = more senior)
        grade_order = {"A1": 1, "A2": 2, "B1": 3, "B2": 4, "C1": 5, "C2": 6, "D1": 7, "D2": 8}
        data.sort(key=lambda x: grade_order.get(str(x.get("grade", "Z")), 99))
        data = data[:limit]
        return {
            "data": data,
            "count": len(data),
            "summary": {
                "total_bench_headcount": len(data),
                "grades": list(set(d.get("grade") for d in data if d.get("grade"))),
            },
            "disclaimer": DISCLAIMER,
        }
    except Exception as e:
        logger.error(f"[API] /hr/bench-capacity error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/hr/burnout-watchlist", tags=["HR Executive"])
def get_burnout_watchlist(
    threshold_pct: float = Query(100.0, description="Utilization threshold above which employee is flagged"),
    period: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
):
    """
    Employees consistently over-utilized (burnout risk).
    Flag anyone averaging >100% utilization in the selected period.
    """
    try:
        data = query_utilization(dimension="employee", period=period, time_grain="1m", filters={})
        # Flag those over threshold
        burnout = [
            d for d in data
            if (d.get("utilization_pct") or 0) >= threshold_pct
            and not d.get("bench_flag", False)
        ]
        # Sort highest utilization first
        burnout.sort(key=lambda x: x.get("utilization_pct", 0), reverse=True)
        burnout = burnout[:limit]
        return {
            "data": burnout,
            "count": len(burnout),
            "threshold_pct": threshold_pct,
            "disclaimer": DISCLAIMER,
        }
    except Exception as e:
        logger.error(f"[API] /hr/burnout-watchlist error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/hr/shadow-bench", tags=["HR Executive"])
def get_shadow_bench(
    billable_max_pct: float = Query(30.0, description="Max billable % to flag as shadow bench"),
    util_min_pct: float = Query(50.0, description="Min total util % (to exclude true bench)"),
    period: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
):
    """
    The 'Shadow Bench': Employees showing decent total utilization but very low BILLABLE
    utilization — likely stuck on internal/admin work that generates no revenue.
    """
    try:
        data = query_utilization(dimension="employee", period=period, time_grain="1m", filters={})
        shadow = [
            d for d in data
            if (d.get("billable_utilization_pct") or 0) <= billable_max_pct
            and (d.get("utilization_pct") or 0) >= util_min_pct
            and not d.get("bench_flag", False)
        ]
        shadow.sort(key=lambda x: x.get("billable_utilization_pct", 0))
        shadow = shadow[:limit]
        return {
            "data": shadow,
            "count": len(shadow),
            "filters": {"billable_max_pct": billable_max_pct, "util_min_pct": util_min_pct},
            "disclaimer": DISCLAIMER,
        }
    except Exception as e:
        logger.error(f"[API] /hr/shadow-bench error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/analytics/llm", tags=["Analytics"])
def get_llm_analytics():
    """
    LLM-powered analytical brief on the current workforce utilization state.
    Reads live aggregated metrics from DB and generates an executive-grade narrative
    including: key risks, trend analysis, billable leakage insights, and strategic actions.
    TC3: Only aggregated group-level data — no individual PII sent to LLM.
    """
    try:
        import os, json, re

        # ── 1. Gather live metrics ────────────────────────────────────────
        periods = query_available_periods()
        latest_period = periods[-1] if periods else None
        all_data = query_utilization(dimension="employee", period=latest_period, time_grain="1m", filters={})

        total_hc = len(all_data)
        bench_count = sum(1 for d in all_data if d.get("bench_flag"))
        high_util = sum(1 for d in all_data if (d.get("utilization_pct") or 0) >= 100 and not d.get("bench_flag"))
        low_util = sum(1 for d in all_data if 0 < (d.get("utilization_pct") or 0) < 75 and not d.get("bench_flag"))
        avg_util = sum(d.get("utilization_pct") or 0 for d in all_data if not d.get("bench_flag")) / max(1, total_hc - bench_count)
        avg_billable = sum(d.get("billable_utilization_pct") or 0 for d in all_data if not d.get("bench_flag")) / max(1, total_hc - bench_count)

        # SSL summary (top 10 worst-performing)
        from db.store import query_summary
        ssl_data = query_summary(dimension="ssl", period=latest_period, time_grain="1m")
        ssl_data.sort(key=lambda x: x.get("avg_utilization_pct") or 0)
        worst_ssls = [
            {"ssl": d.get("dimension_value"), "util_pct": round(d.get("avg_utilization_pct") or 0, 1), "hc": d.get("headcount")}
            for d in ssl_data[:8]
        ]

        # Forecast risk summary
        forecast_data = query_forecast()
        high_risk = [f for f in forecast_data if f.get("risk_category") == "HIGH" and f.get("dimension") != "overall"]
        medium_risk = [f for f in forecast_data if f.get("risk_category") == "MEDIUM" and f.get("dimension") != "overall"]

        # ── 2. Build anonymised prompt (TC3) ─────────────────────────────
        metrics_block = f"""
CURRENT PERIOD: {latest_period or 'Latest'}
TOTAL HEADCOUNT: {total_hc}
ON BENCH: {bench_count} ({round(bench_count/max(1,total_hc)*100,1)}%)
BELOW 75% TARGET: {low_util} employees
OVERUTILIZED (>100%): {high_util} employees
AVG UTILIZATION: {round(avg_util,1)}%
AVG BILLABLE UTILIZATION: {round(avg_billable,1)}%
BILLABLE GAP: {round(avg_util - avg_billable,1)}%

WORST PERFORMING GROUPS (by SSL):
{chr(10).join([f"  - {s['ssl']}: {s['util_pct']}% ({s['hc']} people)" for s in worst_ssls])}

FORECAST RISK ALERTS:
  - HIGH RISK groups: {len(high_risk)} (projected below 50% utilization)
  - MEDIUM RISK groups: {len(medium_risk)} (projected 50-75% utilization)
"""

        prompt = f"""You are a senior workforce analytics consultant at an enterprise IT services firm.
Analyse the following utilization data and generate a structured analytical brief.

DATA:
{metrics_block}

Generate a JSON response with exactly these keys:
{{
  "executive_summary": "3-4 sentence high-level summary of workforce utilization health",
  "critical_findings": [
    {{"title": "...", "detail": "2-sentence insight", "severity": "critical|warning|info"}}
  ],
  "trend_analysis": "2-3 sentences on utilization trends and patterns observed",
  "billable_analysis": "2-3 sentences specifically on the billable vs non-billable gap and revenue leakage",
  "strategic_recommendations": [
    {{"action": "...", "rationale": "...", "impact": "..."}}
  ],
  "risk_outlook": "2 sentences on the 3-month forecast risk outlook",
  "confidence": "high|medium|low"
}}

Return ONLY the JSON. Be specific, actionable, and data-driven.
"""

        # ── 3. Call LLM ──────────────────────────────────────────────────
        api_key = (
            os.environ.get("OPENROUTER_API_KEY")
            or os.environ.get("GROQ_API_KEY")
            or os.environ.get("OPENAI_API_KEY", "")
        )

        if not api_key:
            raise HTTPException(status_code=503, detail="No LLM API key configured in .env")

        if os.environ.get("OPENROUTER_API_KEY"):
            base_url = os.environ.get("OPENAI_BASE_URL", "https://openrouter.ai/api/v1")
            model = os.environ.get("LLM_MODEL", "openai/gpt-4o-mini")
        elif os.environ.get("GROQ_API_KEY"):
            base_url = "https://api.groq.com/openai/v1"
            model = os.environ.get("LLM_MODEL", "llama-3.1-70b-versatile")
        else:
            base_url = None
            model = os.environ.get("LLM_MODEL", "gpt-4o-mini")

        from langchain_openai import ChatOpenAI
        from langchain_core.messages import HumanMessage, SystemMessage

        llm = ChatOpenAI(model=model, api_key=api_key, base_url=base_url, max_tokens=1800)
        response = llm.invoke([
            SystemMessage(content="You are a world-class workforce analytics consultant. Respond only with valid JSON."),
            HumanMessage(content=prompt),
        ])

        raw = response.content
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            raise ValueError("LLM did not return valid JSON")

        result = json.loads(match.group(0))
        result["generated_at"] = latest_period
        result["data_points"] = {
            "total_headcount": total_hc,
            "bench_count": bench_count,
            "low_util_count": low_util,
            "high_util_count": high_util,
            "avg_utilization_pct": round(avg_util, 1),
            "avg_billable_pct": round(avg_billable, 1),
            "high_risk_groups": len(high_risk),
            "medium_risk_groups": len(medium_risk),
        }
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[API] /analytics/llm error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/hr/executive-summary", tags=["HR Executive"])

def get_executive_summary():
    """
    A single endpoint that returns all key HR metrics for the morning briefing card.
    Aggregates bench count, burnout count, shadow bench count, and top action items.
    """
    try:
        # Get latest period
        periods = query_available_periods()
        latest_period = periods[-1] if periods else None

        all_employees = query_utilization(dimension="employee", period=latest_period, time_grain="1m", filters={})

        total_hc = len(all_employees)
        bench_count = sum(1 for d in all_employees if d.get("bench_flag"))
        burnout_count = sum(1 for d in all_employees if (d.get("utilization_pct") or 0) >= 100 and not d.get("bench_flag"))
        shadow_bench_count = sum(
            1 for d in all_employees
            if (d.get("billable_utilization_pct") or 0) <= 30
            and (d.get("utilization_pct") or 0) >= 50
            and not d.get("bench_flag")
        )
        low_util_count = sum(1 for d in all_employees if (d.get("utilization_pct") or 0) < 75 and (d.get("utilization_pct") or 0) > 0 and not d.get("bench_flag"))
        avg_util = sum(d.get("utilization_pct") or 0 for d in all_employees if not d.get("bench_flag")) / max(1, total_hc - bench_count)
        avg_billable = sum(d.get("billable_utilization_pct") or 0 for d in all_employees if not d.get("bench_flag")) / max(1, total_hc - bench_count)

        # Top insights from M5
        insights = query_insights(category=None, source=None, run_id=None)
        top_insights = insights[:3]

        return {
            "latest_period": latest_period,
            "total_headcount": total_hc,
            "bench_count": bench_count,
            "burnout_risk_count": burnout_count,
            "shadow_bench_count": shadow_bench_count,
            "low_util_count": low_util_count,
            "avg_utilization_pct": round(avg_util, 1),
            "avg_billable_utilization_pct": round(avg_billable, 1),
            "billable_gap_pct": round(avg_util - avg_billable, 1),
            "top_insights": top_insights,
            "disclaimer": DISCLAIMER,
        }
    except Exception as e:
        logger.error(f"[API] /hr/executive-summary error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/insights", tags=["HR Executive"])
def get_insights(
    category: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    run_id: Optional[str] = Query(None),
):
    """
    Returns M5 improvement opportunities generated by LLM or rule-based engine.
    Used by the Morning Briefing tab in Executive Insights.
    """
    try:
        data = query_insights(category=category, source=source, run_id=run_id)
        return {"data": data, "count": len(data), "disclaimer": DISCLAIMER}
    except Exception as e:
        logger.error(f"[API] /insights error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/forecast/llm", tags=["Forecasting"])
def get_llm_forecast(
    dimension: Optional[str] = Query(None),
    dimension_value: Optional[str] = Query(None),
):
    """
    Returns LLM-enhanced forecasting narratives for high/medium risk groups.
    For groups without LLM enrichment, returns rule-based fallback narratives.
    Prioritizes LLM-enriched records first.
    """
    try:
        data = query_forecast(dimension=dimension, dimension_value=dimension_value)

        # Filter to HIGH/MEDIUM risk, excluding pure 'overall' if dimension-specific data exists
        risk_records = [d for d in data if d.get("risk_category") in ("HIGH", "MEDIUM")]

        # For records WITHOUT LLM narratives, generate rule-based fallbacks
        for rec in risk_records:
            if not rec.get("llm_enriched") or not rec.get("llm_narrative"):
                util = rec.get("projected_utilization_pct", 0) or 0
                risk = rec.get("risk_category", "MEDIUM")
                trend = rec.get("trend_direction", "Stable")
                dim_val = rec.get("dimension_value", "This group")

                if risk == "HIGH":
                    rec["llm_narrative"] = (
                        f"{dim_val} is projected at {util:.1f}% utilization — critically below the 75% target. "
                        f"The {trend.lower()} trend signals accelerating under-deployment risk that requires immediate leadership attention."
                    )
                    rec["llm_intervention"] = (
                        f"Initiate emergency allocation review for {dim_val}: identify open project slots, "
                        f"activate bench-to-project matching, and escalate to practice head within 48 hours."
                    )
                    rec["llm_urgency"] = "Immediate"
                else:
                    rec["llm_narrative"] = (
                        f"{dim_val} is tracking at {util:.1f}% utilization — below the 75% threshold with a {trend.lower()} trend. "
                        f"Without intervention, this group may transition to bench status in the next forecast period."
                    )
                    rec["llm_intervention"] = (
                        f"Schedule a pipeline review for {dim_val}: align upcoming project demand with current capacity "
                        f"and explore cross-practice staffing opportunities within the next sprint."
                    )
                    rec["llm_urgency"] = "Near-Term"

        # Sort: LLM-enriched first, then by risk level, then by utilization
        risk_order = {"HIGH": 0, "MEDIUM": 1}
        risk_records.sort(key=lambda x: (
            0 if x.get("llm_enriched") else 1,
            risk_order.get(x.get("risk_category", "MEDIUM"), 2),
            x.get("projected_utilization_pct", 100)
        ))

        # Deduplicate by dimension:dimension_value (keep worst period)
        seen = {}
        for rec in risk_records:
            key = f"{rec.get('dimension')}:{rec.get('dimension_value')}"
            if key not in seen or (rec.get("projected_utilization_pct") or 100) < (seen[key].get("projected_utilization_pct") or 100):
                seen[key] = rec
        deduped = list(seen.values())

        return {"data": deduped, "count": len(deduped), "disclaimer": DISCLAIMER}
    except Exception as e:
        logger.error(f"[API] /forecast/llm error: {e}")
        raise HTTPException(status_code=500, detail=str(e))




# ─────────────────────────────────────────────
# Formula Config Display
# ─────────────────────────────────────────────

@app.get("/formula-config", tags=["System"])
def get_formula_config():
    """
    Returns the loaded formula configuration (FC1 compliance).
    Evaluators can verify the utilization formula and parameters.
    """
    try:
        import yaml
        config_path = os.path.join(os.path.dirname(__file__), "formula_config.yaml")
        with open(config_path, "r") as f:
            config = yaml.safe_load(f)
        return {
            "formula_config": config,
            "config_path": config_path,
            "disclaimer": DISCLAIMER,
        }
    except Exception as e:
        logger.error(f"[API] /formula-config error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────
# Excel Export (Spec Section 7.1)
# ─────────────────────────────────────────────

@app.get("/export/xlsx", tags=["Export"])
def export_xlsx():
    """
    Spec Section 7.1: Generate UA_Analytics_YYYYMMDD.xlsx with sheets:
    - UA_Analytics (employee-level utilization)
    - UA_Forecast (M3/M4 projections)
    - UA_Insights (M5 improvement opportunities)
    """
    try:
        import pandas as pd
        from datetime import datetime
        from fastapi.responses import FileResponse
        import tempfile

        # Fetch all data
        analytics_data = query_utilization(dimension="employee", period=None, time_grain="1m", filters={})
        forecast_data = query_forecast(period=None, dimension=None)
        insights_data = query_insights()

        # Create DataFrames
        df_analytics = pd.DataFrame(analytics_data) if analytics_data else pd.DataFrame()
        
        # Add a Status column for easy analysis
        if not df_analytics.empty and "utilization_pct" in df_analytics.columns:
            def get_status(pct):
                if pd.isna(pct): return "Unknown"
                if pct < 75: return "Below Target (Red)"
                if pct >= 100: return "Overutilized (Amber)"
                return "On Target (Green)"
            
            # Insert Status as the second column for visibility
            df_analytics.insert(1, "Status", df_analytics["utilization_pct"].apply(get_status))

        df_forecast = pd.DataFrame(forecast_data) if forecast_data else pd.DataFrame()
        df_insights = pd.DataFrame(insights_data) if insights_data else pd.DataFrame()

        # Write to Excel
        timestamp = datetime.utcnow().strftime("%Y%m%d")
        filename = f"UA_Analytics_{timestamp}.xlsx"
        filepath = os.path.join(os.path.dirname(__file__), filename)

        with pd.ExcelWriter(filepath, engine="openpyxl") as writer:
            if not df_analytics.empty:
                # Reorder columns for better analysis
                cols = ["employee_id", "employee_name", "Status", "utilization_pct", "billable_utilization_pct", "grade", "rm", "ssl", "location_category", "bench_flag", "period"]
                cols = [c for c in cols if c in df_analytics.columns]
                df_analytics[cols].to_excel(writer, sheet_name="UA_Analytics", index=False)
                
                # Apply advanced formatting
                worksheet = writer.sheets["UA_Analytics"]
                from openpyxl.styles import PatternFill, Font, Alignment
                
                # Header styling
                header_fill = PatternFill(start_color="4F46E5", end_color="4F46E5", fill_type="solid")
                header_font = Font(color="FFFFFF", bold=True)
                for cell in worksheet[1]:
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center")

                # Find the Status column index (1-based)
                status_col_idx = cols.index("Status") + 1
                status_col_letter = worksheet.cell(row=1, column=status_col_idx).column_letter
                
                red_fill = PatternFill(start_color="FECACA", end_color="FECACA", fill_type="solid") # soft red
                green_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid") # soft green
                amber_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid") # soft amber
                
                from openpyxl.formatting.rule import CellIsRule
                worksheet.conditional_formatting.add(
                    f"{status_col_letter}2:{status_col_letter}{len(df_analytics)+1}",
                    CellIsRule(operator="equal", formula=['"Below Target (Red)"'], fill=red_fill)
                )
                worksheet.conditional_formatting.add(
                    f"{status_col_letter}2:{status_col_letter}{len(df_analytics)+1}",
                    CellIsRule(operator="equal", formula=['"On Target (Green)"'], fill=green_fill)
                )
                worksheet.conditional_formatting.add(
                    f"{status_col_letter}2:{status_col_letter}{len(df_analytics)+1}",
                    CellIsRule(operator="equal", formula=['"Overutilized (Amber)"'], fill=amber_fill)
                )

                # Auto-adjust column widths
                for col in worksheet.columns:
                    max_length = 0
                    column = col[0].column_letter
                    for cell in col:
                        try:
                            if len(str(cell.value)) > max_length:
                                max_length = len(str(cell.value))
                        except:
                            pass
                    worksheet.column_dimensions[column].width = max_length + 2
                
            if not df_forecast.empty:
                df_forecast.to_excel(writer, sheet_name="UA_Forecast", index=False)
            if not df_insights.empty:
                df_insights.to_excel(writer, sheet_name="UA_Insights", index=False)

        return FileResponse(
            filepath,
            filename=filename,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    except Exception as e:
        logger.error(f"[API] /export/xlsx error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────
# Run
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)

