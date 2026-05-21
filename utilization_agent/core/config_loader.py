"""
config_loader.py — Loads formula_config.yaml. Halts with a structured error if absent or malformed.
"""
import json
import logging
import os
import sys
from typing import Any, Dict

import yaml

logger = logging.getLogger(__name__)

CONFIG_FILENAME = "formula_config.yaml"


def load_config(config_path: str = None) -> Dict[str, Any]:
    """
    Load and return the formula configuration dictionary.

    If formula_config.yaml is absent or malformed, the agent halts immediately
    with a structured JSON error — it does not proceed with fallback values.

    Args:
        config_path: Explicit path to formula_config.yaml.
                     Defaults to searching CWD and script directory.

    Returns:
        Dict containing all formula parameters.

    Raises:
        SystemExit: If config file is not found or is malformed.
    """
    resolved_path = _resolve_config_path(config_path)

    if resolved_path is None:
        _halt_with_structured_error(
            code="CONFIG_MISSING",
            message=(
                f"FATAL: '{CONFIG_FILENAME}' not found. "
                "The Utilization Agent cannot proceed without the formula configuration file. "
                "Place formula_config.yaml in the project root and retry."
            ),
            searched_paths=_candidate_paths(config_path),
        )

    try:
        with open(resolved_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except yaml.YAMLError as e:
        _halt_with_structured_error(
            code="CONFIG_MALFORMED",
            message=f"FATAL: '{resolved_path}' could not be parsed as valid YAML. Error: {e}",
        )

    if not isinstance(config, dict):
        _halt_with_structured_error(
            code="CONFIG_INVALID",
            message=f"FATAL: '{resolved_path}' did not produce a valid configuration dictionary.",
        )

    _validate_required_keys(config, resolved_path)

    logger.info(
        f"[Config] Loaded formula_config.yaml v{config.get('formula_version', 'unknown')} "
        f"from {resolved_path}"
    )
    return config


def _resolve_config_path(explicit_path: str = None) -> str | None:
    """Search for config file in candidate locations."""
    for candidate in _candidate_paths(explicit_path):
        if os.path.isfile(candidate):
            return candidate
    return None


def _candidate_paths(explicit_path: str = None) -> list:
    """Return ordered list of paths to search."""
    candidates = []
    if explicit_path:
        candidates.append(explicit_path)
    candidates.extend([
        os.path.join(os.getcwd(), CONFIG_FILENAME),
        os.path.join(os.path.dirname(__file__), "..", CONFIG_FILENAME),
        os.path.join(os.path.dirname(__file__), "..", "..", CONFIG_FILENAME),
        CONFIG_FILENAME,
    ])
    return [os.path.normpath(p) for p in candidates]


def _validate_required_keys(config: Dict, path: str) -> None:
    """Ensure all required formula keys are present."""
    required = [
        "formula_version",
        "underutilization_pct",
        "over_utilization_pct",
        "working_hours_per_day",
        "approved_status_value",
        "llm_model",
    ]
    missing = [k for k in required if k not in config]
    if missing:
        _halt_with_structured_error(
            code="CONFIG_INCOMPLETE",
            message=(
                f"FATAL: '{path}' is missing required keys: {missing}. "
                "All formula parameters must be present."
            ),
        )


def _halt_with_structured_error(code: str, message: str, **extra) -> None:
    """Print a structured JSON error and exit."""
    error_payload = {
        "status": "FATAL_ERROR",
        "error_code": code,
        "message": message,
        **extra,
    }
    print(json.dumps(error_payload, indent=2), file=sys.stderr)
    logger.critical(message)
    sys.exit(1)
