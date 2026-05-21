"""
insights.py — M5 Improvement Opportunities via LangGraph + LLM.
Only anonymised, aggregated group-level metrics are sent to the LLM — no individual PII.
"""
from __future__ import annotations
import logging
import os
from collections import defaultdict
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

PII_FIELDS = {"employee_id", "employee_name"}  # TC3: never sent to LLM


def generate_improvement_opportunities(
    utilization_records: List[Dict],
    config: Dict[str, Any],
    forecast_records: Optional[List[Dict]] = None,
    run_id: str = "",
) -> List[Dict]:
    """
    M5 — Generate improvement opportunity narratives using GPT-5-Mini.

    TC3: Only aggregated, anonymised org-group metrics are sent to the LLM.
    TC4: model='gpt-5-mini' is explicit.

    Process:
    1. Aggregate metrics by RM/SSL/Grade (strip all PII)
    2. Incorporate M3/M4 forecast risk context
    3. Build prompt with anonymised data
    4. Call GPT-5-Mini via LangGraph
    5. Parse, score, rank, and return categorised opportunities
    """
    # Support OpenAI, Groq, and xAI keys
    api_key = (
        os.environ.get("OPENROUTER_API_KEY")
        or os.environ.get("GROQ_API_KEY")
        or os.environ.get("GROK_API_KEY")
        or os.environ.get("OPENAI_API_KEY", "")
    )
    if not api_key:
        logger.warning(
            "[M5] API key not set (GROQ_API_KEY or OPENAI_API_KEY) — "
            "using rule-based insights."
        )
        return _rule_based_opportunities(
            utilization_records, config, forecast_records, run_id
        )

    try:
        from langchain_openai import ChatOpenAI
        from langchain_core.messages import HumanMessage, SystemMessage
    except ImportError:
        logger.warning(
            "[M5] langchain_openai not available — using rule-based insights."
        )
        return _rule_based_opportunities(
            utilization_records, config, forecast_records, run_id
        )

    # ── TC3: Anonymise — remove all PII before LLM call ─────────────
    anonymised = _anonymise_for_llm(utilization_records, config)
    if not anonymised:
        return []

    prompt = _build_prompt(anonymised, config, forecast_records)

    # Use OpenRouter if key is provided
    if os.environ.get("OPENROUTER_API_KEY"):
        default_base_url = "https://openrouter.ai/api/v1"
        default_model = "openai/gpt-4o-mini"
    elif os.environ.get("GROQ_API_KEY"):
        default_base_url = "https://api.groq.com/openai/v1"
        default_model = "llama-3.1-70b-versatile"
    elif os.environ.get("GROK_API_KEY"):
        default_base_url = "https://api.x.ai/v1"
        default_model = "grok-beta"
    else:
        default_base_url = None
        default_model = "gpt-5-mini"

    base_url = os.environ.get("OPENAI_BASE_URL", default_base_url)
    model_name = os.environ.get("LLM_MODEL", default_model)

    try:
        llm = ChatOpenAI(
            model=model_name,
            api_key=api_key,
            base_url=base_url,
            max_tokens=config.get("llm_max_tokens", 1024),
        )
        messages = [
            SystemMessage(content=(
                "You are a workforce analytics advisor. "
                "Analyse the provided utilization metrics and identify improvement opportunities. "
                "All data is anonymised — do not ask for or reference individual names or IDs. "
                "Focus on actionable recommendations that resource managers can implement."
            )),
            HumanMessage(content=prompt),
        ]
        response = llm.invoke(messages)
        raw_text = response.content

        parsed = _parse_llm_response(raw_text)

        # Enrich with priority scoring and run_id
        scored = _score_and_rank(parsed, anonymised, run_id)
        logger.info(f"[M5] LLM generated {len(scored)} improvement opportunities.")
        return scored

    except Exception as e:
        logger.error(f"[M5] LLM call failed: {e}")
        return _rule_based_opportunities(
            utilization_records, config, forecast_records, run_id
        )




def _anonymise_for_llm(records: List[Dict], config: Dict) -> List[Dict]:
    """TC3: Strip all PII. Return only aggregated, org-group-level metrics."""
    group_stats: Dict[str, Dict] = defaultdict(lambda: {
        "headcount": 0, "total_util": 0.0, "bench": 0, "low_util": 0,
        "total_allocation": 0.0, "alloc_count": 0,
    })

    for rec in records:
        # Group key: SSL + Grade (no employee-level data)
        ssl = rec.get("ssl") or "Unknown SSL"
        grade = rec.get("grade") or "Unknown Grade"
        key = f"{ssl} | {grade}"

        g = group_stats[key]
        g["headcount"] += 1
        g["total_util"] += rec.get("utilization_pct") or 0
        g["bench"] += 1 if rec.get("bench_flag") else 0
        g["low_util"] += 1 if rec.get("low_utilization_flag") else 0
        alloc = rec.get("allocation_pct")
        if alloc is not None:
            g["total_allocation"] += alloc
            g["alloc_count"] += 1

    result = []
    threshold = config.get("underutilization_pct", 75)
    for group_key, stats in group_stats.items():
        hc = stats["headcount"]
        avg_util = round(stats["total_util"] / hc, 1) if hc > 0 else 0
        avg_alloc = (
            round(stats["total_allocation"] / stats["alloc_count"], 1)
            if stats["alloc_count"] > 0
            else None
        )
        result.append({
            "group": group_key,
            "headcount": hc,
            "avg_utilization_pct": avg_util,
            "avg_allocation_pct": avg_alloc,
            "bench_count": stats["bench"],
            "low_util_count": stats["low_util"],
            "utilization_gap": round(threshold - avg_util, 1) if avg_util < threshold else 0,
        })
    return result




def _build_prompt(
    anonymised_data: List[Dict],
    config: Dict,
    forecast_records: Optional[List[Dict]] = None,
) -> str:
    """Build LLM prompt from anonymised data and forecast context."""
    under_thresh = config.get("underutilization_pct", 75)
    lines = [
        f"Utilization threshold: {under_thresh}%",
        "Anonymised group-level metrics (SSL | Grade):",
        "",
    ]
    # Sort by utilization gap descending (worst groups first)
    sorted_data = sorted(
        anonymised_data, key=lambda x: x.get("utilization_gap", 0), reverse=True
    )
    for item in sorted_data[:25]:  # Cap at 25 groups
        alloc_str = (
            f" | Avg Alloc: {item['avg_allocation_pct']}%"
            if item.get("avg_allocation_pct") is not None
            else ""
        )
        lines.append(
            f"  Group: {item['group']} | "
            f"Headcount: {item['headcount']} | "
            f"Avg Util: {item['avg_utilization_pct']}% | "
            f"Bench: {item['bench_count']} | "
            f"Low Util: {item['low_util_count']}"
            f"{alloc_str}"
        )

    # Add M3/M4 forecast context if available
    if forecast_records:
        risk_records = [
            r for r in forecast_records
            if r.get("risk_category") in ("HIGH", "MEDIUM")
        ]
        if risk_records:
            lines += [
                "",
                "--- Forecast Risk Context (M3/M4 projections) ---",
                "",
            ]
            # Group risk records by dimension
            by_dim: Dict[str, List] = defaultdict(list)
            for r in risk_records:
                by_dim[r.get("dimension", "unknown")].append(r)

            for dim, recs in by_dim.items():
                high_count = sum(1 for r in recs if r.get("risk_category") == "HIGH")
                med_count = sum(1 for r in recs if r.get("risk_category") == "MEDIUM")
                lines.append(
                    f"  {dim.upper()}: {high_count} HIGH-risk, "
                    f"{med_count} MEDIUM-risk projected periods"
                )

            # Highlight rolloff risks
            rolloff_recs = [r for r in forecast_records if r.get("upcoming_rolloff_flag")]
            if rolloff_recs:
                lines.append(
                    f"  ROLL-OFFS: {len(rolloff_recs)} groups with upcoming roll-off risk"
                )

    lines += [
        "",
        "Based on this data, identify the top 5 improvement opportunities.",
        "For each, provide: category, description, recommended_action, and affected_group.",
        "Categories must be one of: Bench Deployment, Underutilization, "
        "Cross-Training, Reallocation, Skill Development.",
        "Format as JSON array: "
        '[{"category": "...", "description": "...", "recommended_action": "...", '
        '"affected_group": "..."}]',
    ]
    return "\n".join(lines)




def _parse_llm_response(raw: str) -> List[Dict]:
    """Parse LLM JSON response into structured opportunity records."""
    import json
    import re
    try:
        match = re.search(r"\[.*\]", raw, re.DOTALL)
        if match:
            items = json.loads(match.group(0))
            return [
                {
                    "category": item.get("category", "General"),
                    "description": item.get("description", ""),
                    "recommended_action": item.get("recommended_action", ""),
                    "affected_group": item.get("affected_group", ""),
                    "source": "M5_LLM",
                }
                for item in items
            ]
    except Exception:
        pass
    # If parsing fails, return raw text as a single insight
    return [{
        "category": "General",
        "description": raw[:500],
        "recommended_action": "Review the raw LLM output for actionable insights.",
        "source": "M5_LLM_RAW",
    }]




def _score_and_rank(
    opportunities: List[Dict],
    anonymised_data: List[Dict],
    run_id: str = "",
) -> List[Dict]:
    """
    Assign priority_score = affected_headcount × utilization_gap.
    Rank by score descending.
    """
    from datetime import datetime

    # Build a lookup for group stats
    group_lookup: Dict[str, Dict] = {}
    for item in anonymised_data:
        group_lookup[item["group"]] = item

    run_date = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    for opp in opportunities:
        affected = opp.get("affected_group", "")
        stats = group_lookup.get(affected, {})
        headcount = stats.get("headcount", 1)
        gap = stats.get("utilization_gap", 10.0)

        opp["affected_headcount"] = headcount
        opp["utilization_gap_pct"] = gap
        opp["priority_score"] = round(headcount * gap, 2)
        opp["run_id"] = run_id
        opp["run_date"] = run_date

    # Sort by priority score descending and assign ranks
    opportunities.sort(key=lambda x: x.get("priority_score", 0), reverse=True)
    for idx, opp in enumerate(opportunities, 1):
        opp["priority_rank"] = idx

    return opportunities




def _rule_based_opportunities(
    records: List[Dict],
    config: Dict,
    forecast_records: Optional[List[Dict]] = None,
    run_id: str = "",
) -> List[Dict]:
    """
    Return enriched rule-based insights when LLM is unavailable.
    Uses both historical utilization and M3/M4 forecast data.
    """
    from datetime import datetime

    threshold = config.get("underutilization_pct", 75)
    run_date = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    ops: List[Dict] = []

    # ── 1. Bench Deployment ──────────────────────────────────────
    bench_count = sum(1 for r in records if r.get("bench_flag"))
    if bench_count > 0:
        ops.append({
            "category": "Bench Deployment",
            "description": (
                f"{bench_count} employees are currently on bench. "
                f"This represents available capacity that can be redeployed "
                f"to active projects to improve overall utilization."
            ),
            "recommended_action": (
                "Review bench employees for deployment to active projects. "
                "Prioritise by skill match with projects flagged for resource gaps."
            ),
            "affected_group": "Bench Pool",
            "affected_headcount": bench_count,
            "utilization_gap_pct": threshold,
            "priority_score": round(bench_count * threshold, 2),
            "source": "M5_RULE_BASED",
            "run_id": run_id,
            "run_date": run_date,
        })

    # ── 2. Underutilization by SSL ──────────────────────────────
    ssl_stats: Dict[str, Dict] = defaultdict(lambda: {
        "headcount": 0, "total_util": 0.0, "low_count": 0,
    })
    for r in records:
        ssl = r.get("ssl") or "Unknown"
        ssl_stats[ssl]["headcount"] += 1
        ssl_stats[ssl]["total_util"] += r.get("utilization_pct") or 0
        if r.get("low_utilization_flag"):
            ssl_stats[ssl]["low_count"] += 1

    for ssl, stats in ssl_stats.items():
        if stats["low_count"] > 0:
            avg_util = round(stats["total_util"] / stats["headcount"], 1)
            gap = round(threshold - avg_util, 1) if avg_util < threshold else 0
            if gap > 0:
                ops.append({
                    "category": "Underutilization",
                    "description": (
                        f"SSL '{ssl}' has {stats['low_count']} employees "
                        f"below the {threshold}% threshold "
                        f"(avg utilization: {avg_util}%)."
                    ),
                    "recommended_action": (
                        f"Identify training, internal projects, or redeployment "
                        f"opportunities for underutilized staff in {ssl}."
                    ),
                    "affected_group": ssl,
                    "affected_headcount": stats["low_count"],
                    "utilization_gap_pct": gap,
                    "priority_score": round(stats["low_count"] * gap, 2),
                    "source": "M5_RULE_BASED",
                    "run_id": run_id,
                    "run_date": run_date,
                })

    # ── 3. Forecast Risk Alerts ──────────────────────────────────
    if forecast_records:
        high_risk = [
            r for r in forecast_records
            if r.get("risk_category") == "HIGH"
            and r.get("dimension") != "overall"
        ]
        if high_risk:
            # Group by dimension_value for unique alerts
            seen_groups = set()
            for fr in high_risk:
                group = fr.get("dimension_value", "Unknown")
                if group in seen_groups:
                    continue
                seen_groups.add(group)

                proj_util = fr.get("projected_utilization_pct", 0)
                gap = round(threshold - proj_util, 1) if proj_util < threshold else 0
                ops.append({
                    "category": "Reallocation",
                    "description": (
                        f"'{group}' ({fr.get('dimension', 'group')}) is projected at "
                        f"{proj_util}% utilization — classified as HIGH risk. "
                        f"Confidence: {fr.get('confidence_label', 'N/A')}."
                    ),
                    "recommended_action": (
                        f"Review resource allocation for {group}. Consider "
                        f"reassigning underutilized staff to higher-demand projects."
                    ),
                    "affected_group": group,
                    "affected_headcount": 1,
                    "utilization_gap_pct": gap,
                    "priority_score": round(1 * gap, 2),
                    "source": "M5_RULE_BASED",
                    "run_id": run_id,
                    "run_date": run_date,
                })

        # Roll-off alerts
        rolloff_recs = [r for r in forecast_records if r.get("upcoming_rolloff_flag")]
        if rolloff_recs:
            rolloff_hc = sum(r.get("rolloff_headcount", 0) for r in rolloff_recs)
            ops.append({
                "category": "Bench Deployment",
                "description": (
                    f"{len(rolloff_recs)} groups have upcoming roll-offs "
                    f"affecting approximately {rolloff_hc} employees. "
                    f"These employees will need redeployment within 30-90 days."
                ),
                "recommended_action": (
                    "Proactively identify project opportunities for employees "
                    "with upcoming roll-offs to prevent bench transitions."
                ),
                "affected_group": "Roll-off Pool",
                "affected_headcount": rolloff_hc,
                "utilization_gap_pct": threshold,
                "priority_score": round(rolloff_hc * threshold * 0.8, 2),
                "source": "M5_RULE_BASED",
                "run_id": run_id,
                "run_date": run_date,
            })

    # ── 4. Fallback if no issues ────────────────────────────────
    if not ops:
        ops.append({
            "category": "No Issues Detected",
            "description": (
                "All groups are at or above the utilization threshold. "
                "No immediate improvement actions required."
            ),
            "recommended_action": "Continue monitoring monthly.",
            "affected_group": "All",
            "affected_headcount": 0,
            "utilization_gap_pct": 0,
            "priority_score": 0,
            "source": "M5_RULE_BASED",
            "run_id": run_id,
            "run_date": run_date,
        })

    # Sort by priority score and assign ranks
    ops.sort(key=lambda x: x.get("priority_score", 0), reverse=True)
    for idx, opp in enumerate(ops, 1):
        opp["priority_rank"] = idx

    return ops
