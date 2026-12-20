from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import pytest

from app.db.models import AppUser, Organization, OrganizationMembership
from app.mcp_authorization import SQLAlchemyMCPPrincipalAuthorizer
from app.mcp_contract import MCPPrincipal
from mcp.server.mcpserver.exceptions import ToolError


def _organization(name):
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


def _principal(organization_id, user_id, actor_id="synthetic-llm-user"):
    return MCPPrincipal(
        organization_id=organization_id,
        user_id=user_id,
        actor_id=actor_id,
        scopes=frozenset({"b2g:read", "b2g:activity:write"}),
    )


def test_mcp_authorizer_checks_live_membership_and_current_role():
    engine = create_engine("sqlite:///:memory:")
    Organization.__table__.create(engine)
    AppUser.__table__.create(engine)
    OrganizationMembership.__table__.create(engine)

    with Session(engine) as session:
        organization = _organization("Horizonte")
        other_organization = _organization("Otra empresa")
        session.add_all([organization, other_organization])
        session.flush()
        user = AppUser(
            organization_id=organization.id,
            email="cliente@example.test",
            name="Cliente sintético",
            role="Cliente",
            password_hash="synthetic-hash",
            active=True,
        )
        session.add(user)
        session.flush()
        membership = OrganizationMembership(
            user_id=user.id,
            organization_id=organization.id,
            role="Cliente",
            active=True,
        )
        session.add(membership)
        session.commit()
        organization_id = organization.id
        other_organization_id = other_organization.id
        user_id = user.id
        membership_id = membership.id

    authorizer = SQLAlchemyMCPPrincipalAuthorizer(lambda: Session(engine))
    authorizer.assert_allowed(_principal(organization_id, user_id), frozenset({"provide_data"}))
    with pytest.raises(ToolError, match="no tiene permiso"):
        authorizer.assert_allowed(_principal(organization_id, user_id), frozenset({"approve"}))
    with pytest.raises(ToolError, match="membresía activa"):
        authorizer.assert_allowed(
            _principal(other_organization_id, user_id), frozenset({"provide_data"})
        )

    with Session(engine) as session:
        session.get(OrganizationMembership, membership_id).active = False
        session.commit()
    with pytest.raises(ToolError, match="membresía activa"):
        authorizer.assert_allowed(_principal(organization_id, user_id), frozenset({"provide_data"}))

    with Session(engine) as session:
        session.get(OrganizationMembership, membership_id).active = True
        session.get(AppUser, user_id).active = False
        session.commit()
    with pytest.raises(ToolError, match="membresía activa"):
        authorizer.assert_allowed(_principal(organization_id, user_id), frozenset({"provide_data"}))

    engine.dispose()
