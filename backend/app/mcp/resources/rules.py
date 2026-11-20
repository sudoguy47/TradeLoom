"""MCP deterministic verification rule resources."""
import json
from typing import Any, Dict

from ...services.verification.engine import VerificationEngine


def get_all_rules_text() -> str:
    """Return all deterministic verification rules governing UCP 600 and ISBP 821 compliance."""
    rules = VerificationEngine.get_registered_rules()
    data = [
        {
            "rule_id": r.rule_id,
            "category": r.category,
            "name": r.name,
            "governing_provision": r.governing_provision,
            "default_severity": r.default_severity,
            "description": r.description,
        }
        for r in rules
    ]
    return json.dumps(
        {
            "standard": "TradeLoom Deterministic UCP 600 / ISBP 821 Ruleset",
            "total_rules": len(data),
            "rules": data,
        },
        indent=2,
    )


def get_rule_text(rule_id: str) -> str:
    """Return specific deterministic verification rule definition."""
    clean_id = rule_id.upper().strip()
    rules = VerificationEngine.get_registered_rules()
    for r in rules:
        if r.rule_id.upper() == clean_id:
            return json.dumps(
                {
                    "rule_id": r.rule_id,
                    "category": r.category,
                    "name": r.name,
                    "governing_provision": r.governing_provision,
                    "default_severity": r.default_severity,
                    "description": r.description,
                },
                indent=2,
            )

    return json.dumps(
        {
            "error": f"Rule '{rule_id}' not found.",
            "available_rules": [r.rule_id for r in rules],
        },
        indent=2,
    )
