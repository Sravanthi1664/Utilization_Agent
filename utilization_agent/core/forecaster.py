"""
forecaster.py — M3 (Utilization Forecast) and M4 (Underutilization Risk Engine).
All forecast values are clearly labelled as Projected/Estimated.
"""
from __future__ import annotations
import logging
from typing import Any, Dict, List, Optional
import pandas as pd
from datetime import datetime
from dateutil.relativedelta import relativedelta
import numpy as np

logger = logging.getLogger(__name__)

FORECAST_DISCLAIMER = "PROJECTED — Not actuals. Based on trend extrapolation from submitted timesheet data."


# M3 — Utilization Forecast

def compute_m3_forecast(
    utilization_records: List[Dict],
    config: Dict[str, Any],
    ris_records: Optional[List[Dict]] = None,
) -> List[Dict]:
    """
    M3 — Utilization Forecast.
    Projects utilization % for future periods using linear trend extrapolation
    with confidence-weighted scoring and allocation proxy integration.
    FC3: All outputs labelled as Projected/Estimated.

    Enhancements (Phase 2):
    - Confidence scoring: min(history_periods / threshold, 1.0) with labels
    - Allocation proxy: blends RIS % Allocation with trend line
    - Trend direction injection per forecast group
    - Period horizons: 30, 60, 90 days (1, 2, 3 months)
    """
    logger.info("[Forecaster M3] Computing utilization forecasts.")

    if not utilization_records:
        return []

    df = pd.DataFrame(utilization_records)
    forecast_periods = config.get("forecast_periods", 3)
    forecast_method = config.get("forecast_method", "Linear Extrapolation")
    confidence_thresh = config.get("confidence_threshold_periods", 3)
    under_thresh = config.get("underutilization_pct", 75)
    run_date = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    # Build allocation proxy from RIS records if available
    allocation_map = _build_allocation_map(ris_records) if ris_records else {}

    # Dimensions to forecast
    dimensions = {
        "overall": None,
        "rm": "rm",
        "ssl": "ssl",
        "location": "location_category",
        "project": "project_name",
    }

    forecast_results = []

    # Get latest period in history
    valid_periods = [p for p in df["period"].dropna().unique() if str(p) != "NaT"]
    periods_sorted = sorted(valid_periods)
    if not periods_sorted:
        return []
    latest_history_period = periods_sorted[-1]

    for dim_key, dim_col in dimensions.items():
        if dim_key == "overall":
            groups = [("overall", df)]
        else:
            if dim_col not in df.columns:
                continue
            groups = [(val, df[df[dim_col] == val]) for val in df[dim_col].dropna().unique()]

        for dim_val, group_df in groups:
            # Aggregate utilization by period for this group
            agg = group_df.groupby("period")["utilization_pct"].mean().sort_index()
            history_periods = agg.index.tolist()
            history_values = agg.values.tolist()

            if len(history_periods) < 2:
                continue  # Need at least 2 periods for trend

            # Linear trend extrapolation using numpy.polyfit
            x = np.arange(len(history_values))
            y = np.array(history_values, dtype=float)

            # Drop NaNs or skip if not enough valid data
            valid_mask = ~np.isnan(y)
            if np.sum(valid_mask) < 2:
                continue

            slope, intercept = np.polyfit(x[valid_mask], y[valid_mask], 1)
            last_val = history_values[-1]
            if np.isnan(last_val):
                last_val = float(y[valid_mask][-1])

            # Confidence score: proportional to history length, maxed at 1.0
            confidence = min(len(history_periods) / confidence_thresh, 1.0)
            confidence_label = _confidence_label(confidence)

            # Trend direction from slope
            stable_band = config.get("trend_stable_band_pct", 2.0)
            if slope > stable_band:
                trend_dir = "Improving"
            elif slope < -stable_band:
                trend_dir = "Declining"
            else:
                trend_dir = "Stable"

            # Compute average allocation for this dimension group (allocation proxy)
            avg_alloc = _get_avg_allocation(group_df, allocation_map, dim_key, dim_val)

            # Generate future periods
            try:
                base_dt = datetime.strptime(str(latest_history_period), "%Y-%m")
            except Exception:
                continue

            for i in range(1, forecast_periods + 1):
                fut_dt = base_dt + relativedelta(months=i)
                fut_period = fut_dt.strftime("%Y-%m")

                # Base projection from trend
                trend_projected = last_val + (slope * i)

                # Allocation proxy blend: if allocation data exists,
                # weight 70% trend + 30% allocation proxy
                if avg_alloc is not None and avg_alloc > 0:
                    alloc_projected = avg_alloc  # allocation % as utilization proxy
                    projected_val = round(
                        min(max(0.7 * trend_projected + 0.3 * alloc_projected, 0), 100), 2
                    )
                else:
                    projected_val = round(min(max(trend_projected, 0), 100), 2)

                forecast_results.append({
                    "period": fut_period,
                    "dimension": dim_key,
                    "dimension_value": str(dim_val),
                    "projected_utilization_pct": projected_val,
                    "confidence_score": round(confidence, 2),
                    "confidence_label": confidence_label,
                    "basis_history_periods": len(history_periods),
                    "forecast_method": forecast_method,
                    "avg_allocation_pct": round(avg_alloc, 2) if avg_alloc is not None else None,
                    "trend_direction": trend_dir,
                    "run_date": run_date,
                    "label": FORECAST_DISCLAIMER,
                    "is_projected": True,
                })

    logger.info(f"[Forecaster M3] Generated {len(forecast_results)} projected records.")
    return forecast_results


# M4 — Underutilization Risk Engine

def compute_m4_risk(
    utilization_records: List[Dict],
    config: Dict[str, Any],
    forecast_records: List[Dict],
    ris_records: Optional[List[Dict]] = None,
) -> List[Dict]:
    """
    M4 — Underutilization Risk Engine.
    Computes:
    - projected_utilization_risk: projected_pct < 75% for any future period
    - upcoming_rolloff_flag: Resource End Date within 30/60/90 days AND no Future Allocation
    - likely_bench_transition_flag: projected util = 0% or bench status
    - bench_aging: from RIS Bench Aging field
    - risk_category: HIGH / MEDIUM / LOW / NONE
    - rolloff_headcount: count of employees rolling off in this group

    Also merges capacity projections (bench headcount, capacity hours) via
    linear extrapolation.
    """
    logger.info("[Forecaster M4] Computing risk flags and capacity projections.")

    if not utilization_records or not forecast_records:
        return forecast_records

    df = pd.DataFrame(utilization_records)
    under_thresh = config.get("underutilization_pct", 75)
    run_date = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    # Build roll-off data from RIS
    rolloff_map = _build_rolloff_map(ris_records) if ris_records else {}

    # ─── Capacity projections (bench headcount + capacity hours) ──────

    dimensions = {
        "overall": None,
        "rm": "rm",
        "ssl": "ssl",
        "location": "location_category",
        "project": "project_name",
    }

    for dim_key, dim_col in dimensions.items():
        if dim_key == "overall":
            groups = [("overall", df)]
        else:
            if dim_col not in df.columns:
                continue
            groups = [(val, df[df[dim_col] == val]) for val in df[dim_col].dropna().unique()]

        for dim_val, group_df in groups:
            # Aggregate bench count and capacity by period
            agg = group_df.groupby("period").agg({
                "bench_flag": "sum",
                "available_capacity_hours": "sum",
            }).sort_index()

            history_periods = agg.index.tolist()
            if len(history_periods) < 2:
                continue

            bench_vals = agg["bench_flag"].values.astype(float)
            cap_vals = agg["available_capacity_hours"].values.astype(float)

            # Extrapolate bench trend
            x = np.arange(len(history_periods))

            valid_bench = ~np.isnan(bench_vals)
            if np.sum(valid_bench) < 2:
                bench_slope = 0.0
            else:
                bench_slope, _ = np.polyfit(x[valid_bench], bench_vals[valid_bench], 1)
            last_bench = float(bench_vals[-1]) if not np.isnan(bench_vals[-1]) else 0.0

            # Extrapolate capacity trend
            valid_cap = ~np.isnan(cap_vals)
            if np.sum(valid_cap) < 2:
                cap_slope = 0.0
            else:
                cap_slope, _ = np.polyfit(x[valid_cap], cap_vals[valid_cap], 1)
            last_cap = float(cap_vals[-1]) if not np.isnan(cap_vals[-1]) else 0.0

            # Count rolloff headcount for this dimension group
            rolloff_count = _count_rolloffs_in_group(
                group_df, rolloff_map, dim_key, dim_val
            )

            # Inject projections into matching forecast records
            matching_records = [
                r for r in forecast_records
                if r["dimension"] == dim_key and r["dimension_value"] == str(dim_val)
            ]
            matching_records.sort(key=lambda r: r["period"])

            for i, rec in enumerate(matching_records, start=1):
                proj_bench = max(0.0, round(last_bench + (bench_slope * i), 2))
                proj_cap = max(0.0, round(last_cap + (cap_slope * i), 2))

                rec["projected_bench_headcount"] = proj_bench
                rec["projected_available_capacity_hours"] = proj_cap

                # ── M4 Risk Flags ────────────────────────────────────
                projected_pct = rec.get("projected_utilization_pct", 0)

                # Risk flag 1: Projected utilization below threshold
                rec["projected_utilization_risk"] = bool(
                    projected_pct is not None and projected_pct < under_thresh
                )

                # Risk flag 2: Upcoming roll-off
                rec["upcoming_rolloff_flag"] = rolloff_count > 0
                rec["rolloff_headcount"] = rolloff_count

                # Risk flag 3: Likely bench transition
                rec["likely_bench_transition_flag"] = bool(
                    (projected_pct is not None and projected_pct <= 0)
                    or proj_bench > (last_bench * 1.2 if last_bench > 0 else 0)
                )

                # Risk category assignment
                rec["risk_category"] = _compute_risk_category(
                    projected_pct, under_thresh, rolloff_count,
                    rec["likely_bench_transition_flag"]
                )

    logger.info(
        f"[Forecaster M4] Risk flags and capacity projections applied to "
        f"{len(forecast_records)} forecast records."
    )
    return forecast_records


# Roll-off Detection

def detect_rolloffs(
    ris_records: List[Dict],
    config: Dict[str, Any],
) -> List[Dict]:
    """
    Detect employees with Resource End Date / Project End Date within
    30/60/90 days AND no Future Allocation.
    Returns a list of roll-off risk records.
    """
    logger.info("[Forecaster] Detecting upcoming roll-offs from RIS data.")

    if not ris_records:
        return []

    df = pd.DataFrame(ris_records)
    now = datetime.utcnow()
    run_date = now.strftime("%Y-%m-%d %H:%M:%S")

    rolloff_results = []

    # Possible end-date columns (from RIS)
    end_date_cols = ["lwd", "resource_end_date", "project_end_date", "release_week"]

    for _, row in df.iterrows():
        end_date = None
        end_date_source = None

        # Try to find the earliest relevant end date
        for col in end_date_cols:
            val = row.get(col)
            if val and str(val).strip() not in ("", "nan", "NaT", "None"):
                try:
                    parsed = pd.to_datetime(val, errors="coerce")
                    if parsed and not pd.isna(parsed):
                        if end_date is None or parsed < end_date:
                            end_date = parsed
                            end_date_source = col
                except Exception:
                    continue

        if end_date is None:
            continue

        # Calculate days until end date
        days_until = (end_date - now).days

        if days_until < 0 or days_until > 90:
            continue  # Already ended or too far out

        # Check for future allocation
        has_future_alloc = False
        future_alloc = row.get("future_allocation")
        if future_alloc and str(future_alloc).strip().lower() not in (
            "", "nan", "none", "0", "no", "n"
        ):
            has_future_alloc = True

        # Determine horizon bucket
        if days_until <= 30:
            horizon = "30_days"
        elif days_until <= 60:
            horizon = "60_days"
        else:
            horizon = "90_days"

        # Bench status
        bench_flag = str(row.get("bench_flag", "")).lower() in ("true", "1", "yes")

        rolloff_results.append({
            "employee_id": str(row.get("employee_id", "")),
            "employee_name": str(row.get("employee_name", row.get("employee_name_raw", ""))),
            "rm": str(row.get("rm", "")),
            "ssl": str(row.get("resource_based_ssl", row.get("ssl", ""))),
            "grade": str(row.get("grade", "")),
            "project_name": str(row.get("project_name", "")),
            "project_id": str(row.get("project_id", "")),
            "end_date": end_date.strftime("%Y-%m-%d"),
            "end_date_source": end_date_source,
            "days_until_rolloff": days_until,
            "horizon": horizon,
            "has_future_allocation": has_future_alloc,
            "bench_flag": bench_flag,
            "bench_aging": str(row.get("bench_aging", "")),
            "allocation_pct": _safe_float(row.get("allocation_pct", row.get("total_allocation_pct"))),
            "risk_flag": not has_future_alloc,  # True if no future allocation
            "run_date": run_date,
            "label": FORECAST_DISCLAIMER,
        })

    logger.info(f"[Forecaster] Detected {len(rolloff_results)} upcoming roll-offs.")
    return rolloff_results


# LLM Forecast Intelligence (M3 Enhancement)

def generate_llm_forecast_narrative(
    forecast_records: List[Dict],
    config: Dict[str, Any],
    run_id: str = "",
) -> List[Dict]:
    """
    LLM-enhanced forecast intelligence.

    Takes the M3/M4 numeric projections and generates:
    - Plain-language risk narrative per high/medium-risk group
    - Recommended intervention for each flagged group
    - Confidence-weighted summary

    TC3: Only aggregated, anonymised group-level data is sent to the LLM.
    Falls back gracefully if LLM is unavailable.
    """
    import os
    logger.info("[Forecaster LLM] Generating LLM forecast narratives.")

    # Collect API key (same priority as insights.py)
    api_key = (
        os.environ.get("OPENROUTER_API_KEY")
        or os.environ.get("GROQ_API_KEY")
        or os.environ.get("OPENAI_API_KEY", "")
    )
    if not api_key:
        logger.warning("[Forecaster LLM] No API key — skipping LLM forecast narratives.")
        return forecast_records

    try:
        from langchain_openai import ChatOpenAI
        from langchain_core.messages import HumanMessage, SystemMessage
    except ImportError:
        logger.warning("[Forecaster LLM] langchain_openai not available — skipping.")
        return forecast_records

    # Filter to HIGH/MEDIUM risk, non-overall groups only (TC3: no PII)
    at_risk = [
        r for r in forecast_records
        if r.get("risk_category") in ("HIGH", "MEDIUM")
        and r.get("dimension", "overall") != "overall"
    ]
    if not at_risk:
        logger.info("[Forecaster LLM] No at-risk groups to narrate.")
        return forecast_records

    # Aggregate to one entry per unique dimension_value (take worst period)
    from collections import defaultdict
    group_worst: Dict[str, Dict] = {}
    for r in at_risk:
        key = f"{r.get('dimension')}:{r.get('dimension_value')}"
        existing = group_worst.get(key)
        if existing is None or r.get("projected_utilization_pct", 100) < existing.get("projected_utilization_pct", 100):
            group_worst[key] = r

    # Build anonymised prompt (TC3: no individual names)
    lines = [
        "You are a workforce analytics AI. Analyse the following projected utilisation data",
        "for organisational groups and provide concise risk narratives and interventions.",
        "Each entry shows: Group | Dimension | Projected Util % | Risk | Trend | Rolloffs | Confidence",
        "",
    ]
    for key, r in list(group_worst.items())[:20]:  # Cap at 20 groups
        rolloff = f"Rolloffs: {r.get('rolloff_headcount', 0)}" if r.get('upcoming_rolloff_flag') else "No rolloffs"
        lines.append(
            f"- {r.get('dimension_value')} ({r.get('dimension')}): "
            f"Projected {r.get('projected_utilization_pct', 0):.1f}% | "
            f"Risk: {r.get('risk_category')} | Trend: {r.get('trend_direction')} | "
            f"{rolloff} | Confidence: {r.get('confidence_label', 'N/A')}"
        )

    lines += [
        "",
        "For each group, respond with a JSON array. Each item must have:",
        '  "group_key": "<dimension>:<dimension_value>"',
        '  "narrative": "2-sentence risk explanation for this group"',
        '  "intervention": "Specific 1-sentence recommended action"',
        '  "urgency": "Immediate | Near-Term | Monitor"',
        "",
        "Only include groups from the list above. Return ONLY the JSON array.",
    ]
    prompt = "\n".join(lines)

    # Provider config
    if os.environ.get("OPENROUTER_API_KEY"):
        base_url = os.environ.get("OPENAI_BASE_URL", "https://openrouter.ai/api/v1")
        model = os.environ.get("LLM_MODEL", "openai/gpt-4o-mini")
    elif os.environ.get("GROQ_API_KEY"):
        base_url = os.environ.get("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")
        model = os.environ.get("LLM_MODEL", "llama-3.1-70b-versatile")
    else:
        base_url = os.environ.get("OPENAI_BASE_URL")
        model = os.environ.get("LLM_MODEL", "gpt-4o-mini")

    try:
        llm = ChatOpenAI(
            model=model,
            api_key=api_key,
            base_url=base_url,
            max_tokens=config.get("llm_max_tokens", 1500),
        )
        response = llm.invoke([
            SystemMessage(content=(
                "You are a workforce analytics expert. "
                "You provide concise, factual risk analysis for resource management. "
                "All data is anonymised group-level metrics — no individual PII."
            )),
            HumanMessage(content=prompt),
        ])

        # Parse LLM response
        import json, re
        raw = response.content
        match = re.search(r"\[.*\]", raw, re.DOTALL)
        if match:
            narratives = json.loads(match.group(0))
            # Build lookup: group_key -> narrative data
            narrative_map = {
                item.get("group_key", ""): item for item in narratives
            }

            # Enrich ALL at-risk forecast records with LLM narrative
            enriched_count = 0
            for rec in forecast_records:
                if rec.get("risk_category") not in ("HIGH", "MEDIUM"):
                    continue
                key = f"{rec.get('dimension')}:{rec.get('dimension_value')}"
                narr = narrative_map.get(key)
                if narr:
                    rec["llm_narrative"] = narr.get("narrative", "")
                    rec["llm_intervention"] = narr.get("intervention", "")
                    rec["llm_urgency"] = narr.get("urgency", "Monitor")
                    rec["llm_enriched"] = True
                    enriched_count += 1

            logger.info(
                f"[Forecaster LLM] Enriched {enriched_count} forecast records with LLM narratives."
            )
    except Exception as e:
        logger.error(f"[Forecaster LLM] LLM narrative failed: {e}")
        # Non-fatal — return records without narrative

    return forecast_records


# Helpers

def _confidence_label(score: float) -> str:
    """Map confidence score to High/Medium/Low label."""
    if score >= 0.8:
        return "High"
    elif score >= 0.5:
        return "Medium"
    return "Low"


def _compute_risk_category(
    projected_pct: float,
    under_thresh: float,
    rolloff_count: int,
    bench_transition: bool,
) -> str:
    """
    Compute composite risk category:
    HIGH   = projected < 50% OR rolloff + no allocation OR bench transition
    MEDIUM = projected 50%-75% OR rolloffs upcoming
    LOW    = projected 75%-85%
    NONE   = projected >= 85%
    """
    if projected_pct is None:
        return "MEDIUM"

    if projected_pct < 50 or bench_transition:
        return "HIGH"
    if projected_pct < under_thresh or rolloff_count > 0:
        return "MEDIUM"
    if projected_pct < 85:
        return "LOW"
    return "NONE"


def _build_allocation_map(ris_records: Optional[List[Dict]]) -> Dict:
    """
    Build a map of dimension -> dimension_value -> avg allocation %
    from RIS records for allocation proxy integration.
    """
    if not ris_records:
        return {}

    df = pd.DataFrame(ris_records)
    result = {}

    # Parse allocation to numeric
    for col in ["allocation_pct", "total_allocation_pct"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    alloc_col = "allocation_pct" if "allocation_pct" in df.columns else "total_allocation_pct"
    if alloc_col not in df.columns:
        return {}

    dim_cols = {
        "rm": "rm",
        "ssl": "resource_based_ssl",
        "location": "location_category",
        "project": "project_name",
    }

    for dim_key, dim_col in dim_cols.items():
        if dim_col not in df.columns:
            continue
        grp = df.groupby(dim_col)[alloc_col].mean()
        for val, avg in grp.items():
            if not pd.isna(avg):
                result[(dim_key, str(val))] = float(avg)

    # Overall average
    overall = df[alloc_col].mean()
    if not pd.isna(overall):
        result[("overall", "overall")] = float(overall)

    return result


def _get_avg_allocation(
    group_df: pd.DataFrame,
    allocation_map: Dict,
    dim_key: str,
    dim_val: Any,
) -> Optional[float]:
    """Get average allocation % for a dimension group."""
    key = (dim_key, str(dim_val))
    if key in allocation_map:
        return allocation_map[key]

    # Fallback: compute from the group's records if allocation_pct exists
    if "allocation_pct" in group_df.columns:
        avg = pd.to_numeric(group_df["allocation_pct"], errors="coerce").mean()
        if not pd.isna(avg):
            return float(avg)
    return None


def _build_rolloff_map(ris_records: Optional[List[Dict]]) -> Dict:
    """
    Build a map of employee_id -> rolloff info from RIS for quick lookup.
    """
    if not ris_records:
        return {}

    result = {}
    now = datetime.utcnow()

    for rec in ris_records:
        emp_id = str(rec.get("employee_id", ""))
        end_date = None

        for col in ["lwd", "resource_end_date", "project_end_date", "release_week"]:
            val = rec.get(col)
            if val and str(val).strip() not in ("", "nan", "NaT", "None"):
                try:
                    parsed = pd.to_datetime(val, errors="coerce")
                    if parsed and not pd.isna(parsed):
                        if end_date is None or parsed < end_date:
                            end_date = parsed
                except Exception:
                    continue

        if end_date is not None:
            days_until = (end_date - now).days
            if 0 <= days_until <= 90:
                # Check future allocation
                future_alloc = rec.get("future_allocation")
                has_future = bool(
                    future_alloc and str(future_alloc).strip().lower()
                    not in ("", "nan", "none", "0", "no", "n")
                )
                result[emp_id] = {
                    "end_date": end_date,
                    "days_until": days_until,
                    "has_future_allocation": has_future,
                    "rm": rec.get("rm"),
                    "ssl": rec.get("resource_based_ssl", rec.get("ssl")),
                    "project": rec.get("project_name"),
                }

    return result


def _count_rolloffs_in_group(
    group_df: pd.DataFrame,
    rolloff_map: Dict,
    dim_key: str,
    dim_val: Any,
) -> int:
    """Count how many employees in this group have upcoming roll-offs."""
    if not rolloff_map:
        return 0

    count = 0
    for emp_id in group_df["employee_id"].unique():
        emp_id_str = str(emp_id)
        if emp_id_str in rolloff_map:
            rolloff = rolloff_map[emp_id_str]
            # Only count if no future allocation (true risk)
            if not rolloff.get("has_future_allocation", False):
                count += 1
    return count


def _safe_float(val) -> Optional[float]:
    """Safely convert to float."""
    try:
        f = float(val)
        return f if not np.isnan(f) else None
    except (TypeError, ValueError):
        return None
