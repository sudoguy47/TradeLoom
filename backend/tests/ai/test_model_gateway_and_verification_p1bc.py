"""Comprehensive tests for Track P1-B (Unified Model Gateway) and Track P1-C (Independent Verification Pipeline)."""
import json
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    AiConfiguration,
    AiProviderConfig,
    Audit,
    Document,
    ExtractedField,
    Finding,
    FindingInvestigation,
    LLMUsageLog,
    VerifierExecution,
)
from app.services.ai_config import encrypt_key
from app.services.model_gateway import (
    GatewayRequest,
    ProviderCredential,
    default_gateway,
    global_circuit_breaker,
)
from app.services.model_gateway.providers import redact_secrets
from app.services.verification_pipeline import run_independent_verification


@pytest.fixture(autouse=True)
def clean_state(test_engine):
    global_circuit_breaker.reset()
    yield
    global_circuit_breaker.reset()
    with test_engine.connect() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
        conn.commit()


def _auth_header(token: str, org_id: str) -> dict:
    return {"Authorization": f"Bearer {token}", "X-Organization-Id": org_id}


class SampleSchema(BaseModel):
    invoice_number: str
    total_amount: float


def _mock_httpx_response(provider: str, content_obj: dict):
    if provider == "gemini":
        body = {
            "candidates": [{"content": {"parts": [{"text": json.dumps(content_obj)}]}}],
            "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 18, "totalTokenCount": 60},
        }
    elif provider == "anthropic":
        body = {
            "content": [{"type": "text", "text": json.dumps(content_obj)}],
            "usage": {"input_tokens": 50, "output_tokens": 22},
        }
    else:
        body = {
            "choices": [{"message": {"content": json.dumps(content_obj)}}],
            "usage": {"prompt_tokens": 45, "completion_tokens": 20, "total_tokens": 65},
        }
    return SimpleNamespace(
        status_code=200,
        json=lambda: body,
        raise_for_status=lambda: None,
        text=json.dumps(body),
    )


# ── P1-B: Unified Model Gateway ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "provider,model,base_url,expected_url_part",
    [
        ("openai", "gpt-4o-mini", "", "api.openai.com/v1/chat/completions"),
        ("gemini", "gemini-2.5-flash", "", "generativelanguage.googleapis.com"),
        ("anthropic", "claude-3-5-sonnet-latest", "", "api.anthropic.com/v1/messages"),
        ("deepseek", "deepseek-chat", "", "api.deepseek.com/v1/chat/completions"),
        ("llama", "llama3.1:8b", "http://127.0.0.1:11434/v1", "127.0.0.1:11434/v1/chat/completions"),
    ],
)
def test_gateway_executes_all_five_providers_and_logs_usage(
    db_session: Session,
    test_setup: dict,
    provider: str,
    model: str,
    base_url: str,
    expected_url_part: str,
):
    org = test_setup["org_alpha"]
    cred = ProviderCredential(
        provider=provider,
        model=model,
        api_key="" if provider == "llama" else "sk-test-1234567890",
        base_url=base_url,
        source="org_config",
        is_local=(provider == "llama"),
    )

    seen_urls = []

    def fake_post(url, json=None, headers=None, timeout=None):  # noqa: A002
        seen_urls.append(url)
        return _mock_httpx_response(provider, {"invoice_number": "INV-900", "total_amount": 1500.5})

    with patch("app.services.model_gateway.providers.httpx.post", side_effect=fake_post):
        req = GatewayRequest(
            organization_id=org.id,
            task_type="extraction",
            prompt="Extract invoice data cleanly (sensitive raw prompt text).",
            output_schema=SampleSchema,
            correlation_id="corr-p1b-1",
        )
        res = default_gateway.execute(req, db=db_session, explicit_cred=cred)

    assert res.ok is True
    assert res.provider == provider
    assert res.validation_status == "valid"
    assert res.parsed == {"invoice_number": "INV-900", "total_amount": 1500.5}
    assert any(expected_url_part in u for u in seen_urls)

    logs = db_session.query(LLMUsageLog).filter(LLMUsageLog.organization_id == org.id).all()
    assert len(logs) == 1
    assert logs[0].provider == provider
    assert logs[0].success is True
    assert logs[0].correlation_id == "corr-p1b-1"
    # Verify raw prompt is never stored in LLMUsageLog columns
    assert logs[0].error_message == ""


def test_gateway_local_only_policy_blocks_cloud_providers(db_session: Session, test_setup: dict):
    org = test_setup["org_alpha"]
    db_session.add(
        AiConfiguration(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            provider="openai",
            openai_model="gpt-4o",
            openai_api_key_enc=encrypt_key("sk-cloud-secret-key"),
            enabled=True,
            local_only_policy=True,
            allowed_providers=["openai", "llama"],
        )
    )
    db_session.add(
        AiProviderConfig(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            provider="llama",
            model_name="llama3.1:8b",
            base_url="http://localhost:11434/v1",
            is_local=True,
            enabled=True,
        )
    )
    db_session.commit()

    called_urls = []

    def fake_post(url, json=None, headers=None, timeout=None):  # noqa: A002
        called_urls.append(url)
        return _mock_httpx_response("llama", {"summary": "Local inference succeeded"})

    with patch("app.services.model_gateway.providers.httpx.post", side_effect=fake_post):
        res = default_gateway.generate_text(
            GatewayRequest(organization_id=org.id, task_type="investigation", prompt="Analyze locally"),
            db=db_session,
        )

    assert res.ok is True
    assert res.provider == "llama"
    assert all("openai.com" not in u for u in called_urls)


def test_gateway_fallback_and_circuit_breaker_on_provider_outage(db_session: Session, test_setup: dict):
    org = test_setup["org_alpha"]
    db_session.add_all(
        [
            AiProviderConfig(
                id=str(uuid.uuid4()),
                organization_id=org.id,
                provider="openai",
                model_name="gpt-4o-mini",
                api_key_enc=encrypt_key("sk-primary-test-key"),
                enabled=True,
                priority=1,
            ),
            AiProviderConfig(
                id=str(uuid.uuid4()),
                organization_id=org.id,
                provider="deepseek",
                model_name="deepseek-chat",
                api_key_enc=encrypt_key("sk-fallback-test-key"),
                enabled=True,
                priority=2,
            ),
        ]
    )
    db_session.commit()

    def failing_then_ok(url, json=None, headers=None, timeout=None):  # noqa: A002
        if "openai.com" in url:
            raise TimeoutError("OpenAI timeout")
        return _mock_httpx_response("deepseek", {"ok": True})

    with patch("app.services.model_gateway.providers.httpx.post", side_effect=failing_then_ok):
        res = default_gateway.generate_text(
            GatewayRequest(organization_id=org.id, task_type="extraction", prompt="Run with fallback"),
            db=db_session,
        )

    assert res.ok is True
    assert res.provider == "deepseek"
    assert res.fallback_used is True

    # Open circuit explicitly by tripping threshold failures
    for _ in range(3):
        global_circuit_breaker.record_failure(org.id, "openai")
    assert global_circuit_breaker.allow_request(org.id, "openai") is False
    assert global_circuit_breaker.get_status(org.id, "openai") == "open"


def test_gateway_rejects_malformed_structured_output_and_redacts_secrets(db_session: Session, test_setup: dict):
    org = test_setup["org_alpha"]
    cred = ProviderCredential(provider="openai", model="gpt-4o-mini", api_key="sk-secret-key-99999")

    bad_body = {
        "choices": [{"message": {"content": '{"invoice_number": 123}'}}],  # missing required total_amount
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }
    bad_resp = SimpleNamespace(status_code=200, json=lambda: bad_body, raise_for_status=lambda: None, text="{}")

    with patch("app.services.model_gateway.providers.httpx.post", return_value=bad_resp):
        res = default_gateway.execute(
            GatewayRequest(
                organization_id=org.id,
                task_type="extraction",
                prompt="Extract",
                output_schema=SampleSchema,
            ),
            db=db_session,
            explicit_cred=cred,
        )

    assert res.ok is False
    assert res.validation_status == "invalid"
    assert "Structured output validation failed" in res.error

    redacted = redact_secrets("Error using key sk-abc1234567890xyz and AIzaSyA123456789012345")
    assert "sk-abc1234567890xyz" not in redacted
    assert "AIzaSyA123456789012345" not in redacted
    assert "***REDACTED***" in redacted


def test_ai_settings_usage_and_local_config_rbac_isolation(client, db_session: Session, test_setup: dict):
    tok_alpha = test_setup["token_dual"]
    org_alpha = test_setup["org_alpha"]
    tok_beta = test_setup["token_beta_auditor"]
    org_beta = test_setup["org_beta"]

    # Viewer/auditor cannot modify or read AI gateway usage
    res_forbidden = client.get("/api/v1/org/ai-settings/usage", headers=_auth_header(tok_beta, org_beta.id))
    assert res_forbidden.status_code == 403

    # Owner configures local Ollama + policy cleanly without cloud API key
    res_put = client.put(
        "/api/v1/org/ai-settings",
        headers=_auth_header(tok_alpha, org_alpha.id),
        json={
            "provider": "llama",
            "enabled": True,
            "local_only_policy": True,
            "allowed_providers": ["llama"],
            "task_routing": {"investigation": {"provider": "llama", "model": "llama3.1:8b"}},
            "providers_update": [
                {
                    "provider": "llama",
                    "enabled": True,
                    "model_name": "llama3.1:8b",
                    "base_url": "http://localhost:11434/v1",
                }
            ],
        },
    )
    assert res_put.status_code == 200
    body = res_put.json()
    assert body["provider"] == "llama"
    assert body["local_only_policy"] is True
    assert body["active_source"] in ("database", "offline", "environment")

    res_usage = client.get("/api/v1/org/ai-settings/usage", headers=_auth_header(tok_alpha, org_alpha.id))
    assert res_usage.status_code == 200
    assert res_usage.json()["organization_id"] == org_alpha.id
    assert "total_calls" in res_usage.json()["summary"]


# ── P1-C: Multi-Layer Independent Verification Pipeline ───────────────────────


def _seed_finding_case(
    db: Session,
    org_id: str,
    audit: Audit,
    user_id: str,
    *,
    severity: str = "high",
    rule_ref: str = "UCP 600 Article 18",
    claimed_amt: str = "USD 120,000.00",
    db_amt: str = "USD 120,000.00",
    with_evidence: bool = True,
):
    doc = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type="commercial_invoice",
        original_filename="Invoice_Verify.pdf",
        stored_path="/tmp/inv.pdf",
        page_count=2,
        status="processed",
        uploaded_by=user_id,
    )
    db.add(doc)
    db.flush()

    if with_evidence:
        db.add(
            ExtractedField(
                document_id=doc.id,
                field="total_amount",
                raw_value=db_amt,
                normalized_value="120000.00",
                confidence=0.96,
                page=1,
                evidence_text=f"TOTAL: {db_amt}",
            )
        )
        db.flush()

    ev_list = (
        [
            {
                "document_id": doc.id,
                "filename": doc.original_filename,
                "field": "total_amount",
                "value": claimed_amt,
                "page": 1,
                "evidence_text": f"TOTAL: {claimed_amt}",
            }
        ]
        if with_evidence
        else []
    )
    finding = Finding(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        category="amount",
        title="Invoice amount exceeds LC limit",
        description="Deterministic finding on commercial invoice total.",
        severity=severity,
        status="open",
        rule_reference=rule_ref,
        expected_value="100000.00",
        actual_value="120000.00",
        evidence=ev_list,
    )
    db.add(finding)
    db.flush()

    inv = FindingInvestigation(
        id=str(uuid.uuid4()),
        finding_id=finding.id,
        audit_id=audit.id,
        organization_id=org_id,
        status="completed",
        provider="openai",
        model_name="gpt-4o-mini",
        explanation="Invoice exceeds credit amount.",
        structured_result={
            "relevant_reference": {"regulation": "UCP 600", "article": rule_ref},
            "evidence": ev_list,
        },
        confidence_score=0.91,
        is_conclusive=True,
    )
    db.add(inv)
    db.commit()
    return finding, inv


def test_independent_verification_high_risk_verified_preserves_deterministic_authority(db_session: Session, test_setup: dict):
    finding, _ = _seed_finding_case(
        db_session,
        test_setup["org_alpha"].id,
        test_setup["audit_alpha"],
        test_setup["user_dual"].id,
        severity="high",
        rule_ref="UCP 600 Article 18",
    )
    orig_status, orig_severity = finding.status, finding.severity

    result = run_independent_verification(
        db_session,
        finding,
        test_setup["org_alpha"].id,
        use_critic_llm=False,
    )

    assert result.final_investigation_status == "VERIFIED"
    assert len(result.supporting_evidence) == 1
    assert len(result.contradicting_evidence) == 0
    assert any(r.verification_status == "VERIFIED" for r in result.regulatory_references)

    roles = {v.verifier_role for v in result.verifier_results}
    assert {"evidence_verifier", "regulatory_verifier", "independent_critic", "decision_aggregator"}.issubset(roles)

    db_session.refresh(finding)
    assert finding.status == orig_status
    assert finding.severity == orig_severity

    persisted = db_session.query(VerifierExecution).filter(VerifierExecution.finding_id == finding.id).all()
    assert len(persisted) == 4


def test_independent_verification_rejects_hallucinated_ucp_article(db_session: Session, test_setup: dict):
    finding, _ = _seed_finding_case(
        db_session,
        test_setup["org_alpha"].id,
        test_setup["audit_alpha"],
        test_setup["user_dual"].id,
        severity="high",
        rule_ref="UCP 600 Article 999",
    )

    result = run_independent_verification(db_session, finding, test_setup["org_alpha"].id)
    assert result.final_investigation_status == "REGULATORY_REFERENCE_UNVERIFIED"
    assert result.human_review_required is True
    assert any(r.verification_status == "UNVERIFIED" for r in result.regulatory_references)


def test_independent_verification_detects_conflicting_evidence(db_session: Session, test_setup: dict):
    finding, _ = _seed_finding_case(
        db_session,
        test_setup["org_alpha"].id,
        test_setup["audit_alpha"],
        test_setup["user_dual"].id,
        severity="high",
        claimed_amt="USD 95,000.00",
        db_amt="USD 120,000.00",
    )

    result = run_independent_verification(db_session, finding, test_setup["org_alpha"].id)
    assert result.final_investigation_status == "CONFLICTING_EVIDENCE"
    assert result.human_review_required is True
    assert len(result.contradicting_evidence) == 1


def test_independent_verification_detects_missing_evidence(db_session: Session, test_setup: dict):
    finding, _ = _seed_finding_case(
        db_session,
        test_setup["org_alpha"].id,
        test_setup["audit_alpha"],
        test_setup["user_dual"].id,
        severity="medium",
        with_evidence=False,
    )

    result = run_independent_verification(db_session, finding, test_setup["org_alpha"].id)
    assert result.final_investigation_status == "INSUFFICIENT_EVIDENCE"
    assert result.human_review_required is True


def test_independent_verification_endpoints_enforce_rbac_and_tenant_isolation(client, db_session: Session, test_setup: dict):
    finding, _ = _seed_finding_case(
        db_session,
        test_setup["org_alpha"].id,
        test_setup["audit_alpha"],
        test_setup["user_dual"].id,
    )
    tok_alpha = test_setup["token_dual"]
    org_alpha = test_setup["org_alpha"]
    tok_beta = test_setup["token_beta_auditor"]
    org_beta = test_setup["org_beta"]

    # Cross-tenant user gets 403/404
    cross = client.post(
        f"/api/v1/findings/{finding.id}/verify-independent",
        headers=_auth_header(tok_beta, org_beta.id),
    )
    assert cross.status_code in (403, 404)

    # Authorized auditor/owner succeeds
    ok = client.post(
        f"/api/v1/findings/{finding.id}/verify-independent",
        headers=_auth_header(tok_alpha, org_alpha.id),
    )
    assert ok.status_code == 200
    assert ok.json()["final_investigation_status"] == "VERIFIED"

    hist = client.get(
        f"/api/v1/findings/{finding.id}/verifier-executions",
        headers=_auth_header(tok_alpha, org_alpha.id),
    )
    assert hist.status_code == 200
    assert hist.json()["total"] == 4
