import asyncio
from datetime import date, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.models import MCPOperationAudit
from app.mcp_audit import SQLAlchemyMCPOperationAudit
from app.mcp_contract import MCPPrincipal
from app.mcp_usage import SQLAlchemyMCPUsageReader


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


def test_usage_summary_is_tenant_scoped_and_does_not_claim_model_tokens():
    engine = create_engine("sqlite:///:memory:")
    MCPOperationAudit.__table__.create(engine)
    with Session(engine) as session:
        session.add_all([
            MCPOperationAudit(organization_id=44, user_id=9, actor_id="codex", tool_name="submit_activity", outcome="Completada", duration_ms=10, request_bytes=100, response_bytes=40, created_at=datetime(2026, 12, 20, 12)),
            MCPOperationAudit(organization_id=44, user_id=9, actor_id="claude", tool_name="upload_evidence", outcome="Fallida", duration_ms=30, request_bytes=200, response_bytes=0, created_at=datetime(2026, 12, 21, 12)),
            MCPOperationAudit(organization_id=45, user_id=10, actor_id="codex", tool_name="submit_activity", outcome="Completada", duration_ms=5, request_bytes=50, response_bytes=20, created_at=datetime(2026, 12, 21, 12)),
        ])
        session.commit()

    summary = SQLAlchemyMCPUsageReader(lambda: Session(engine)).summarize(
        44, date(2026, 12, 20), date(2026, 12, 22)
    )

    assert summary["operations"] == 2
    assert summary["completed"] == 1
    assert summary["failed"] == 1
    assert summary["request_bytes"] == 300
    assert summary["response_bytes"] == 40
    assert summary["by_tool"] == {"submit_activity": 1, "upload_evidence": 1}
    assert summary["model_tokens"] is None
    assert summary["billing_enabled"] is False
    engine.dispose()
