"""Executable, fail-closed MCP tool contract for the V1.0 integration pilot.

This module deliberately does not mount an HTTP endpoint or connect to an
enterprise provider. Production composition must supply an OAuth 2.1 token
verifier and a tenant-scoped backend before the server can be exposed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Annotated, Awaitable, Callable, Literal, Mapping, Protocol

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import AnyHttpUrl, Field

READ_SCOPE = "b2g:read"
EVIDENCE_WRITE_SCOPE = "b2g:evidence:write"
ACTIVITY_WRITE_SCOPE = "b2g:activity:write"
REQUEST_RESPONSE_SCOPE = "b2g:requests:respond"
SUPPORTED_SCOPES = (
    READ_SCOPE,
    EVIDENCE_WRITE_SCOPE,
    ACTIVITY_WRITE_SCOPE,
    REQUEST_RESPONSE_SCOPE,
)
DocumentProvider = Literal["sharepoint", "onedrive", "outlook"]


@dataclass(frozen=True)
class MCPPrincipal:
    """Identity and tenant claims taken only from a verified OAuth token."""

    organization_id: int
    user_id: int
    actor_id: str
    scopes: frozenset[str]


class MCPExternalIdentityResolver(Protocol):
    """Resolve verified OIDC issuer+subject into an internal B2G tenant/user."""

    def resolve(self, issuer: str, subject: str) -> tuple[int, int]: ...


def principal_from_access_token(
    token: AccessToken | None,
    required_scope: str,
    identity_resolver: MCPExternalIdentityResolver | None = None,
) -> MCPPrincipal:
    if token is None:
        raise ToolError("Se requiere una identidad MCP autenticada.")

    claims = token.claims or {}
    actor_id = (token.subject or "").strip()
    if identity_resolver is not None:
        issuer = claims.get("iss")
        if not isinstance(issuer, str) or not issuer.strip() or not actor_id:
            raise ToolError("El token OIDC verificado no contiene issuer y subject válidos.")
        organization_id, user_id = identity_resolver.resolve(issuer, actor_id)
        scopes = frozenset(token.scopes or ())
        if required_scope not in scopes:
            raise ToolError(f"La operación requiere el permiso {required_scope}.")
        return MCPPrincipal(
            organization_id=organization_id,
            user_id=user_id,
            actor_id=f"{issuer.rstrip('/')}/{actor_id}",
            scopes=scopes,
        )

    raw_organization_id = claims.get("organization_id")
    raw_user_id = claims.get("user_id")
    if isinstance(raw_organization_id, bool):
        organization_id = 0
    elif isinstance(raw_organization_id, int):
        organization_id = raw_organization_id
    elif isinstance(raw_organization_id, str) and raw_organization_id.isdecimal():
        organization_id = int(raw_organization_id)
    else:
        organization_id = 0

    if isinstance(raw_user_id, bool):
        user_id = 0
    elif isinstance(raw_user_id, int):
        user_id = raw_user_id
    elif isinstance(raw_user_id, str) and raw_user_id.isdecimal():
        user_id = int(raw_user_id)
    else:
        user_id = 0

    scopes = frozenset(token.scopes or ())
    if organization_id <= 0 or user_id <= 0 or not actor_id:
        raise ToolError("El token no contiene una organización, usuario y actor válidos.")
    if required_scope not in scopes:
        raise ToolError(f"La operación requiere el permiso {required_scope}.")
    return MCPPrincipal(organization_id, user_id, actor_id, scopes)


def _principal(
    required_scope: str,
    identity_resolver: MCPExternalIdentityResolver | None,
) -> MCPPrincipal:
    return principal_from_access_token(get_access_token(), required_scope, identity_resolver)


class MCPToolBackend(Protocol):
    """Business boundary; implementations must enforce tenant ownership again."""

    async def list_sources(self, principal: MCPPrincipal) -> list[dict[str, object]]: ...

    async def search_documents(
        self,
        principal: MCPPrincipal,
        provider: DocumentProvider,
        query: str,
        period_start: date | None,
        period_end: date | None,
        limit: int,
    ) -> list[dict[str, object]]: ...

    async def upload_evidence(
        self,
        principal: MCPPrincipal,
        idempotency_key: str,
        document_ref: str,
        inventory_id: int,
        source_id: int,
        period_start: date,
        period_end: date,
        notes: str,
    ) -> dict[str, object]: ...


    async def create_activity(
        self,
        principal: MCPPrincipal,
        idempotency_key: str,
        source_id: int,
        period_start: date,
        period_end: date,
        value: float,
        unit: str,
        origin: str,
        evidence_id: int | None,
        notes: str,
    ) -> dict[str, object]: ...

    async def respond_to_request(
        self,
        principal: MCPPrincipal,
        idempotency_key: str,
        request_id: int,
        response: str,
        evidence_id: int | None,
    ) -> dict[str, object]: ...


class MCPIdempotencyStore(Protocol):
    """Durable store that replays completed writes and rejects key reuse."""

    async def execute(
        self,
        principal: MCPPrincipal,
        tool_name: str,
        idempotency_key: str,
        payload: Mapping[str, object],
        operation: Callable[[], Awaitable[dict[str, object]]],
    ) -> dict[str, object]: ...


class MCPPrincipalAuthorizer(Protocol):
    """Re-check live Back 2 Green membership and role on every tool call."""

    def assert_allowed(
        self,
        principal: MCPPrincipal,
        allowed_capabilities: frozenset[str],
    ) -> None: ...


class MCPOperationAuditor(Protocol):
    async def run(
        self,
        principal: MCPPrincipal,
        tool_name: str,
        payload: Mapping[str, object],
        operation: Callable[[], Awaitable[object]],
        *,
        idempotency_key: str = "",
    ) -> object: ...

def build_mcp_server(
    backend: MCPToolBackend,
    *,
    token_verifier: TokenVerifier,
    issuer_url: str,
    resource_server_url: str,
    idempotency_store: MCPIdempotencyStore | None = None,
    principal_authorizer: MCPPrincipalAuthorizer | None = None,
    operation_auditor: MCPOperationAuditor | None = None,
    identity_resolver: MCPExternalIdentityResolver | None = None,
) -> MCPServer:
    """Build the scoped tool contract; callers own secure ASGI mounting."""

    if not issuer_url.startswith("https://") or not resource_server_url.startswith("https://"):
        raise ValueError("MCP remoto requiere URLs HTTPS para issuer y recurso.")

    server = MCPServer(
        "Back 2 Green",
        token_verifier=token_verifier,
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(issuer_url),
            resource_server_url=AnyHttpUrl(resource_server_url),
            required_scopes=[READ_SCOPE],
            scopes_supported=list(SUPPORTED_SCOPES),
            validate_token_resource=True,
        ),
    )

    def _write_store() -> MCPIdempotencyStore:
        if idempotency_store is None:
            raise ToolError("Las escrituras MCP no están habilitadas: falta persistencia de idempotencia.")
        return idempotency_store

    def _authorize(principal: MCPPrincipal, allowed_capabilities: frozenset[str]) -> None:
        if principal_authorizer is None:
            raise ToolError("El MCP no está habilitado: falta verificar la membresía y el rol del usuario.")
        principal_authorizer.assert_allowed(principal, allowed_capabilities)

    async def _audited(
        principal: MCPPrincipal,
        tool_name: str,
        payload: Mapping[str, object],
        operation: Callable[[], Awaitable[object]],
        *,
        idempotency_key: str = "",
    ) -> object:
        if operation_auditor is None:
            raise ToolError("El MCP no está habilitado: falta auditoría persistente de operaciones.")
        return await operation_auditor.run(
            principal, tool_name, payload, operation, idempotency_key=idempotency_key
        )

    read_capabilities = frozenset({"provide_data", "manage_sources", "review", "view_methodology"})
    write_capabilities = frozenset({"provide_data", "manage_sources"})

    @server.tool()
    async def list_emission_sources() -> list[dict[str, object]]:
        """List sources visible to the authenticated organization."""
        principal = _principal(READ_SCOPE, identity_resolver)
        _authorize(principal, read_capabilities)
        return await _audited(principal, "list_emission_sources", {}, lambda: backend.list_sources(principal))

    @server.tool()
    async def search_enterprise_documents(
        provider: DocumentProvider,
        query: Annotated[str, Field(min_length=1, max_length=250)],
        period_start: date | None = None,
        period_end: date | None = None,
        limit: Annotated[int, Field(ge=1, le=50)] = 10,
    ) -> list[dict[str, object]]:
        """Find document metadata in an already authorized M365 connection."""
        principal = _principal(READ_SCOPE, identity_resolver)
        _authorize(principal, read_capabilities)
        return await _audited(
            principal, "search_enterprise_documents",
            {"provider": provider, "query": query, "period_start": period_start, "period_end": period_end, "limit": limit},
            lambda: backend.search_documents(principal, provider, query, period_start, period_end, limit),
        )

    @server.tool()
    async def upload_evidence(
        idempotency_key: Annotated[str, Field(min_length=16, max_length=128, pattern="^[A-Za-z0-9._:-]+$")],
        document_ref: Annotated[str, Field(min_length=1, max_length=200)],
        inventory_id: Annotated[int, Field(gt=0)],
        source_id: Annotated[int, Field(gt=0)],
        period_start: date,
        period_end: date,
        confirm_upload: bool,
        notes: Annotated[str, Field(max_length=2000)] = "",
    ) -> dict[str, object]:
        """Copy a selected provider document after the client confirms this upload."""
        principal = _principal(EVIDENCE_WRITE_SCOPE, identity_resolver)
        _authorize(principal, write_capabilities)
        if not confirm_upload:
            raise ToolError("Confirma esta carga concreta en el cliente antes de continuar.")
        if period_end < period_start:
            raise ToolError("El periodo final no puede preceder al inicial.")
        return await _audited(principal, "upload_evidence", {
            "document_ref": document_ref, "inventory_id": inventory_id, "source_id": source_id,
            "period_start": period_start.isoformat(), "period_end": period_end.isoformat(), "notes": notes,
        }, lambda: _write_store().execute(
            principal,
            "upload_evidence",
            idempotency_key,
            {
                "document_ref": document_ref,
                "inventory_id": inventory_id,
                "source_id": source_id,
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
                "notes": notes,
            },
            lambda: backend.upload_evidence(
                principal, idempotency_key, document_ref, inventory_id, source_id,
                period_start, period_end, notes,
            ),
        ), idempotency_key=idempotency_key)

    @server.tool()
    async def submit_activity(
        idempotency_key: Annotated[str, Field(min_length=16, max_length=128, pattern="^[A-Za-z0-9._:-]+$")],
        source_id: Annotated[int, Field(gt=0)],
        period_start: date,
        period_end: date,
        value: Annotated[float, Field(gt=0)],
        unit: Annotated[str, Field(min_length=1, max_length=40)],
        origin: Annotated[str, Field(min_length=1, max_length=80)],
        confirm_submit: bool,
        evidence_id: Annotated[int, Field(gt=0)] | None = None,
        notes: Annotated[str, Field(max_length=2000)] = "",
    ) -> dict[str, object]:
        """Create activity only after client confirmation; never approve or calculate it."""
        principal = _principal(ACTIVITY_WRITE_SCOPE, identity_resolver)
        _authorize(principal, write_capabilities)
        if not confirm_submit:
            raise ToolError("Confirma este registro concreto en el cliente antes de enviarlo.")
        if period_end < period_start:
            raise ToolError("El periodo final no puede preceder al inicial.")
        return await _audited(principal, "submit_activity", {
            "source_id": source_id, "period_start": period_start.isoformat(), "period_end": period_end.isoformat(),
            "value": value, "unit": unit, "origin": origin, "evidence_id": evidence_id, "notes": notes,
        }, lambda: _write_store().execute(
            principal,
            "submit_activity",
            idempotency_key,
            {
                "source_id": source_id,
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
                "value": value,
                "unit": unit,
                "origin": origin,
                "notes": notes,
            },
            lambda: backend.create_activity(
                principal, idempotency_key, source_id, period_start, period_end,
                value, unit, origin, evidence_id, notes,
            ),
        ), idempotency_key=idempotency_key)

    @server.tool()
    async def respond_to_information_request(
        idempotency_key: Annotated[str, Field(min_length=16, max_length=128, pattern="^[A-Za-z0-9._:-]+$")],
        request_id: Annotated[int, Field(gt=0)],
        response: Annotated[str, Field(min_length=1, max_length=5000)],
        confirm_reply: bool,
        evidence_id: Annotated[int, Field(gt=0)] | None = None,
    ) -> dict[str, object]:
        """Send one confirmed response; the review team retains closure authority."""
        principal = _principal(REQUEST_RESPONSE_SCOPE, identity_resolver)
        _authorize(principal, write_capabilities)
        if not confirm_reply:
            raise ToolError("Confirma esta respuesta concreta en el cliente antes de enviarla.")
        return await _audited(principal, "respond_to_information_request", {
            "request_id": request_id, "response": response, "evidence_id": evidence_id,
        }, lambda: _write_store().execute(
            principal,
            "respond_to_information_request",
            idempotency_key,
            {
                "request_id": request_id,
                "response": response,
                "evidence_id": evidence_id,
            },
            lambda: backend.respond_to_request(
                principal, idempotency_key, request_id, response, evidence_id,
            ),
        ), idempotency_key=idempotency_key)

    return server
