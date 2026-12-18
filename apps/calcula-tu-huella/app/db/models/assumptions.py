from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base


class MethodologicalAssumption(Base):
    """A scoped, reviewable assumption. Revisions are new rows, never in-place edits."""

    __tablename__ = "methodological_assumptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    inventory_id: Mapped[int] = mapped_column(ForeignKey("inventories.id"), index=True)
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("methodological_assumptions.id"), nullable=True, index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    scope_type: Mapped[str] = mapped_column(String(30), default="Inventario")
    source_id: Mapped[int | None] = mapped_column(ForeignKey("emission_sources.id"), nullable=True, index=True)
    activity_data_id: Mapped[int | None] = mapped_column(ForeignKey("activity_data.id"), nullable=True, index=True)
    facility_id: Mapped[int | None] = mapped_column(ForeignKey("facilities.id"), nullable=True, index=True)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    title: Mapped[str] = mapped_column(String(180))
    basis: Mapped[str] = mapped_column(Text)
    method_reference: Mapped[str] = mapped_column(Text, default="")
    evidence_reference: Mapped[str] = mapped_column(Text, default="")
    limitation: Mapped[str] = mapped_column(Text, default="")
    uncertainty_mode: Mapped[str] = mapped_column(String(30), default="Cuantitativa")
    uncertainty_rationale: Mapped[str] = mapped_column(Text, default="")
    agreement_mode: Mapped[str] = mapped_column(String(40), default="No documentada")
    agreement_reference: Mapped[str] = mapped_column(Text, default="")
    agreement_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    affects_boundary: Mapped[bool] = mapped_column(Boolean, default=False)
    affects_emissions: Mapped[bool] = mapped_column(Boolean, default=False)
    affects_factor: Mapped[bool] = mapped_column(Boolean, default=False)
    affects_uncertainty: Mapped[bool] = mapped_column(Boolean, default=False)
    recommended_impact: Mapped[str] = mapped_column(String(20), default="Bajo")
    impact_reason: Mapped[str] = mapped_column(Text, default="")
    impact_level: Mapped[str] = mapped_column(String(20), default="Bajo")
    impact_override_reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(40), default="Pendiente de revisión", index=True)
    created_by: Mapped[str] = mapped_column(String(180))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    reviewed_by: Mapped[str] = mapped_column(String(180), default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_notes: Mapped[str] = mapped_column(Text, default="")

    inventory: Mapped["Inventory"] = relationship()
    source: Mapped["EmissionSource | None"] = relationship()
    activity_data: Mapped["ActivityData | None"] = relationship()
    facility: Mapped["Facility | None"] = relationship()
    improvements: Mapped[list["AssumptionImprovement"]] = relationship(back_populates="assumption")
    events: Mapped[list["AssumptionEvent"]] = relationship(back_populates="assumption", order_by="AssumptionEvent.id")


class AssumptionEvent(Base):
    __tablename__ = "assumption_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    assumption_id: Mapped[int] = mapped_column(ForeignKey("methodological_assumptions.id"), index=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    actor_email: Mapped[str] = mapped_column(String(180))
    action: Mapped[str] = mapped_column(String(40))
    from_status: Mapped[str] = mapped_column(String(40), default="")
    to_status: Mapped[str] = mapped_column(String(40), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))

    assumption: Mapped[MethodologicalAssumption] = relationship(back_populates="events")


class AssumptionImprovement(Base):
    __tablename__ = "assumption_improvements"

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    inventory_id: Mapped[int] = mapped_column(ForeignKey("inventories.id"), index=True)
    assumption_id: Mapped[int] = mapped_column(ForeignKey("methodological_assumptions.id"), index=True)
    action: Mapped[str] = mapped_column(Text)
    owner: Mapped[str] = mapped_column(String(180))
    due_date: Mapped[date] = mapped_column(Date)
    evidence_target: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="Pendiente", index=True)
    overdue_justification: Mapped[str] = mapped_column(Text, default="")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[str] = mapped_column(String(180))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    assumption: Mapped[MethodologicalAssumption] = relationship(back_populates="improvements")
    inventory: Mapped["Inventory"] = relationship()


class CalculationLifecycleEvent(Base):
    """Append-only provenance for invalidated or superseded calculation snapshots."""

    __tablename__ = "calculation_lifecycle_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    inventory_id: Mapped[int] = mapped_column(ForeignKey("inventories.id"), index=True)
    activity_data_id: Mapped[int] = mapped_column(ForeignKey("activity_data.id"), index=True)
    calculation_id: Mapped[int] = mapped_column(ForeignKey("emission_calculations.id"), index=True)
    assumption_id: Mapped[int | None] = mapped_column(ForeignKey("methodological_assumptions.id"), nullable=True, index=True)
    superseding_calculation_id: Mapped[int | None] = mapped_column(ForeignKey("emission_calculations.id"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40))
    previous_status: Mapped[str] = mapped_column(String(30))
    new_status: Mapped[str] = mapped_column(String(30))
    actor_email: Mapped[str] = mapped_column(String(180))
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC), index=True)
