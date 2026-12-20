import asyncio

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.models import MCPOperationAudit
from app.mcp_audit import SQLAlchemyMCPOperationAudit
from app.mcp_contract import MCPPrincipal


def test_mcp_audit_tracks_tenant_tool_and_sizes_without_persisting_payload():
    engine = create_engine("sqlite:///:memory:")
    MCPOperationAudit.__table__.create(engine)
    auditor = SQLAlchemyMCPOperationAudit(lambda: Session(engine))
    principal = MCPPrincipal(organization_id=44, user_id=9, actor_id="claude-code", scopes=frozenset())

    async def operation():
        return {"status": "Cargado", "evidence_id": 17}

    result = asyncio.run(auditor.run(
        principal,
        "upload_evidence",
        {"notes": "CONFIDENTIAL CUSTOMER NOTE", "document_ref": "opaque-doc-id"},
        operation,
        idempotency_key="evidence-demo-key-0001",
    ))

    assert result == {"status": "Cargado", "evidence_id": 17}
    with Session(engine) as session:
        row = session.scalar(select(MCPOperationAudit))
        assert row.organization_id == 44
        assert row.user_id == 9
        assert row.actor_id == "claude-code"
        assert row.tool_name == "upload_evidence"
        assert row.outcome == "Completada"
        assert row.request_bytes > 0 and row.response_bytes > 0
        assert row.idempotency_key_hash
        assert not hasattr(row, "payload_json")
    engine.dispose()


def test_mcp_audit_records_failure_without_exception_text_or_payload():
    engine = create_engine("sqlite:///:memory:")
    MCPOperationAudit.__table__.create(engine)
    auditor = SQLAlchemyMCPOperationAudit(lambda: Session(engine))
    principal = MCPPrincipal(organization_id=45, user_id=10, actor_id="codex", scopes=frozenset())

    async def operation():
        raise RuntimeError("sensitive provider response must not be copied")

    async def run():
        try:
            await auditor.run(principal, "search_enterprise_documents", {"query": "private"}, operation)
        except RuntimeError:
            pass

    asyncio.run(run())
    with Session(engine) as session:
        row = session.scalar(select(MCPOperationAudit))
        assert row.outcome == "Fallida"
        assert row.request_bytes > 0
        assert not hasattr(row, "error_detail")
    engine.dispose()
