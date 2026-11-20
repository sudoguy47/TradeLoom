"""Registry of deterministic UCP 600 & ISBP 821 verification rules."""
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class RuleDefinition:
    rule_id: str
    category: str
    name: str
    governing_provision: str
    default_severity: str
    description: str
    check_fn: Optional[Callable] = None


class RulesRegistry:
    """Central registry of compliance and cross-document verification rules."""

    def __init__(self):
        self._rules: dict[str, RuleDefinition] = {}

    def register(self, rule: RuleDefinition):
        self._rules[rule.rule_id] = rule

    def get(self, rule_id: str) -> Optional[RuleDefinition]:
        return self._rules.get(rule_id)

    def all_rules(self) -> list[RuleDefinition]:
        return list(self._rules.values())


registry = RulesRegistry()
