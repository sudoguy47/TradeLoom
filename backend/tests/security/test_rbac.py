"""Multi-tenant RBAC regression and security negative tests."""
import pytest


def test_cross_tenant_audit_access_blocked(client, test_setup):
    """
    User in Org Beta must NOT be able to view or access an audit belonging to Org Alpha.
    Must return 404 (preventing information leakage about resource existence).
    """
    token_beta = test_setup["token_beta_auditor"]
    audit_alpha_id = test_setup["audit_alpha"].id

    headers = {"Authorization": f"Bearer {token_beta}"}
    r = client.get(f"/api/v1/audits/{audit_alpha_id}", headers=headers)
    assert r.status_code == 404
    assert "Audit not found" in r.json()["detail"]


def test_cross_tenant_document_access_blocked(client, test_setup):
    """
    User in Org Beta must NOT be able to access a document belonging to Org Alpha's audit.
    """
    token_beta = test_setup["token_beta_auditor"]
    doc_alpha_id = test_setup["doc_alpha"].id

    headers = {"Authorization": f"Bearer {token_beta}"}
    r = client.get(f"/api/v1/documents/{doc_alpha_id}", headers=headers)
    assert r.status_code == 404

    r_dl = client.get(f"/api/v1/documents/{doc_alpha_id}/download", headers=headers)
    assert r_dl.status_code == 404


def test_cross_tenant_finding_access_blocked(client, test_setup):
    """
    User in Org Beta must NOT be able to view or modify findings belonging to Org Alpha.
    """
    token_beta = test_setup["token_beta_auditor"]
    finding_alpha_id = test_setup["finding_alpha"].id

    headers = {"Authorization": f"Bearer {token_beta}"}
    r = client.get(f"/api/v1/findings/{finding_alpha_id}", headers=headers)
    assert r.status_code == 404

    # Attempting to change status of Org Alpha's finding
    r_patch = client.patch(
        f"/api/v1/findings/{finding_alpha_id}/status",
        headers=headers,
        json={"status": "resolved", "reviewer_notes": "Attempted breach"},
    )
    assert r_patch.status_code == 404


def test_multi_org_user_role_scoping(client, test_setup):
    """
    user_dual is 'owner' in Org Alpha, but only 'viewer' in Org Beta.
    - When updating audit in Org Alpha -> Allowed (owner rank 5 >= 3).
    - When updating audit in Org Beta -> Forbidden 403 (viewer rank 1 < 3).
    """
    token_dual = test_setup["token_dual"]
    headers = {"Authorization": f"Bearer {token_dual}"}

    audit_alpha_id = test_setup["audit_alpha"].id
    audit_beta_id = test_setup["audit_beta"].id

    # 1. Update audit in Org Alpha (User is OWNER)
    r_alpha = client.patch(
        f"/api/v1/audits/{audit_alpha_id}",
        headers=headers,
        json={"description": "Updated by owner in Alpha"},
    )
    assert r_alpha.status_code == 200
    assert r_alpha.json()["description"] == "Updated by owner in Alpha"

    # 2. Update audit in Org Beta (User is VIEWER in Org Beta)
    r_beta = client.patch(
        f"/api/v1/audits/{audit_beta_id}",
        headers=headers,
        json={"description": "Illegal update by viewer in Beta"},
    )
    assert r_beta.status_code == 403
    assert "Insufficient role" in r_beta.json()["detail"]


def test_multi_org_create_audit_role_scoping(client, test_setup):
    """
    user_dual creates audit in Org Alpha (Owner -> Allowed).
    user_dual tries to create audit in Org Beta (Viewer -> 403 Forbidden).
    """
    token_dual = test_setup["token_dual"]
    org_alpha_id = test_setup["org_alpha"].id
    org_beta_id = test_setup["org_beta"].id

    # Create in Org Alpha: OK
    r_alpha = client.post(
        "/api/v1/audits",
        headers={"Authorization": f"Bearer {token_dual}"},
        json={"organization_id": org_alpha_id, "reference": "TG-ALPHA-NEW", "lc_number": "LC-NEW"},
    )
    assert r_alpha.status_code == 201

    # Create in Org Beta: 403
    r_beta = client.post(
        "/api/v1/audits",
        headers={"Authorization": f"Bearer {token_dual}"},
        json={"organization_id": org_beta_id, "reference": "TG-BETA-NEW", "lc_number": "LC-NEW"},
    )
    assert r_beta.status_code == 403


def test_user_without_org_membership_rejected(client, test_setup):
    """
    A user with an active account but zero organization memberships must receive 403 on tenant endpoints.
    """
    token_outsider = test_setup["token_outsider"]
    headers = {"Authorization": f"Bearer {token_outsider}"}

    r = client.get("/api/v1/audits", headers=headers)
    assert r.status_code == 403

    r_dash = client.get("/api/v1/dashboard", headers=headers)
    assert r_dash.status_code == 403
