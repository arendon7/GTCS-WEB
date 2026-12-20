"""Live Back 2 Green membership checks for MCP tool calls."""

from __future__ import annotations

from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from .access_control import capabilities_for
from .db.models import AppUser, OrganizationMembership
from .mcp_contract import MCPPrincipal
from mcp.server.mcpserver.exceptions import ToolError


class SQLAlchemyMCPPrincipalAuthorizer:
    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    def assert_allowed(
        self,
        principal: MCPPrincipal,
        allowed_capabilities: frozenset[str],
    ) -> None:
        with self._session_factory() as session:
            user = session.get(AppUser, principal.user_id)
            membership = session.scalar(
                select(OrganizationMembership).where(
                    OrganizationMembership.user_id == principal.user_id,
                    OrganizationMembership.organization_id == principal.organization_id,
                    OrganizationMembership.active.is_(True),
                )
            )
            if (
                user is None
                or not user.active
                or user.organization_id != principal.organization_id
                or membership is None
            ):
                raise ToolError("El usuario MCP no tiene una membresía activa en esta empresa.")

            capabilities = capabilities_for(membership.role)
            if not capabilities.intersection(allowed_capabilities):
                raise ToolError("El rol actual no tiene permiso para esta herramienta MCP.")
