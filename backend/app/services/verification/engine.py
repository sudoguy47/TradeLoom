# ==============================================================================
# PROPRIETARY & CONFIDENTIAL — TRADELOOM INTELLECTUAL PROPERTY
# Copyright (c) 2026 Sreyas Chowhan. All Rights Reserved.
# Strictly licensed for evaluation/judging purposes only under TradeLoom License.
# Commercial extraction, reverse engineering, or redistribution is prohibited.
# ==============================================================================
"""Verification Engine orchestrator coordinating deterministic rule evaluations."""
from typing import Any, Dict

from sqlalchemy.orm import Session

from .rules_registry import RuleDefinition, registry


def _ensure_checks_registered():
    from ..comparison import CHECKS
    for c in CHECKS:
        registry.register(
            RuleDefinition(
                rule_id=c["id"],
                category=c["category"],
                name=c["title"],
                governing_provision=c["rule"],
                default_severity=c["default_severity"],
                description=c["title"],
                check_fn=c.get("fn"),
            )
        )


class VerificationEngine:
    """Production Verification Engine for UCP 600 & ISBP 821 deterministic compliance."""

    @classmethod
    def verify_audit(cls, db: Session, audit_id: str) -> Dict[str, Any]:
        """Execute all active verification rules on the target audit presentation."""
        from ..comparison import run_comparisons
        return run_comparisons(db, audit_id)

    @classmethod
    def get_registered_rules(cls) -> list[RuleDefinition]:
        """Return all active rule definitions."""
        _ensure_checks_registered()
        return registry.all_rules()
