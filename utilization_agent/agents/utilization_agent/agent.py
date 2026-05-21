"""
agent.py — LangGraph pipeline for the Utilization Agent.
Nodes: load_config → ingest_data → validate_data → calculate_metrics
       → calculate_forecasts → store_results → generate_insights
"""
from __future__ import annotations
import logging
import sys
import uuid
from typing import Any, Dict

from langgraph.graph import StateGraph, END

from agents.utilization_agent.schema import AgentState
from core.config_loader import load_config
from core.data_ingester import ingest_all
from core.validator import validate_all
from core.calculator import compute_m1, compute_m2
from core.forecaster import compute_m3_forecast, compute_m4_risk, detect_rolloffs, generate_llm_forecast_narrative
from core.insights import generate_improvement_opportunities
from db.store import (
    ensure_db, upsert_utilization_records,
    upsert_trend_records, log_audit_events
)

logger = logging.getLogger(__name__)


def node_load_config(state: AgentState) -> AgentState:
    """Load formula_config.yaml. Halts with a structured error if absent."""
    logger.info("[Agent] Node: load_config")
    try:
        config = load_config()
        state.config = config
        state.config_loaded = True
        state.formula_version = config.get("formula_version", "1.0")
        state.run_id = str(uuid.uuid4())[:12]
        logger.info(f"[Agent] Config loaded. Run ID: {state.run_id}")
    except SystemExit:
        raise
    except Exception as e:
        state.pipeline_error = f"Config load failed: {e}"
        logger.error(state.pipeline_error)
    return state


def node_ingest_data(state: AgentState) -> AgentState:
    """Read all three Excel source files (read-only)."""
    logger.info("[Agent] Node: ingest_data")
    if state.pipeline_error:
        return state

    try:
        df_ris, df_ts, df_utl = ingest_all(state.config)
        state.df_ris_records = df_ris.to_dict(orient="records")
        state.df_ts_records = df_ts.to_dict(orient="records")
        state.df_utl_records = df_utl.to_dict(orient="records")
        state.data_loaded = True
        logger.info(
            f"[Agent] Data loaded — RIS: {len(state.df_ris_records)} | "
            f"TS: {len(state.df_ts_records)} | "
            f"UTL: {len(state.df_utl_records)}"
        )
    except Exception as e:
        state.pipeline_error = f"Data ingestion failed: {e}"
        logger.error(state.pipeline_error)

    return state


def node_validate_data(state: AgentState) -> AgentState:
    """Run all validation rules. Log rejections to audit."""
    logger.info("[Agent] Node: validate_data")
    if state.pipeline_error or not state.data_loaded:
        return state

    import pandas as pd
    try:
        df_ts = pd.DataFrame(state.df_ts_records)
        df_utl = pd.DataFrame(state.df_utl_records)

        cleaned_ts, audit_events = validate_all(
            df_ts, df_utl, state.config, state.run_id
        )
        state.df_ts_records = cleaned_ts.to_dict(orient="records")
        state.validation_errors = audit_events
        state.rejected_row_count = len(audit_events)
        state.data_validated = True
        logger.info(
            f"[Agent] Validation complete. "
            f"Clean rows: {len(state.df_ts_records)} | "
            f"Audit events: {len(audit_events)}"
        )
    except Exception as e:
        state.pipeline_error = f"Validation failed: {e}"
        logger.error(state.pipeline_error)

    return state


def node_calculate_metrics(state: AgentState) -> AgentState:
    """Compute M1 (Historical Utilization) and M2 (Trend) metrics."""
    logger.info("[Agent] Node: calculate_metrics")
    if state.pipeline_error or not state.data_validated:
        return state

    import pandas as pd
    try:
        utilization_records = compute_m1(
            pd.DataFrame(state.df_ts_records),
            pd.DataFrame(state.df_ris_records),
            pd.DataFrame(state.df_utl_records),
            state.config,
            state.run_id,
            state.validation_errors
        )
        updated_util_records, trend_records = compute_m2(
            utilization_records, state.config
        )

        state.utilization_records = updated_util_records
        state.trend_records = trend_records
        state.metrics_computed = True
        logger.info(f"[Agent] Metrics computed. Utilization: {len(utilization_records)}, Trends: {len(trend_records)}")
    except Exception as e:
        state.pipeline_error = f"Metrics calculation failed: {e}"
        logger.error(state.pipeline_error)

    return state


def node_calculate_forecasts(state: AgentState) -> AgentState:
    """Compute M3 (Utilization Forecast) and M4 (Underutilization Risk)."""
    logger.info("[Agent] Node: calculate_forecasts (M3 + M4)")
    if state.pipeline_error or not state.metrics_computed:
        return state

    try:
        forecast_records = compute_m3_forecast(
            state.utilization_records,
            state.config,
            ris_records=state.df_ris_records,
        )

        forecast_records = compute_m4_risk(
            state.utilization_records,
            state.config,
            forecast_records,
            ris_records=state.df_ris_records,
        )

        rolloff_records = detect_rolloffs(
            state.df_ris_records, state.config
        )

        try:
            forecast_records = generate_llm_forecast_narrative(
                forecast_records, state.config, run_id=state.run_id
            )
            logger.info("[Agent] LLM forecast narratives applied.")
        except Exception as llm_err:
            logger.warning(f"[Agent] LLM forecast narrative skipped: {llm_err}")

        state.forecast_records = forecast_records
        state.rolloff_records = rolloff_records

        # Persist forecasts after LLM enrichment so narratives are stored
        try:
            from db.store import upsert_forecast_records
            ensure_db()
            written = upsert_forecast_records(forecast_records)
            logger.info(f"[Agent] Forecast records persisted: {written}")
        except Exception as db_err:
            logger.warning(f"[Agent] Forecast DB write failed (non-fatal): {db_err}")

        logger.info(
            f"[Agent] Forecasts computed: {len(forecast_records)} records, "
            f"{len(rolloff_records)} roll-off alerts."
        )
    except Exception as e:
        logger.warning(f"[Agent] Forecasting failed (non-fatal): {e}", exc_info=True)

    return state


def node_store_results(state: AgentState) -> AgentState:
    """Write computed metrics to the database."""
    logger.info("[Agent] Node: store_results")
    if state.pipeline_error or not state.metrics_computed:
        return state

    try:
        from db.store import upsert_forecast_records
        ensure_db()
        written = upsert_utilization_records(state.utilization_records)
        trend_written = upsert_trend_records(state.trend_records)
        forecast_written = len(state.forecast_records or [])
        audit_written = log_audit_events(state.validation_errors)

        state.records_written = written
        state.audit_events_written = audit_written
        state.db_stored = True
        state.pipeline_complete = True

        logger.info(
            f"[Agent] DB write complete — "
            f"Utilization: {written} | Trends: {trend_written} | "
            f"Forecasts: {forecast_written} | Audit: {audit_written}"
        )
    except Exception as e:
        state.pipeline_error = f"DB write failed: {e}"
        logger.error(state.pipeline_error, exc_info=True)

    return state


def node_generate_insights(state: AgentState) -> AgentState:
    """M5: Generate LLM improvement opportunities (anonymised, group-level only)."""
    logger.info("[Agent] Node: generate_insights (M5)")
    if state.pipeline_error or not state.metrics_computed:
        return state

    try:
        from db.store import upsert_insight_records

        opportunities = generate_improvement_opportunities(
            state.utilization_records,
            state.config,
            forecast_records=state.forecast_records,
            run_id=state.run_id,
        )
        state.improvement_opportunities = opportunities
        state.llm_insights_generated = True
        logger.info(f"[Agent] M5 insights generated: {len(opportunities)}")

        if opportunities:
            try:
                ensure_db()
                insight_count = upsert_insight_records(opportunities)
                logger.info(f"[Agent] M5 insights persisted: {insight_count}")
            except Exception as db_err:
                logger.warning(f"[Agent] M5 insight persistence failed: {db_err}")
    except Exception as e:
        logger.warning(f"[Agent] M5 insights failed (non-fatal): {e}", exc_info=True)

    return state


def should_continue(state: AgentState) -> str:
    """Route to END if pipeline error, otherwise continue."""
    if state.pipeline_error:
        logger.error(f"[Agent] Pipeline halted: {state.pipeline_error}")
        return END
    return "continue"


def build_agent() -> StateGraph:
    """Construct and compile the LangGraph pipeline."""
    graph = StateGraph(AgentState)

    graph.add_node("load_config", node_load_config)
    graph.add_node("ingest_data", node_ingest_data)
    graph.add_node("validate_data", node_validate_data)
    graph.add_node("calculate_metrics", node_calculate_metrics)
    graph.add_node("calculate_forecasts", node_calculate_forecasts)
    graph.add_node("store_results", node_store_results)
    graph.add_node("generate_insights", node_generate_insights)

    graph.set_entry_point("load_config")
    graph.add_edge("load_config", "ingest_data")
    graph.add_edge("ingest_data", "validate_data")
    graph.add_edge("validate_data", "calculate_metrics")
    graph.add_edge("calculate_metrics", "calculate_forecasts")
    graph.add_edge("calculate_forecasts", "store_results")
    graph.add_edge("store_results", "generate_insights")
    graph.add_edge("generate_insights", END)

    return graph.compile()


def run_pipeline(config_path: str = None) -> Dict[str, Any]:
    """Entry point: run the full utilization pipeline. Returns final state as dict."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info("=" * 60)
    logger.info("Utilization Agent — Pipeline Starting")
    logger.info("=" * 60)

    agent = build_agent()
    initial_state = AgentState()
    final_state = agent.invoke(initial_state)

    if isinstance(final_state, dict):
        status = "COMPLETE" if final_state.get("pipeline_complete") else "FAILED"
        error = final_state.get("pipeline_error")
    else:
        status = "COMPLETE" if final_state.pipeline_complete else "FAILED"
        error = final_state.pipeline_error

    logger.info(f"Pipeline status: {status}")
    if error:
        logger.error(f"Error: {error}")

    return final_state if isinstance(final_state, dict) else final_state.dict()


if __name__ == "__main__":
    result = run_pipeline()
    import json
    print(json.dumps({
        "status": "COMPLETE" if result.get("pipeline_complete") else "FAILED",
        "records_written": result.get("records_written", 0),
        "audit_events": result.get("audit_events_written", 0),
        "error": result.get("pipeline_error"),
    }, indent=2))
