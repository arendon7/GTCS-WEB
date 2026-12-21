"""Resolve verified OIDC identities to explicitly linked B2G memberships."""

from __future__ import annotations

from typing import Callable
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db.models import MCPExternalIdentity
from mcp.server.mcpserver.exceptions import ToolError


class SQLAlchemyMCPExternalIdentityResolver:
    """Map issuer+subject from a verified token; never trust tenant claims."""

    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    def resolve(self, issuer: str, subject: str) -> tuple[int, int]:
        issuer = issuer.strip().rstrip("/")
        subject = subject.strip()
        parsed = urlsplit(issuer)
        if parsed.scheme != "https" or not parsed.netloc or not subject:
            raise ToolError("La identidad OIDC verificada no incluye un issuer HTTPS y subject válidos.")

        with self._session_factory() as session:
            identity = session.scalar(
                select(MCPExternalIdentity).where(
                    MCPExternalIdentity.issuer == issuer,
                    MCPExternalIdentity.subject == subject,
                    MCPExternalIdentity.active.is_(True),
                )
            )
            if identity is None:
                raise ToolError("La identidad OIDC no está vinculada a un usuario activo de esta plataforma.")
            return identity.organization_id, identity.user_id
