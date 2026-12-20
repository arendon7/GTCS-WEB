"""Tenant-scoped usage summaries over observable MCP tool calls."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Callable

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .db.models import MCPOperationAudit


class SQLAlchemyMCPUsageReader:
    """Summarize MCP operations for one organization and half-open UTC dates."""

    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    def summarize(self, organization_id: int, start_date: date, end_date: date) -> dict[str, object]:
        if organization_id <= 0:
            raise ValueError("La empresa debe ser válida.")
        if end_date <= start_date:
            raise ValueError("El periodo debe tener al menos un día.")

        start = datetime.combine(start_date, time.min)
        end = datetime.combine(end_date, time.min)
        with self._session_factory() as session:
            totals = session.execute(
                select(
                    func.count(MCPOperationAudit.id),
                    func.sum(case((MCPOperationAudit.outcome == "Completada", 1), else_=0)),
                    func.sum(case((MCPOperationAudit.outcome == "Fallida", 1), else_=0)),
                    func.coalesce(func.sum(MCPOperationAudit.request_bytes), 0),
                    func.coalesce(func.sum(MCPOperationAudit.response_bytes), 0),
                    func.coalesce(func.avg(MCPOperationAudit.duration_ms), 0),
                ).where(
                    MCPOperationAudit.organization_id == organization_id,
                    MCPOperationAudit.created_at >= start,
                    MCPOperationAudit.created_at < end,
                )
            ).one()
            by_tool = session.execute(
                select(MCPOperationAudit.tool_name, func.count(MCPOperationAudit.id))
                .where(
                    MCPOperationAudit.organization_id == organization_id,
                    MCPOperationAudit.created_at >= start,
                    MCPOperationAudit.created_at < end,
                )
                .group_by(MCPOperationAudit.tool_name)
                .order_by(MCPOperationAudit.tool_name)
            ).all()

        return {
            "organization_id": organization_id,
            "start_date": start_date.isoformat(),
            "end_date_exclusive": end_date.isoformat(),
            "operations": int(totals[0] or 0),
            "completed": int(totals[1] or 0),
            "failed": int(totals[2] or 0),
            "request_bytes": int(totals[3] or 0),
            "response_bytes": int(totals[4] or 0),
            "average_duration_ms": round(float(totals[5] or 0), 2),
            "by_tool": {str(name): int(count) for name, count in by_tool},
            "model_tokens": None,
            "billing_enabled": False,
        }
