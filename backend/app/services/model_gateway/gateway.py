"""Unified ModelGateway with fallback routing, structured validation, and LLMUsageLog observability."""
import json
import logging
import re
from typing import Optional

from sqlalchemy.orm import Session

from ...models import LLMUsageLog
from .base import GatewayRequest, GatewayResponse, ProviderCredential
from .circuit_breaker import global_circuit_breaker
from .providers import get_adapter, redact_secrets
from .router import ModelRouter

logger = logging.getLogger("tradeloom.model_gateway")


def _record_usage(db: Optional[Session], request: GatewayRequest, res: GatewayResponse) -> None:
    if db is None or not request.organization_id:
        return
    try:
        db.add(
            LLMUsageLog(
                organization_id=request.organization_id,
                audit_id=request.audit_id,
                correlation_id=request.correlation_id,
                task_type=request.task_type,
                provider=res.provider,
                model_name=res.model_name,
                prompt_tokens=res.prompt_tokens,
                completion_tokens=res.completion_tokens,
                total_tokens=res.total_tokens,
                estimated_cost_usd=res.estimated_cost_usd,
                latency_ms=res.latency_ms,
                success=res.ok,
                validation_status=res.validation_status,
                error_message=redact_secrets(res.error)[:500] if res.error else "",
            )
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Could not persist LLMUsageLog entry: %s", exc)
        db.rollback()


class ModelGateway:
    def __init__(self, router: Optional[ModelRouter] = None) -> None:
        self.router = router or ModelRouter()

    def execute(
        self,
        request: GatewayRequest,
        db: Optional[Session] = None,
        explicit_cred: Optional[ProviderCredential] = None,
        preferred_provider: Optional[str] = None,
    ) -> GatewayResponse:
        if explicit_cred is not None:
            candidates = [explicit_cred] if explicit_cred.configured else []
        else:
            candidates = self.router.resolve_candidates(db, request, preferred_provider=preferred_provider)

        if not candidates:
            return GatewayResponse(
                ok=False,
                provider="offline",
                model_name="",
                validation_status="skipped",
                error="No healthy or policy-permitted LLM provider configured.",
            )

        last_response: Optional[GatewayResponse] = None
        for idx, cred in enumerate(candidates, start=1):
            adapter = get_adapter(cred.provider)
            caps = adapter.get_capabilities()
            if request.output_schema is not None and not caps.supports_structured_output:
                continue

            res = (
                adapter.generate_structured(request, cred)
                if request.output_schema is not None
                else adapter.generate_text(request, cred)
            )
            res.attempts = idx
            res.fallback_used = idx > 1

            if res.ok and request.output_schema is not None:
                try:
                    raw = re.sub(r"^```(json)?|```$", "", res.text.strip(), flags=re.MULTILINE).strip()
                    obj = json.loads(raw)
                    validated = request.output_schema.model_validate(obj)
                    res.parsed = validated.model_dump()
                    res.validation_status = "valid"
                except Exception as exc:  # noqa: BLE001
                    res.ok = False
                    res.validation_status = "invalid"
                    res.error = f"Structured output validation failed: {str(exc)[:200]}"

            if res.ok:
                global_circuit_breaker.record_success(request.organization_id, cred.provider)
                _record_usage(db, request, res)
                return res

            global_circuit_breaker.record_failure(request.organization_id, cred.provider)
            _record_usage(db, request, res)
            last_response = res

        return last_response or GatewayResponse(
            ok=False,
            provider="offline",
            model_name="",
            validation_status="skipped",
            error="All candidate providers failed.",
        )

    def generate_text(
        self,
        request: GatewayRequest,
        db: Optional[Session] = None,
        explicit_cred: Optional[ProviderCredential] = None,
    ) -> GatewayResponse:
        return self.execute(request, db=db, explicit_cred=explicit_cred)

    def generate_structured(
        self,
        request: GatewayRequest,
        db: Optional[Session] = None,
        explicit_cred: Optional[ProviderCredential] = None,
    ) -> GatewayResponse:
        return self.execute(request, db=db, explicit_cred=explicit_cred)

    def classify(
        self,
        request: GatewayRequest,
        db: Optional[Session] = None,
        explicit_cred: Optional[ProviderCredential] = None,
    ) -> GatewayResponse:
        request.task_type = "classification"
        return self.execute(request, db=db, explicit_cred=explicit_cred)

    def extract(
        self,
        request: GatewayRequest,
        db: Optional[Session] = None,
        explicit_cred: Optional[ProviderCredential] = None,
    ) -> GatewayResponse:
        request.task_type = "extraction"
        return self.execute(request, db=db, explicit_cred=explicit_cred)


default_gateway = ModelGateway()
