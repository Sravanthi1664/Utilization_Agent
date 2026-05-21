"""
run_pipeline.py — CLI entry point for the Utilization Agent pipeline.
Run this to process data before starting the API or dashboard.

Usage:
    python run_pipeline.py
    python run_pipeline.py --config /path/to/formula_config.yaml
"""
import argparse
import json
import logging
import os
import sys

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(__file__))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def main():
    parser = argparse.ArgumentParser(
        description="Utilization Agent — Run the full analytics pipeline."
    )
    parser.add_argument(
        "--config", default=None,
        help="Path to formula_config.yaml (default: auto-detect)"
    )
    parser.add_argument(
        "--data-dir", default=None,
        help="Directory containing Excel source files"
    )
    args = parser.parse_args()

    print("=" * 60)
    print("  Utilization Agent")
    print("  Historical Analytics Pipeline")
    print("=" * 60)

    from agents.utilization_agent.agent import run_pipeline
    result = run_pipeline(config_path=args.config)

    summary = {
        "status": "COMPLETE" if result.get("pipeline_complete") else "FAILED",
        "run_id": result.get("run_id"),
        "records_written": result.get("records_written", 0),
        "audit_events": result.get("audit_events_written", 0),
        "trends_computed": len(result.get("trend_records", [])),
        "opportunities": len(result.get("improvement_opportunities", [])),
        "error": result.get("pipeline_error"),
        "disclaimer": "Based on submitted timesheet data — not verified actuals",
    }

    print("\n" + "=" * 60)
    print("  PIPELINE RESULT")
    print("=" * 60)
    print(json.dumps(summary, indent=2))

    if summary["status"] == "FAILED":
        sys.exit(1)


if __name__ == "__main__":
    main()
