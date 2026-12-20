import asyncio
from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
import pytest

from app.db.base import Base
from app.db.models import ActivityData, DataRequest, DataRequestResponse, EmissionSource, Inventory, Organization
from app.mcp_backend import ProviderDocument, SQLAlchemyMCPToolBackend
from app.mcp_contract import MCPPrincipal
from mcp.server.mcpserver.exceptions import ToolError


class _Provider:
    async def search(self, principal, provider, query, period_start, period_end, limit):
        return [{"document_ref": f"{provider}:doc-1", "name": "invoice.pdf", "private_payload": "drop me"}]

    async def download(self, principal, provider, document_ref):
        return ProviderDocument(
            reference=document_ref,
            name="registro.pdf",
            content=b"%PDF-1.4\nsynthetic MCP fixture\n%%EOF",
            content_type="application/pdf",
            period_label="Enero 2025",
        )


class _Storage:
    def __init__(self):
        self.files = {}

    def put_bytes(self, key, content, content_type):
        self.files[key] = (content, content_type)
        return key

    def delete(self, key):
        self.files.pop(key, None)


def _fixture():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        org_a = Organization(name="Org A", tax_id="A-1", sector="Salud", city="Bogotá")
        org_b = Organization(name="Org B", tax_id="B-1", sector="Salud", city="Cali")
        session.add_all([org_a, org_b])
        session.flush()
        inventory_a = Inventory(organization_id=org_a.id, name="Inventario 2025", start_date=date(2025, 1, 1), end_date=date(2025, 12, 31), base_year=2025, methodology="GHG Protocol")
        inventory_b = Inventory(organization_id=org_b.id, name="Inventario B", start_date=date(2025, 1, 1), end_date=date(2025, 12, 31), base_year=2025, methodology="GHG Protocol")
        session.add_all([inventory_a, inventory_b])
        session.flush()
        source_a = EmissionSource(inventory_id=inventory_a.id, name="Electricidad", scope=2, category="Energía", preferred_unit="kWh", included=True)
        source_b = EmissionSource(inventory_id=inventory_b.id, name="Electricidad privada", scope=2, category="Energía", preferred_unit="kWh", included=True)
        session.add_all([source_a, source_b])
        session.flush()
        request_a = DataRequest(inventory_id=inventory_a.id, source_id=source_a.id, title="Factura eléctrica", requested_to="Cliente", due_date=date(2025, 2, 15), status="Pendiente")
        request_b = DataRequest(inventory_id=inventory_b.id, source_id=source_b.id, title="Dato privado", requested_to="Cliente", due_date=date(2025, 2, 15), status="Pendiente")
        session.add_all([request_a, request_b])
        session.commit()
        ids = inventory_a.id, source_a.id, inventory_b.id, source_b.id, request_a.id, request_b.id
    return engine, ids


def _backend(engine, storage=None):
    return SQLAlchemyMCPToolBackend(
        lambda: Session(engine), _Provider(), storage or _Storage(), max_upload_size=1024 * 1024
    )


def _principal(org_id=1):
    return MCPPrincipal(org_id, 1, "codex-demo", frozenset({"b2g:read", "b2g:activity:write", "b2g:evidence:write"}))


def test_mcp_backend_lists_only_authenticated_tenant_sources_and_whitelists_document_metadata():
    engine, ids = _fixture()
    backend = _backend(engine)

    async def run():
        sources = await backend.list_sources(_principal(1))
        documents = await backend.search_documents(_principal(1), "sharepoint", "factura", None, None, 5)
        return sources, documents

    sources, documents = asyncio.run(run())
    assert len(sources) == 1
    assert sources[0]["name"] == "Electricidad"
    assert documents == [{"document_ref": "sharepoint:doc-1", "name": "invoice.pdf"}]
    engine.dispose()


def test_mcp_backend_activity_write_is_tenant_scoped_and_left_for_review():
    engine, (_, source_id, _, other_source_id, _, _) = _fixture()
    backend = _backend(engine)

    async def run():
        return await backend.create_activity(
            _principal(1), "mcp-key-activity-0001", source_id,
            date(2025, 1, 1), date(2025, 1, 31), 1200, "kWh", "Estimación", None,
            "escenario de prueba",
        )

    result = asyncio.run(run())
    assert result["status"] == "En revisión"
    assert result["quality_level"] == "C"
    with Session(engine) as session:
        record = session.scalar(select(ActivityData).where(ActivityData.source_id == source_id))
        assert record.status == "En revisión"
        assert record.is_estimated is True
        assert session.scalar(select(ActivityData.id).where(ActivityData.source_id == other_source_id)) is None
    engine.dispose()


def test_mcp_backend_rejects_cross_tenant_or_overlapping_activity():
    engine, (_, source_id, _, other_source_id, _, _) = _fixture()
    backend = _backend(engine)

    async def run():
        with pytest.raises(ToolError, match="no pertenece"):
            await backend.create_activity(
                _principal(1), "mcp-key-cross-tenant-01", other_source_id,
                date(2025, 1, 1), date(2025, 1, 31), 1, "kWh", "Estimación", None, "",
            )
        await backend.create_activity(
            _principal(1), "mcp-key-activity-0002", source_id,
            date(2025, 1, 1), date(2025, 1, 31), 1, "kWh", "Estimación", None, "",
        )
        with pytest.raises(ToolError, match="se cruza"):
            await backend.create_activity(
                _principal(1), "mcp-key-activity-0003", source_id,
                date(2025, 1, 15), date(2025, 2, 15), 1, "kWh", "Estimación", None, "",
            )

    asyncio.run(run())
    engine.dispose()


def test_mcp_backend_uploads_validated_document_for_review_and_associates_activity():
    engine, (_, source_id, _, _, _, _) = _fixture()
    storage = _Storage()
    backend = _backend(engine, storage)
    principal = _principal(1)

    evidence = asyncio.run(backend.upload_evidence(
        principal, "mcp-key-upload-000001", "sharepoint:doc-1", 1, source_id,
        date(2025, 1, 1), date(2025, 1, 31), "demo only",
    ))
    activity = asyncio.run(backend.create_activity(
        principal, "mcp-key-activity-0004", source_id,
        date(2025, 1, 1), date(2025, 1, 31), 1200, "kWh", "Factura", evidence["evidence_id"], "",
    ))

    assert evidence["status"] == "Cargado"
    assert activity["status"] == "En revisión"
    with Session(engine) as session:
        record = session.scalar(select(ActivityData).where(ActivityData.source_id == source_id))
        assert record.evidence_id == evidence["evidence_id"]
    assert len(storage.files) == 1
    engine.dispose()


def test_mcp_backend_persists_request_response_without_closing_request():
    engine, (_, _, _, _, request_id, _) = _fixture()
    backend = _backend(engine)

    result = asyncio.run(backend.respond_to_request(
        _principal(1), "mcp-key-reply-0000001", request_id,
        "Adjuntamos el consolidado solicitado.", None,
    ))

    assert result["request_closed"] is False
    assert result["status"] == "En revisión"
    with Session(engine) as session:
        request = session.get(DataRequest, request_id)
        response = session.scalar(select(DataRequestResponse).where(DataRequestResponse.request_id == request_id))
        assert request.status == "En revisión"
        assert response.organization_id == 1
        assert response.user_id == 1
        assert response.actor_id == "codex-demo"
        assert response.response == "Adjuntamos el consolidado solicitado."
    engine.dispose()


def test_mcp_backend_rejects_cross_tenant_or_closed_request_responses():
    engine, (_, _, _, _, request_id, other_request_id) = _fixture()
    backend = _backend(engine)

    async def run():
        with pytest.raises(ToolError, match="no pertenece"):
            await backend.respond_to_request(
                _principal(1), "mcp-key-reply-0000002", other_request_id, "No debe filtrarse", None
            )
        with Session(engine) as session:
            item = session.get(DataRequest, request_id)
            item.status = "Cerrada con pendientes"
            session.commit()
        with pytest.raises(ToolError, match="debe reabrirla"):
            await backend.respond_to_request(
                _principal(1), "mcp-key-reply-0000003", request_id, "Solicitud cerrada", None
            )

    asyncio.run(run())
    engine.dispose()
