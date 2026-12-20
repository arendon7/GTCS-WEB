"""Tenant-scoped MCP adapter over Back 2 Green inventory and evidence models.

The Microsoft 365 provider is injected and must already enforce the company's
delegated connection. Opaque document references are never treated as URLs.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from .calculations import recalculate_source
from .database import add_audit, refresh_progress
from .db.models import ActivityData, DataRequest, DataRequestResponse, EmissionSource, EvidenceDocument, Inventory
from .mcp_contract import DocumentProvider, MCPPrincipal
from .security import validate_upload_bytes
from .storage import StorageError, StorageService
from mcp.server.mcpserver.exceptions import ToolError

ALLOWED_UNITS = frozenset({"kWh", "MWh", "L", "gal", "m³", "kg", "t", "km", "t·km", "pasajero·km", "COP", "unidad", "servicio anual", "tCO₂e"})
DATA_ORIGINS = frozenset({"Medición directa", "Factura", "Registro operativo", "Registro contable", "Información de proveedor", "Certificado", "Encuesta", "Estimación"})
ALLOWED_EXTENSIONS = frozenset({".pdf", ".xlsx", ".xls", ".csv", ".jpg", ".jpeg", ".png"})


@dataclass(frozen=True)
class ProviderDocument:
    reference: str
    name: str
    content: bytes
    content_type: str
    document_type: str = "Documento de soporte"
    period_label: str = ""


class MCPDocumentProvider(Protocol):
    async def search(
        self, principal: MCPPrincipal, provider: DocumentProvider, query: str,
        period_start: date | None, period_end: date | None, limit: int,
    ) -> list[dict[str, object]]: ...

    async def download(
        self, principal: MCPPrincipal, provider: DocumentProvider, document_ref: str,
    ) -> ProviderDocument: ...


class SQLAlchemyMCPToolBackend:
    """Reuses core app models and calculations while rechecking tenant ownership."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        document_provider: MCPDocumentProvider,
        storage: StorageService,
        *,
        max_upload_size: int,
    ):
        self._session_factory = session_factory
        self._document_provider = document_provider
        self._storage = storage
        self._max_upload_size = max_upload_size

    async def list_sources(self, principal: MCPPrincipal) -> list[dict[str, object]]:
        with self._session_factory() as session:
            rows = session.execute(
                select(EmissionSource, Inventory)
                .join(Inventory, EmissionSource.inventory_id == Inventory.id)
                .where(
                    Inventory.organization_id == principal.organization_id,
                    EmissionSource.included.is_(True),
                )
                .order_by(Inventory.id, EmissionSource.name)
            ).all()
            return [
                {
                    "inventory_id": inventory.id,
                    "inventory_name": inventory.name,
                    "source_id": source.id,
                    "name": source.name,
                    "scope": source.scope,
                    "category": source.category,
                    "unit": source.preferred_unit,
                    "status": source.status,
                }
                for source, inventory in rows
            ]

    async def search_documents(
        self,
        principal: MCPPrincipal,
        provider: DocumentProvider,
        query: str,
        period_start: date | None,
        period_end: date | None,
        limit: int,
    ) -> list[dict[str, object]]:
        if period_start and period_end and period_end < period_start:
            raise ToolError("El periodo final no puede preceder al inicial.")
        rows = await self._document_provider.search(
            principal, provider, query, period_start, period_end, limit
        )
        # Whitelist metadata: no provider payloads, download URLs, or content.
        allowed = {"document_ref", "name", "modified_at", "period_start", "period_end", "content_type", "size_bytes"}
        return [{key: value for key, value in row.items() if key in allowed} for row in rows[:limit]]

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
    ) -> dict[str, object]:
        if period_end < period_start:
            raise ToolError("El periodo final no puede preceder al inicial.")
        with self._session_factory() as session:
            inventory, source = self._editable_source(session, principal, inventory_id, source_id)
            if period_start < inventory.start_date or period_end > inventory.end_date:
                raise ToolError("El periodo de evidencia queda fuera del inventario.")

        provider_name = self._provider_for_reference(document_ref)
        document = await self._document_provider.download(principal, provider_name, document_ref)
        if document.reference != document_ref:
            raise ToolError("El proveedor devolvió un documento distinto al seleccionado.")
        filename = self._safe_filename(document.name)
        if Path(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
            raise ToolError("El tipo de archivo no está permitido.")
        if not document.content or len(document.content) > self._max_upload_size:
            raise ToolError("El archivo está vacío o supera el límite de tamaño.")
        valid, message, detected_mime = validate_upload_bytes(
            filename, document.content, document.content_type, set(ALLOWED_EXTENSIONS)
        )
        if not valid:
            raise ToolError(message)

        key = f"uploads/org_{principal.organization_id}/inventory_{inventory_id}/mcp_{secrets.token_hex(12)}_{filename}"
        stored_key = self._storage.put_bytes(key, document.content, detected_mime)
        try:
            with self._session_factory() as session:
                inventory, source = self._editable_source(session, principal, inventory_id, source_id)
                evidence = EvidenceDocument(
                    inventory_id=inventory.id,
                    source_id=source.id,
                    name=filename,
                    stored_name=stored_key,
                    document_type=document.document_type[:80],
                    source_name=source.name,
                    period_label=document.period_label or f"{period_start.isoformat()} a {period_end.isoformat()}",
                    status="Cargado",
                    uploaded_by=f"MCP:{principal.actor_id}"[:120],
                    file_size=len(document.content),
                    sha256=hashlib.sha256(document.content).hexdigest(),
                    notes=notes.strip(),
                )
                session.add(evidence)
                session.flush()
                add_audit(
                    session, principal.organization_id, f"mcp:{principal.actor_id}",
                    "CARGAR", "Evidencia", evidence.name,
                    f"Carga MCP a la fuente {source.name}; queda pendiente de revisión.",
                )
                session.commit()
                return {
                    "evidence_id": evidence.id,
                    "inventory_id": inventory.id,
                    "source_id": source.id,
                    "sha256": evidence.sha256,
                    "status": evidence.status,
                }
        except Exception:
            try:
                self._storage.delete(stored_key)
            except StorageError:
                pass
            raise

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
    ) -> dict[str, object]:
        if period_end < period_start:
            raise ToolError("El periodo final no puede preceder al inicial.")
        if unit not in ALLOWED_UNITS or origin not in DATA_ORIGINS:
            raise ToolError("La unidad o el origen del dato no están permitidos.")
        with self._session_factory() as session:
            source = session.scalar(
                select(EmissionSource).join(Inventory).where(
                    EmissionSource.id == source_id,
                    EmissionSource.included.is_(True),
                    Inventory.organization_id == principal.organization_id,
                )
            )
            if source is None:
                raise ToolError("La fuente no pertenece a una fuente incluida de esta empresa.")
            inventory = session.get(Inventory, source.inventory_id)
            if inventory is None or inventory.locked or inventory.status == "Cerrado":
                raise ToolError("El inventario no existe o está cerrado e inmutable.")
            if period_start < inventory.start_date or period_end > inventory.end_date:
                raise ToolError("El periodo queda fuera del inventario.")
            collision = session.scalar(select(ActivityData.id).where(
                ActivityData.source_id == source.id,
                ActivityData.period_start <= period_end,
                ActivityData.period_end >= period_start,
            ))
            if collision is not None:
                raise ToolError("Ya existe un registro que se cruza con la fuente y el periodo.")
            evidence = session.get(EvidenceDocument, evidence_id) if evidence_id else None
            if evidence_id and (
                evidence is None or evidence.inventory_id != inventory.id or evidence.source_id not in {None, source.id}
            ):
                raise ToolError("La evidencia no pertenece a esta fuente e inventario.")

            estimated = origin == "Estimación"
            quality = "C" if estimated else "B"
            if origin == "Medición directa" and evidence is not None:
                quality = "A"
            record = ActivityData(
                source_id=source.id,
                evidence_id=evidence.id if evidence else None,
                period_start=period_start,
                period_end=period_end,
                value=value,
                unit=unit,
                data_origin=origin,
                quality_level=quality,
                is_estimated=estimated,
                notes=notes.strip(),
                status="En revisión",
                created_by=f"mcp:{principal.actor_id}"[:180],
            )
            session.add(record)
            session.flush()
            recalculate_source(session, source)
            refresh_progress(session, inventory)
            add_audit(
                session, principal.organization_id, f"mcp:{principal.actor_id}",
                "CARGAR", "Dato de actividad", source.name,
                f"Registro MCP {record.id} · {record.value:g} {record.unit}; enviado a revisión independiente.",
            )
            session.commit()
            return {
                "activity_id": record.id,
                "inventory_id": inventory.id,
                "source_id": source.id,
                "status": record.status,
                "quality_level": record.quality_level,
            }

    async def respond_to_request(
        self,
        principal: MCPPrincipal,
        idempotency_key: str,
        request_id: int,
        response: str,
        evidence_id: int | None,
    ) -> dict[str, object]:
        with self._session_factory() as session:
            request = session.scalar(
                select(DataRequest).join(Inventory).where(
                    DataRequest.id == request_id,
                    Inventory.organization_id == principal.organization_id,
                )
            )
            if request is None:
                raise ToolError("La solicitud no pertenece a esta empresa.")
            inventory = session.get(Inventory, request.inventory_id)
            if inventory is None or inventory.locked or inventory.status == "Cerrado":
                raise ToolError("El inventario está cerrado e inmutable.")
            if request.status in {"Completado", "Cerrada con pendientes"}:
                raise ToolError("La solicitud está cerrada; Administración o Consultoría debe reabrirla antes de responder.")
            evidence = session.get(EvidenceDocument, evidence_id) if evidence_id else None
            if evidence_id and (
                evidence is None or evidence.inventory_id != inventory.id
                or (request.source_id is not None and evidence.source_id not in {None, request.source_id})
            ):
                raise ToolError("La evidencia vinculada no corresponde a esta solicitud.")
            item = DataRequestResponse(
                organization_id=principal.organization_id,
                request_id=request.id,
                evidence_id=evidence.id if evidence else None,
                user_id=principal.user_id,
                actor_id=principal.actor_id,
                response=response.strip(),
            )
            session.add(item)
            request.status = "En revisión"
            session.flush()
            add_audit(
                session, principal.organization_id, f"mcp:{principal.actor_id}",
                "RESPONDER", "Solicitud", request.title,
                f"Se recibió respuesta MCP #{item.id}; la solicitud sigue abierta para revisión del equipo.",
            )
            session.commit()
            return {
                "response_id": item.id,
                "request_id": request.id,
                "status": request.status,
                "request_closed": False,
            }

    def _editable_source(
        self, session: Session, principal: MCPPrincipal, inventory_id: int, source_id: int
    ) -> tuple[Inventory, EmissionSource]:
        inventory = session.scalar(select(Inventory).where(
            Inventory.id == inventory_id,
            Inventory.organization_id == principal.organization_id,
        ))
        source = session.scalar(select(EmissionSource).where(
            EmissionSource.id == source_id,
            EmissionSource.inventory_id == inventory_id,
            EmissionSource.included.is_(True),
        ))
        if inventory is None or source is None:
            raise ToolError("El inventario o la fuente no pertenecen a esta empresa.")
        if inventory.locked or inventory.status == "Cerrado":
            raise ToolError("El inventario está cerrado e inmutable.")
        return inventory, source

    @staticmethod
    def _safe_filename(value: str) -> str:
        base = Path(value).name.strip().replace(" ", "_")
        return re.sub(r"[^A-Za-z0-9._-]", "_", base)[:140] or "documento"

    @staticmethod
    def _provider_for_reference(document_ref: str) -> DocumentProvider:
        # Provider is an opaque capability bound to the caller's authorized M365 connection.
        prefix, separator, reference = document_ref.partition(":")
        if not separator or not reference or prefix not in {"sharepoint", "onedrive", "outlook"}:
            raise ToolError("La referencia debe identificar un documento en un conector autorizado de Microsoft 365.")
        return prefix  # type: ignore[return-value]
