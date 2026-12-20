"""Minimal MCP usage audit with no prompt, note, or document content retained."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from time import monotonic
from typing import Awaitable, Callable, Mapping, TypeVar

from sqlalchemy.orm import Session

from .db.models import MCPOperationAudit
from .mcp_contract import MCPPrincipal

T = TypeVar("T")


class SQLAlchemyMCPOperationAudit:
    """Records tool, tenant, actor, outcome and size metrics, never raw content."""

    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    async def run(
        self,
        principal: MCPPrincipal,
        tool_name: str,
        payload: Mapping[str, object],
        operation: Callable[[], Awaitable[T]],
        *,
        idempotency_key: str = "",
    ) -> T:
        started = monotonic()
        request_bytes = len(json.dumps(payload, sort_keys=True, default=str).encode("utf-8"))
        outcome = "Completada"
        response_bytes = 0
        try:
            result = await operation()
            response_bytes = len(json.dumps(result, sort_keys=True, default=str).encode("utf-8"))
            return result
        except Exception:
            outcome = "Fallida"
            raise
        finally:
            key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest() if idempotency_key else ""
            record = MCPOperationAudit(
                organization_id=principal.organization_id,
                user_id=principal.user_id,
                actor_id=principal.actor_id,
                tool_name=tool_name,
                outcome=outcome,
                duration_ms=max(0, round((monotonic() - started) * 1000)),
                request_bytes=request_bytes,
                response_bytes=response_bytes,
                idempotency_key_hash=key_hash,
                created_at=datetime.now(UTC).replace(tzinfo=None),
            )
            with self._session_factory() as session:
                session.add(record)
                session.commit()
