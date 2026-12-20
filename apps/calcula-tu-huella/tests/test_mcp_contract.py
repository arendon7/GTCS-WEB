import asyncio
import json
from datetime import date

import httpx2
import pytest
from mcp.client.streamable_http import streamable_http_client
from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from app.mcp_contract import (
    ACTIVITY_WRITE_SCOPE,
    EVIDENCE_WRITE_SCOPE,
    READ_SCOPE,
    REQUEST_RESPONSE_SCOPE,
    MCPPrincipal,
    build_mcp_server,
    principal_from_access_token,
)


class _DemoTokenVerifier(TokenVerifier):
    async def verify_token(self, token: str):
        return None


class _ScopedTokenVerifier(TokenVerifier):
    async def verify_token(self, token: str):
        tokens = {
            "read-org-41": _access_token(org=41, subject="client-41", scopes=(READ_SCOPE,)),
            "read-org-42": _access_token(org=42, subject="client-42", scopes=(READ_SCOPE,)),
            "write-org-41": _access_token(
                org=41,
                subject="client-41",
                scopes=(READ_SCOPE, EVIDENCE_WRITE_SCOPE),
            ),
        }
        return tokens.get(token)


class _NoopBackend:
    async def list_sources(self, principal):
        return []

    async def search_documents(self, principal, provider, query, period_start, period_end, limit):
        return []

    async def upload_evidence(self, principal, idempotency_key, document_ref, inventory_id, source_id, period_start, period_end, notes):
        return {"status": "queued", "organization_id": principal.organization_id}

    async def create_activity(self, principal, idempotency_key, source_id, period_start, period_end, value, unit, origin, evidence_id, notes):
        return {"status": "Cargado", "organization_id": principal.organization_id}

    async def respond_to_request(self, principal, idempotency_key, request_id, response, evidence_id):
        return {"status": "En revisión", "organization_id": principal.organization_id}


class _RecordingBackend(_NoopBackend):
    def __init__(self):
        self.calls = []

    async def list_sources(self, principal):
        self.calls.append(("list_sources", principal))
        return [{"source_id": 12, "organization_id": principal.organization_id}]

    async def search_documents(self, principal, provider, query, period_start, period_end, limit):
        self.calls.append(("search_documents", principal, provider, query, period_start, period_end, limit))
        return [{"document_ref": "demo-doc-1", "organization_id": principal.organization_id}]

    async def upload_evidence(self, principal, idempotency_key, document_ref, inventory_id, source_id, period_start, period_end, notes):
        self.calls.append(("upload_evidence", principal, idempotency_key, document_ref, inventory_id, source_id, period_start, period_end, notes))
        return {"status": "Pendiente de revisión", "organization_id": principal.organization_id}

    async def create_activity(self, principal, idempotency_key, source_id, period_start, period_end, value, unit, origin, evidence_id, notes):
        self.calls.append(("create_activity", principal, idempotency_key, source_id, period_start, period_end, value, unit, origin, evidence_id, notes))
        return {"status": "Cargado", "organization_id": principal.organization_id}

    async def respond_to_request(self, principal, idempotency_key, request_id, response, evidence_id):
        self.calls.append(("respond_to_request", principal, idempotency_key, request_id, response, evidence_id))
        return {"status": "En revisión", "organization_id": principal.organization_id}


class _TestIdempotencyStore:
    def __init__(self):
        self.results = {}

    async def execute(self, principal, tool_name, idempotency_key, payload, operation):
        scope = (principal.organization_id, principal.user_id, principal.actor_id, tool_name, idempotency_key)
        request = json.dumps(payload, sort_keys=True)
        if scope in self.results:
            request_before, result = self.results[scope]
            if request_before != request:
                raise ToolError("La clave de idempotencia ya se usó con otro contenido.")
            return result
        result = await operation()
        self.results[scope] = (request, result)
        return result


class _TestPrincipalAuthorizer:
    def assert_allowed(self, principal, allowed_capabilities):
        assert principal.organization_id > 0
        assert allowed_capabilities


class _TestOperationAuditor:
    async def run(self, principal, tool_name, payload, operation, *, idempotency_key=""):
        return await operation()


def _access_token(*, org=41, subject="client-user-7", scopes=(READ_SCOPE,)):
    return AccessToken(
        token="synthetic-access-token",
        client_id="synthetic-mcp-client",
        subject=subject,
        scopes=list(scopes),
        claims={"organization_id": org, "user_id": 7},
        resource="https://mcp.example.test/mcp",
    )


def test_principal_comes_from_verified_token_and_requires_tool_scope():
    principal = principal_from_access_token(
        _access_token(org="41", scopes=(READ_SCOPE, ACTIVITY_WRITE_SCOPE)),
        ACTIVITY_WRITE_SCOPE,
    )

    assert principal == MCPPrincipal(41, 7, "client-user-7", frozenset({READ_SCOPE, ACTIVITY_WRITE_SCOPE}))


def test_principal_rejects_missing_identity_tenant_or_scope():
    with pytest.raises(ToolError, match="autenticada"):
        principal_from_access_token(None, READ_SCOPE)
    with pytest.raises(ToolError, match="organización, usuario y actor"):
        principal_from_access_token(_access_token(org=True), READ_SCOPE)
    missing_user = _access_token()
    missing_user.claims = {"organization_id": 41}
    with pytest.raises(ToolError, match="organización, usuario y actor"):
        principal_from_access_token(missing_user, READ_SCOPE)
    with pytest.raises(ToolError, match="permiso"):
        principal_from_access_token(_access_token(scopes=(READ_SCOPE,)), EVIDENCE_WRITE_SCOPE)


def test_streamable_http_client_gets_only_sources_for_its_authenticated_organization():
    backend = _RecordingBackend()

    async def call_for(token: str, tool_name: str, arguments: dict):
        server = build_mcp_server(
            backend,
            token_verifier=_ScopedTokenVerifier(),
            issuer_url="https://identity.example.test/",
            resource_server_url="https://mcp.example.test/mcp",
            idempotency_store=_TestIdempotencyStore(),
            principal_authorizer=_TestPrincipalAuthorizer(),
            operation_auditor=_TestOperationAuditor(),
        )
        app = server.streamable_http_app(
            streamable_http_path="/mcp",
            stateless_http=True,
            transport_security=TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=["mcp.example.test"],
                allowed_origins=[],
            ),
        )
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                base_url="https://mcp.example.test",
                transport=httpx2.ASGITransport(app=app),
                headers={"authorization": f"Bearer {token}"},
            ) as http_client:
                async with Client(
                    streamable_http_client("https://mcp.example.test/mcp", http_client=http_client)
                ) as client:
                    return await client.call_tool(tool_name, arguments)

    org_41 = asyncio.run(call_for("read-org-41", "list_emission_sources", {}))
    assert org_41.structured_content == {
        "result": [{"source_id": 12, "organization_id": 41}]
    }
    assert backend.calls[-1][1] == MCPPrincipal(41, 7, "client-41", frozenset({READ_SCOPE}))

    org_42 = asyncio.run(call_for("read-org-42", "list_emission_sources", {}))
    assert org_42.structured_content == {
        "result": [{"source_id": 12, "organization_id": 42}]
    }
    assert backend.calls[-1][1] == MCPPrincipal(42, 7, "client-42", frozenset({READ_SCOPE}))

    upload_arguments = {
        "document_ref": "synthetic-doc-41",
        "inventory_id": 21,
        "source_id": 12,
        "period_start": "2025-01-01",
        "period_end": "2025-01-31",
        "idempotency_key": "upload-org41-jan2025-001",
        "confirm_upload": True,
        "notes": "Fixture de prueba; no es un documento real.",
    }
    upload = asyncio.run(call_for("write-org-41", "upload_evidence", upload_arguments))
    assert upload.structured_content == {
        "status": "Pendiente de revisión",
        "organization_id": 41,
    }
    assert backend.calls[-1][0] == "upload_evidence"
    assert backend.calls[-1][1] == MCPPrincipal(
        41, 7, "client-41", frozenset({READ_SCOPE, EVIDENCE_WRITE_SCOPE})
    )
    calls_after_upload = len(backend.calls)

    read_only_upload = asyncio.run(call_for("read-org-42", "upload_evidence", upload_arguments))
    assert read_only_upload.is_error is True
    assert len(backend.calls) == calls_after_upload

    unconfirmed_arguments = {**upload_arguments, "confirm_upload": False}
    unconfirmed_upload = asyncio.run(call_for("write-org-41", "upload_evidence", unconfirmed_arguments))
    assert unconfirmed_upload.is_error is True
    assert len(backend.calls) == calls_after_upload


def test_mcp_contract_exposes_read_and_write_tools_but_no_sensitive_decisions():
    server = build_mcp_server(
        _NoopBackend(),
        token_verifier=_DemoTokenVerifier(),
        issuer_url="https://identity.example.test/",
        resource_server_url="https://mcp.example.test/mcp",
    )

    async def list_tools():
        async with Client(server) as client:
            result = await client.list_tools()
            return {tool.name for tool in result.tools}

    names = asyncio.run(list_tools())
    assert names == {
        "list_emission_sources",
        "search_enterprise_documents",
        "upload_evidence",
        "submit_activity",
        "respond_to_information_request",
    }
    assert "approve_activity" not in names
    assert "close_request" not in names
    assert "approve_factor" not in names
    assert REQUEST_RESPONSE_SCOPE in {
        READ_SCOPE,
        EVIDENCE_WRITE_SCOPE,
        ACTIVITY_WRITE_SCOPE,
        REQUEST_RESPONSE_SCOPE,
    }


def test_mcp_server_rejects_insecure_or_non_enterprise_urls():
    with pytest.raises(ValueError, match="HTTPS"):
        build_mcp_server(
            _NoopBackend(),
            token_verifier=_DemoTokenVerifier(),
            issuer_url="http://identity.example.test/",
            resource_server_url="https://mcp.example.test/mcp",
        )


def test_mcp_read_and_write_tools_execute_with_verified_tenant_context():
    backend = _RecordingBackend()
    server = build_mcp_server(
        backend,
        token_verifier=_DemoTokenVerifier(),
        issuer_url="https://identity.example.test/",
        resource_server_url="https://mcp.example.test/mcp",
        idempotency_store=_TestIdempotencyStore(),
        principal_authorizer=_TestPrincipalAuthorizer(),
        operation_auditor=_TestOperationAuditor(),
    )
    token = _access_token(
        org=73,
        subject="synthetic-customer-user",
        scopes=(READ_SCOPE, EVIDENCE_WRITE_SCOPE, ACTIVITY_WRITE_SCOPE, REQUEST_RESPONSE_SCOPE),
    )

    async def exercise_tools():
        reset_token = auth_context_var.set(AuthenticatedUser(token))
        try:
            async with Client(server) as client:
                sources = await client.call_tool("list_emission_sources")
                documents = await client.call_tool(
                    "search_enterprise_documents",
                    {"provider": "sharepoint", "query": "factura energía", "limit": 5},
                )
                evidence = await client.call_tool(
                    "upload_evidence",
                    {
                        "document_ref": "demo-doc-1",
                        "inventory_id": 4,
                        "source_id": 12,
                        "period_start": "2025-01-01",
                        "period_end": "2025-01-31",
                        "idempotency_key": "upload-org73-jan2025-001",
                        "confirm_upload": True,
                        "notes": "Archivo sintético de prueba",
                    },
                )
                activity = await client.call_tool(
                    "submit_activity",
                    {
                        "source_id": 12,
                        "idempotency_key": "activity-org73-jan2025-001",
                        "period_start": "2025-01-01",
                        "period_end": "2025-01-31",
                        "value": 12450,
                        "unit": "kWh",
                        "origin": "Estimación sintética",
                        "confirm_submit": True,
                        "notes": "Solo para ejercicio",
                    },
                )
                response = await client.call_tool(
                    "respond_to_information_request",
                    {"request_id": 9, "response": "Respuesta sintética", "confirm_reply": True, "evidence_id": 12, "idempotency_key": "reply-org73-request9-001"},
                )
                invalid_period = await client.call_tool(
                    "submit_activity",
                    {
                        "source_id": 12,
                        "idempotency_key": "activity-org73-invalid-001",
                        "period_start": "2025-02-01",
                        "period_end": "2025-01-31",
                        "value": 1,
                        "unit": "kWh",
                        "origin": "Estimación sintética",
                        "confirm_submit": True,
                    },
                )
                return sources, documents, evidence, activity, response, invalid_period
        finally:
            auth_context_var.reset(reset_token)

    sources, documents, evidence, activity, response, invalid_period = asyncio.run(exercise_tools())

    assert not sources.is_error
    assert not documents.is_error
    assert not evidence.is_error
    assert not activity.is_error
    assert not response.is_error
    assert invalid_period.is_error
    assert [call[0] for call in backend.calls] == [
        "list_sources", "search_documents", "upload_evidence", "create_activity", "respond_to_request",
    ]
    assert all(call[1].organization_id == 73 for call in backend.calls)
    assert all(call[1].actor_id == "synthetic-customer-user" for call in backend.calls)
    assert all(call[1].user_id == 7 for call in backend.calls)
    assert backend.calls[2][2] == "upload-org73-jan2025-001"
    assert backend.calls[2][3] == "demo-doc-1"
    assert backend.calls[3][2] == "activity-org73-jan2025-001"
    assert backend.calls[3][6] == 12450
    assert backend.calls[2][6] == date(2025, 1, 1)


def test_mcp_read_scope_cannot_call_write_tools():
    backend = _RecordingBackend()
    server = build_mcp_server(
        backend,
        token_verifier=_DemoTokenVerifier(),
        issuer_url="https://identity.example.test/",
        resource_server_url="https://mcp.example.test/mcp",
        principal_authorizer=_TestPrincipalAuthorizer(),
        operation_auditor=_TestOperationAuditor(),
    )
    token = _access_token(org=73, scopes=(READ_SCOPE,))

    async def submit_without_write_scope():
        reset_token = auth_context_var.set(AuthenticatedUser(token))
        try:
            async with Client(server) as client:
                return await client.call_tool(
                    "upload_evidence",
                    {
                        "document_ref": "demo-doc-1",
                        "inventory_id": 4,
                        "source_id": 12,
                        "period_start": "2025-01-01",
                        "period_end": "2025-01-31",
                        "idempotency_key": "upload-org73-noscope-001",
                        "confirm_upload": True,
                    },
                )
        finally:
            auth_context_var.reset(reset_token)

    result = asyncio.run(submit_without_write_scope())

    assert result.is_error
    assert backend.calls == []


def test_mcp_write_fails_closed_when_persistent_idempotency_is_not_configured():
    backend = _RecordingBackend()
    server = build_mcp_server(
        backend,
        token_verifier=_DemoTokenVerifier(),
        issuer_url="https://identity.example.test/",
        resource_server_url="https://mcp.example.test/mcp",
        principal_authorizer=_TestPrincipalAuthorizer(),
        operation_auditor=_TestOperationAuditor(),
    )
    token = _access_token(org=73, scopes=(READ_SCOPE, ACTIVITY_WRITE_SCOPE))

    async def submit_without_store():
        reset_token = auth_context_var.set(AuthenticatedUser(token))
        try:
            async with Client(server) as client:
                return await client.call_tool(
                    "submit_activity",
                    {
                        "source_id": 12,
                        "period_start": "2025-01-01",
                        "period_end": "2025-01-31",
                        "value": 12450,
                        "unit": "kWh",
                        "origin": "Estimación sintética",
                        "idempotency_key": "activity-no-store-demo-01",
                        "confirm_submit": True,
                    },
                )
        finally:
            auth_context_var.reset(reset_token)

    result = asyncio.run(submit_without_store())

    assert result.is_error
    assert backend.calls == []


def test_mcp_read_fails_closed_when_live_membership_authorizer_is_not_configured():
    backend = _RecordingBackend()
    server = build_mcp_server(
        backend,
        token_verifier=_DemoTokenVerifier(),
        issuer_url="https://identity.example.test/",
        resource_server_url="https://mcp.example.test/mcp",
    )
    token = _access_token(org=73, scopes=(READ_SCOPE,))

    async def read_without_authorizer():
        reset_token = auth_context_var.set(AuthenticatedUser(token))
        try:
            async with Client(server) as client:
                return await client.call_tool("list_emission_sources")
        finally:
            auth_context_var.reset(reset_token)

    result = asyncio.run(read_without_authorizer())

    assert result.is_error
    assert backend.calls == []


def test_mcp_writes_require_operation_specific_client_confirmation():
    backend = _RecordingBackend()
    server = build_mcp_server(
        backend,
        token_verifier=_DemoTokenVerifier(),
        issuer_url="https://identity.example.test/",
        resource_server_url="https://mcp.example.test/mcp",
        principal_authorizer=_TestPrincipalAuthorizer(),
        operation_auditor=_TestOperationAuditor(),
    )
    token = _access_token(
        org=73,
        scopes=(READ_SCOPE, EVIDENCE_WRITE_SCOPE, ACTIVITY_WRITE_SCOPE, REQUEST_RESPONSE_SCOPE),
    )

    async def submit_unconfirmed_writes():
        reset_token = auth_context_var.set(AuthenticatedUser(token))
        try:
            async with Client(server) as client:
                evidence = await client.call_tool(
                    "upload_evidence",
                    {"document_ref": "demo-doc-1", "inventory_id": 4, "source_id": 12,
                     "idempotency_key": "upload-org73-unconfirmed-01",
                     "period_start": "2025-01-01", "period_end": "2025-01-31", "confirm_upload": False},
                )
                activity = await client.call_tool(
                    "submit_activity",
                    {"source_id": 12, "idempotency_key": "activity-org73-unconfirmed-01",
                     "period_start": "2025-01-01", "period_end": "2025-01-31",
                     "value": 12450, "unit": "kWh", "origin": "Estimación sintética", "confirm_submit": False},
                )
                reply = await client.call_tool(
                    "respond_to_information_request",
                    {"request_id": 9, "response": "Respuesta sintética", "confirm_reply": False,
                     "idempotency_key": "reply-org73-unconfirmed-01"},
                )
                invalid_key = await client.call_tool(
                    "submit_activity",
                    {"source_id": 12, "period_start": "2025-01-01", "period_end": "2025-01-31",
                     "value": 12450, "unit": "kWh", "origin": "Estimación sintética",
                     "confirm_submit": True, "idempotency_key": "short"},
                )
                return evidence, activity, reply, invalid_key
        finally:
            auth_context_var.reset(reset_token)

    results = asyncio.run(submit_unconfirmed_writes())

    assert all(result.is_error for result in results)
    assert backend.calls == []
