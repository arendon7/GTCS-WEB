from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import (
    ActivityData, CalculationLifecycleEvent, EmissionCalculation, EmissionSource,
    Inventory, MethodologicalAssumption, ReportArtifact, add_audit,
)
from ..accounting import RESULT_CALCULATION_STATUSES
def assumption_affects_calculation(assumption: MethodologicalAssumption) -> bool:
    return any((assumption.affects_boundary, assumption.affects_emissions, assumption.affects_factor, assumption.affects_uncertainty))


def invalidate_for_approved_assumption(
    session: Session,
    assumption: MethodologicalAssumption,
    *,
    actor_email: str,
) -> dict[str, int]:
    """Invalidate only in-scope current calculations and mark saved reports stale.

    Calculation rows remain as immutable value/formula snapshots. Only their lifecycle
    status changes; a separate event records who invalidated them and why.
    """
    if assumption.status != "Aprobado con supuestos":
        return {"calculations": 0, "reports": 0}

    invalidated = 0
    if assumption_affects_calculation(assumption):
        statement = (
            select(ActivityData, EmissionSource)
            .join(EmissionSource, EmissionSource.id == ActivityData.source_id)
            .where(EmissionSource.inventory_id == assumption.inventory_id)
        )
        if assumption.scope_type == "Fuente":
            statement = statement.where(EmissionSource.id == assumption.source_id)
        elif assumption.scope_type == "Actividad":
            statement = statement.where(ActivityData.id == assumption.activity_data_id)
        elif assumption.scope_type == "Sede":
            statement = statement.where(EmissionSource.facility_id == assumption.facility_id)
        elif assumption.scope_type not in {"Inventario", "Periodo"}:
            return {"calculations": 0, "reports": 0}
        if assumption.period_start:
            statement = statement.where(ActivityData.period_end >= assumption.period_start)
        if assumption.period_end:
            statement = statement.where(ActivityData.period_start <= assumption.period_end)

        affected_sources: dict[int, EmissionSource] = {}
        for activity, source in session.execute(statement):
            affected_sources[source.id] = source
            calculations = list(session.scalars(select(EmissionCalculation).where(
                EmissionCalculation.activity_data_id == activity.id,
                EmissionCalculation.status.notin_(("Obsoleto", "Reemplazado")),
            )))
            for calculation in calculations:
                previous_status = calculation.status
                calculation.status = "Obsoleto"
                reason = f"Invalidado por supuesto metodológico #{assumption.id}: {assumption.title}."
                calculation.warning = f"{calculation.warning} {reason}".strip()
                session.add(CalculationLifecycleEvent(
                    organization_id=assumption.organization_id,
                    inventory_id=assumption.inventory_id,
                    activity_data_id=activity.id,
                    calculation_id=calculation.id,
                    assumption_id=assumption.id,
                    event_type="INVALIDADO_POR_SUPUESTO",
                    previous_status=previous_status,
                    new_status="Obsoleto",
                    actor_email=actor_email,
                    detail=reason,
                ))
                invalidated += 1
        # SessionLocal disables autoflush in production; persist status changes
        # inside the transaction before querying the remaining live subtotal.
        session.flush()
        for source in affected_sources.values():
            current_values = session.scalars(select(EmissionCalculation.co2e_kg).join(ActivityData).where(
                ActivityData.source_id == source.id,
                EmissionCalculation.status.in_(RESULT_CALCULATION_STATUSES),
            )).all()
            source.emissions = round(sum(current_values) / 1000, 6)

    reports = list(session.scalars(select(ReportArtifact).join(Inventory).where(
        ReportArtifact.inventory_id == assumption.inventory_id,
        Inventory.organization_id == assumption.organization_id,
        ReportArtifact.status.in_(("Generado", "Borrador", "Aprobado")),
    )))
    for artifact in reports:
        previous = artifact.status
        artifact.status = "Desactualizado"
        add_audit(
            session, assumption.organization_id, actor_email, "MARCAR_DESACTUALIZADO",
            "Informe", artifact.report_type,
            detail=f"Supuesto metodológico #{assumption.id} aprobado; el archivo almacenado se conserva, pero requiere nueva versión.",
            previous_value=previous, new_value="Desactualizado",
        )
    return {"calculations": invalidated, "reports": len(reports)}


def record_superseded_calculation(
    session: Session,
    *,
    organization_id: int,
    inventory_id: int,
    activity_data_id: int,
    old: EmissionCalculation,
    new: EmissionCalculation | None,
    actor_email: str,
) -> None:
    previous_status = old.status
    old.status = "Reemplazado"
    session.add(CalculationLifecycleEvent(
        organization_id=organization_id,
        inventory_id=inventory_id,
        activity_data_id=activity_data_id,
        calculation_id=old.id,
        superseding_calculation_id=new.id if new else None,
        event_type="REEMPLAZADO_POR_RECALCULO",
        previous_status=previous_status,
        new_status="Reemplazado",
        actor_email=actor_email,
        detail=(f"Sustituido por el cálculo #{new.id}; la instantánea anterior se conserva en el historial."
                if new else "El factor ya no genera un componente activo; se conserva la instantánea anterior en el historial."),
    ))


def link_invalidated_calculation_to_recalculation(
    session: Session,
    *,
    organization_id: int,
    inventory_id: int,
    activity_data_id: int,
    old: EmissionCalculation,
    new: EmissionCalculation,
    actor_email: str,
    assumption_id: int | None = None,
) -> None:
    session.add(CalculationLifecycleEvent(
        organization_id=organization_id,
        inventory_id=inventory_id,
        activity_data_id=activity_data_id,
        calculation_id=old.id,
        assumption_id=assumption_id,
        superseding_calculation_id=new.id,
        event_type="RECALCULO_POST_INVALIDACION",
        previous_status="Obsoleto",
        new_status="Obsoleto",
        actor_email=actor_email,
        detail=f"Cálculo nuevo #{new.id} generado tras recalcular el registro; la instantánea invalidada permanece disponible.",
    ))
