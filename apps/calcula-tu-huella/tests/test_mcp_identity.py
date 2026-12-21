from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import pytest
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver.exceptions import ToolError

from app.db.models import MCPExternalIdentity, Organization
from app.mcp_contract import READ_SCOPE, principal_from_access_token
from app.mcp_identity import SQLAlchemyMCPExternalIdentityResolver


def _organization(name: str) -> Organization:
    return Organization(
        name=name,
        trade_name=name,
        tax_id=f"DEMO-{name}",
        sector="Demo",
        ciiu_code="DEMO",
        country="Colombia",
        department="Antioquia",
        city="Medellín",
    )


def test_oidc_issuer_subject_resolves_only_explicit_tenant_mapping():
    engine = create_engine("sqlite:///:memory:")
    Organization.__table__.create(engine)
    MCPExternalIdentity.__table__.create(engine)

    with Session(engine) as session:
        organization = _organization("Horizonte sintético")
        other_organization = _organization("Otra organización sintética")
        session.add_all([organization, other_organization])
        session.flush()
        session.add(
            MCPExternalIdentity(
                issuer="https://idp.example.test/tenant-a",
                subject="subject-123",
                organization_id=organization.id,
                user_id=701,
                active=True,
            )
        )
        session.commit()
        organization_id = organization.id
        other_organization_id = other_organization.id

    resolver = SQLAlchemyMCPExternalIdentityResolver(lambda: Session(engine))
    token = AccessToken(
        token="synthetic-access-token",
        client_id="synthetic-llm-client",
        subject="subject-123",
        scopes=[READ_SCOPE],
        claims={
            "iss": "https://idp.example.test/tenant-a",
            # Claims from the external identity provider cannot override the B2G mapping.
            "organization_id": other_organization_id,
            "user_id": 999,
        },
    )
    principal = principal_from_access_token(token, READ_SCOPE, resolver)
    assert principal.organization_id == organization_id
    assert principal.user_id == 701
    assert principal.actor_id == "https://idp.example.test/tenant-a/subject-123"

    wrong_issuer = token.model_copy(update={"claims": {"iss": "https://other-idp.example.test"}})
    with pytest.raises(ToolError, match="no está vinculada"):
        principal_from_access_token(wrong_issuer, READ_SCOPE, resolver)

    missing_issuer = token.model_copy(update={"claims": {}})
    with pytest.raises(ToolError, match="issuer y subject válidos"):
        principal_from_access_token(missing_issuer, READ_SCOPE, resolver)

    engine.dispose()
