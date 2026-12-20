"""Persistent, fail-closed idempotency for MCP writes.

The business operation receives the same key so its own transaction can enforce
deduplication too. This store caches completed results and prevents concurrent
or uncertain retries from silently running the operation a second time.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Awaitable, Callable, Mapping

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db.models import MCPIdempotencyRecord
from .mcp_contract import MCPPrincipal
from mcp.server.mcpserver.exceptions import ToolError


class SQLAlchemyMCPIdempotencyStore:
    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    async def execute(
        self,
        principal: MCPPrincipal,
        tool_name: str,
        idempotency_key: str,
        payload: Mapping[str, object],
        operation: Callable[[], Awaitable[dict[str, object]]],
    ) -> dict[str, object]:
        request_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        request_hash = hashlib.sha256(request_json.encode("utf-8")).hexdigest()
        scope = {
            "organization_id": principal.organization_id,
            "user_id": principal.user_id,
            "actor_id": principal.actor_id,
            "tool_name": tool_name,
            "idempotency_key": idempotency_key,
        }

        claimed_here = False
        with self._session_factory() as session:
            record = session.scalar(
                select(MCPIdempotencyRecord).filter_by(**scope)
            )
            if record is None:
                now = datetime.now(UTC).replace(tzinfo=None)
                record = MCPIdempotencyRecord(
                    **scope,
                    request_hash=request_hash,
                    status="En curso",
                    created_at=now,
                    updated_at=now,
                )
                session.add(record)
                try:
                    session.commit()
                    claimed_here = True
                except IntegrityError:
                    # A concurrent request claimed this scoped key first.
                    session.rollback()
                    record = session.scalar(
                        select(MCPIdempotencyRecord).filter_by(**scope)
                    )
                    if record is None:
                        raise ToolError("No se pudo reservar la clave MCP; vuelve a intentar con la misma clave.")
            if record.request_hash != request_hash:
                raise ToolError("La clave de idempotencia ya se usó con otro contenido.")
            if record.status == "Completada":
                try:
                    result = json.loads(record.response_json)
                except (TypeError, json.JSONDecodeError) as exc:
                    raise ToolError("La respuesta guardada para esta clave no se puede reproducir.") from exc
                if not isinstance(result, dict):
                    raise ToolError("La respuesta guardada para esta clave tiene un formato inválido.")
                return result
            if record.status != "En curso":
                raise ToolError("La escritura anterior requiere reconciliación; no se repetirá automáticamente.")
            if not claimed_here:
                raise ToolError("La escritura con esta clave ya está en curso; no se repetirá en paralelo.")
            record_id = record.id

        try:
            result = await operation()
            response_json = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        except Exception as exc:
            self._set_status(record_id, "Requiere reconciliación")
            raise ToolError(
                "La escritura no confirmó su resultado; se bloqueó el reintento automático por seguridad."
            ) from exc

        with self._session_factory() as session:
            record = session.get(MCPIdempotencyRecord, record_id)
            if record is None or record.status != "En curso":
                raise ToolError("Se perdió la reserva de idempotencia antes de guardar la respuesta.")
            record.response_json = response_json
            record.status = "Completada"
            record.updated_at = datetime.now(UTC).replace(tzinfo=None)
            session.commit()
        return result

    def _set_status(self, record_id: int, status: str) -> None:
        with self._session_factory() as session:
            record = session.get(MCPIdempotencyRecord, record_id)
            if record is None:
                return
            record.status = status
            record.updated_at = datetime.now(UTC).replace(tzinfo=None)
            session.commit()
