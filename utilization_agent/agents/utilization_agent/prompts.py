"""
prompts.py — GPT prompt templates for M5 Improvement Opportunities.
Employee names, IDs, and individual hours are never included in prompts.
"""

SYSTEM_PROMPT = """
You are a workforce analytics advisor for an IT services company.
Your role is to analyse anonymised utilization metrics and provide
actionable improvement opportunities for resource managers and leadership.

CONSTRAINTS:
- All data provided is anonymised. Do not reference individual names or employee IDs.
- Focus on org-group level insights (SSL, Grade, RM pool).
- Be concise and actionable.
- Format your response as a JSON array only.
"""

IMPROVEMENT_PROMPT_TEMPLATE = """
Analyse the following anonymised workforce utilization data and identify
the top improvement opportunities.

Utilization Threshold: {underutilization_pct}%
Over-utilization Threshold: {over_utilization_pct}%

Anonymised Group Metrics (SSL | Grade):
{group_metrics}

Identify the top 5 improvement opportunities. For each, provide:
1. category (e.g. "Bench Deployment", "Skill Gap", "Project Mix", "Overloaded Team")
2. description (what the data shows)
3. recommended_action (what an RM should do)

Respond ONLY with a JSON array in this format:
[
  {{
    "category": "...",
    "description": "...",
    "recommended_action": "..."
  }}
]
"""


def build_improvement_prompt(
    group_metrics: list,
    underutilization_pct: float = 75,
    over_utilization_pct: float = 110,
) -> str:
    """Build the M5 LLM prompt with anonymised group metrics."""
    lines = []
    for item in group_metrics[:20]:  # Cap to avoid token overflow
        lines.append(
            f"  {item.get('group', 'Unknown')} | "
            f"HC:{item.get('headcount', 0)} | "
            f"AvgUtil:{item.get('avg_utilization_pct', 0)}% | "
            f"Bench:{item.get('bench_count', 0)} | "
            f"LowUtil:{item.get('low_util_count', 0)}"
        )
    return IMPROVEMENT_PROMPT_TEMPLATE.format(
        underutilization_pct=underutilization_pct,
        over_utilization_pct=over_utilization_pct,
        group_metrics="\n".join(lines),
    )
