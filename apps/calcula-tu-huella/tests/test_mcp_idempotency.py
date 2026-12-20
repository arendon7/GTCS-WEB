import asyncio
import hashlib
import json

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
import pytest

from app.db.models import MCPIdempotencyRecord
from app.mcp_contract import MCPPrincipal
from app.mcp_idempotency import SQLAlchemyMCPIdempotencyStore
from mcp.server.mcpserver.exceptions import ToolError


def _store(engine):
    return SQLAlchemyMCPIdempotencyStore(lambda: Session(engine))


def _principal(organization_id=1, user_id=7, actor_id="demo-user"):
    return MCPPrincipal(
        organization_id=organization_id,
        user_id=user_id,
        actor_id=actor_id,
        scopes=frozenset({"b2g:activity:write"}),
    )


def test_completed_mcp_write_replays_persisted_result_across_store_instances():
    engine = create_engine("sqlite:///:memory:")
    MCPIdempotencyRecord.__table__.create(engine)
    store = _store(engine)
    calls = []

    async def operation():
        calls.append("called")
        return {"status": "Cargado", "activity_id": 33}

    first = asyncio.run(store.execute(
        _principal(), "submit_activity", "activity-demo-key-0001",
        {"source_id": 5, "value": 100}, operation,
    ))
    replay = asyncio.run(_store(engine).execute(
        _principal(), "submit_activity", "activity-demo-key-0001",
        {"value": 100, "source_id": 5}, operation,
    ))

    assert first == replay == {"status": "Cargado", "activity_id": 33}
    assert calls == ["called"]
    engine.dispose()


def test_mcp_idempotency_key_rejects_changed_payload_and_is_scoped_by_actor():
    engine = create_engine("sqlite:///:memory:")
    MCPIdempotencyRecord.__table__.create(engine)
    store = _store(engine)
    calls = []

    async def operation():
        calls.append("called")
        return {"status": "Cargado"}

    async def run():
        await store.execute(
            _principal(), "submit_activity", "activity-demo-key-0002",
            {"source_id": 5, "value": 100}, operation,
        )
        with pytest.raises(ToolError, match="otro contenido"):
            await store.execute(
                _principal(), "submit_activity", "activity-demo-key-0002",
                {"source_id": 5, "value": 101}, operation,
            )
        await store.execute(
            _principal(actor_id="second-client-user"), "submit_activity", "activity-demo-key-0002",
            {"source_id": 5, "value": 101}, operation,
        )

    asyncio.run(run())
    assert calls == ["called", "called"]
    with Session(engine) as session:
        assert session.scalar(select(MCPIdempotencyRecord.status).where(
            MCPIdempotencyRecord.actor_id == "demo-user"
        )) == "Completada"
        assert session.scalar(select(MCPIdempotencyRecord.id).where(
            MCPIdempotencyRecord.actor_id == "second-client-user"
        )) is not None
    engine.dispose()


def test_uncertain_mcp_write_is_not_automatically_repeated():
    engine = create_engine("sqlite:///:memory:")
    MCPIdempotencyRecord.__table__.create(engine)
    store = _store(engine)
    calls = []

    async def failed_operation():
        calls.append("called")
        raise RuntimeError("network dropped after write")

    async def retry():
        with pytest.raises(ToolError, match="reintento automático"):
            await store.execute(
                _principal(), "upload_evidence", "evidence-demo-key-0003",
                {"document_ref": "demo-document"}, failed_operation,
            )
        with pytest.raises(ToolError, match="reconciliación"):
            await store.execute(
                _principal(), "upload_evidence", "evidence-demo-key-0003",
                {"document_ref": "demo-document"}, failed_operation,
            )

    asyncio.run(retry())
    assert calls == ["called"]
    with Session(engine) as session:
        record = session.scalar(select(MCPIdempotencyRecord))
        assert record.status == "Requiere reconciliación"
    engine.dispose()


def test_in_progress_mcp_key_cannot_start_a_second_parallel_write():
    engine = create_engine("sqlite:///:memory:")
    MCPIdempotencyRecord.__table__.create(engine)
    principal = _principal()
    with Session(engine) as session:
        session.add(MCPIdempotencyRecord(
            organization_id=principal.organization_id,
            user_id=principal.user_id,
            actor_id=principal.actor_id,
            tool_name="submit_activity",
            idempotency_key="activity-demo-key-0004",
            request_hash=hashlib.sha256(
                json.dumps({"source_id": 5}, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            ).hexdigest(),
            status="En curso",
            response_json="",
        ))
        session.commit()
    calls = []

    async def operation():
        calls.append("called")
        return {"status": "Cargado"}

    with pytest.raises(ToolError, match="en curso"):
        asyncio.run(_store(engine).execute(
            principal, "submit_activity", "activity-demo-key-0004",
            {"source_id": 5}, operation,
        ))
    assert calls == []
    engine.dispose()
