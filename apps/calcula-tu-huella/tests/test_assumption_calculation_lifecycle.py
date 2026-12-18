from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.calculations import recalculate_source
from app.database import (
    ActivityData, AuditEvent, Base, CalculationLifecycleEvent, EmissionCalculation,
    EmissionSource, ENGINE, Inventory, MethodologicalAssumption, ReportArtifact,
    SessionLocal, init_db,
)
from app.main import app


def login(client: TestClient, email: str) -> None:
    response = client.post("/login", data={"email": email, "password": "Demo2026!"}, follow_redirects=False)
    assert response.status_code == 303


def reset_demo_database() -> None:
    Base.metadata.drop_all(ENGINE)
    init_db()


def _calculation_rows(session, source_id: int) -> list[EmissionCalculation]:
    return list(session.scalars(
        select(EmissionCalculation)
        .join(ActivityData)
        .where(ActivityData.source_id == source_id)
        .order_by(EmissionCalculation.id)
    ))


def test_approved_scoped_assumption_invalidates_only_affected_calculations_and_recalc_keeps_history():
    reset_demo_database()
    with SessionLocal() as session:
        inventory = session.scalar(select(Inventory).where(Inventory.organization_id == 1, Inventory.locked.is_(False)).order_by(Inventory.id))
        sources = list(session.scalars(select(EmissionSource).where(EmissionSource.inventory_id == inventory.id).order_by(EmissionSource.id)))
        candidates = [source for source in sources if source.category != "Datos específicos de proveedores" and source.activity_records and source.factor_assignments]
        assert len(candidates) >= 2
        affected, unrelated = candidates[:2]
        for source in (affected, unrelated):
            recalculate_source(session, source)
        session.commit()
        affected_source_id, unrelated_source_id, inventory_id = affected.id, unrelated.id, inventory.id
        prior_emissions = affected.emissions
        rows_before = _calculation_rows(session, affected.id)
        active_ids_before = {row.id for row in rows_before if row.status in {"Calculado", "Con alerta"}}
        replaced_ids_before = {row.id for row in rows_before if row.status == "Reemplazado"}
        prior_count = len(active_ids_before)
        assert prior_count > 0
        artifact = ReportArtifact(
            inventory_id=inventory.id, report_type="Informe técnico", version="1.0",
            status="Aprobado", file_name="tecnico-sintetico.pdf", stored_name="reportes/tecnico-sintetico.pdf",
            generated_by="consultor@calculatuhuella.local",
        )
        session.add(artifact)
        session.commit()
        artifact_id = artifact.id

    with TestClient(app) as client:
        login(client, "consultor@calculatuhuella.local")
        created = client.post(f"/inventarios/{inventory_id}/supuestos/nuevo", data={
            "title": "Supuesto de prueba por fuente",
            "basis": "Se adopta criterio documentado para esta fuente sintética.",
            "scope_type": "Fuente", "source_id": str(affected_source_id),
            "uncertainty_mode": "Cualitativa", "uncertainty_rationale": "No hay base suficiente para cuantificar en este caso sintético.",
            "agreement_mode": "Confirmación digital", "agreement_reference": "Confirmación sintética 2026-01",
            "agreement_date": date.today().isoformat(), "affects_factor": "true",
        }, follow_redirects=False)
        assert created.status_code == 303
        with SessionLocal() as session:
            assumption = session.scalar(select(MethodologicalAssumption).where(MethodologicalAssumption.title == "Supuesto de prueba por fuente"))
            assumption_id = assumption.id

        client.post("/logout")
        login(client, "revisor@calculatuhuella.local")
        approved = client.post(f"/supuestos/{assumption_id}/revisar", data={
            "decision": "Aprobar", "review_notes": "Aprobado dentro del alcance de la fuente indicada.",
        }, follow_redirects=False)
        assert approved.status_code == 303
        assert client.get(f"/reportes/{artifact_id}/descargar").status_code == 409
        assert client.post(f"/reportes/{artifact_id}/aprobar", follow_redirects=False).status_code == 409

    with SessionLocal() as session:
        affected_rows = _calculation_rows(session, affected_source_id)
        unrelated_rows = _calculation_rows(session, unrelated_source_id)
        assert affected_rows
        assert all(row.status == "Obsoleto" for row in affected_rows if row.id in active_ids_before)
        assert {row.id for row in affected_rows if row.status == "Reemplazado"} == replaced_ids_before
        assert any(row.status in {"Calculado", "Con alerta"} for row in unrelated_rows)
        assert session.get(ReportArtifact, artifact_id).status == "Desactualizado"
        assert session.scalar(select(AuditEvent.id).where(
            AuditEvent.entity_type == "Informe", AuditEvent.action == "MARCAR_DESACTUALIZADO",
        )) is not None
        assert sum(row.co2e_kg for row in affected_rows) > 0  # snapshot values remain available
        source = session.get(EmissionSource, affected_source_id)
        assert source.emissions == 0
        historical_ids = {row.id for row in affected_rows}
        result = recalculate_source(session, source)
        session.commit()
        assert result["emissions"] == prior_emissions
        rows_after = _calculation_rows(session, affected_source_id)
        assert historical_ids.issubset({row.id for row in rows_after})
        assert sum(row.status in {"Calculado", "Con alerta"} for row in rows_after) == prior_count
        assert sum(row.status == "Obsoleto" for row in rows_after) == prior_count
        assert {row.id for row in rows_after if row.status == "Reemplazado"} == replaced_ids_before
        lifecycle = list(session.scalars(select(CalculationLifecycleEvent).where(CalculationLifecycleEvent.assumption_id == assumption_id)))
        assert sum(event.event_type == "INVALIDADO_POR_SUPUESTO" for event in lifecycle) == prior_count
        assert sum(event.event_type == "RECALCULO_POST_INVALIDACION" for event in lifecycle) == prior_count
        assert all(event.superseding_calculation_id is not None for event in lifecycle if event.event_type == "RECALCULO_POST_INVALIDACION")
        history_count = len(rows_after)
        lifecycle_count = len(lifecycle)
        recalculate_source(session, source)
        session.commit()
        assert len(_calculation_rows(session, affected_source_id)) == history_count
        lifecycle_after_second_recalc = list(session.scalars(select(CalculationLifecycleEvent).where(
            CalculationLifecycleEvent.assumption_id == assumption_id,
        )))
        assert len(lifecycle_after_second_recalc) == lifecycle_count


def test_approved_governance_only_assumption_does_not_invalidate_calculations():
    reset_demo_database()
    with SessionLocal() as session:
        inventory = session.scalar(select(Inventory).where(Inventory.organization_id == 1, Inventory.locked.is_(False)).order_by(Inventory.id))
        source = session.scalar(select(EmissionSource).where(EmissionSource.inventory_id == inventory.id, EmissionSource.category != "Datos específicos de proveedores").order_by(EmissionSource.id))
        recalculate_source(session, source)
        session.commit()
        inventory_id, source_id = inventory.id, source.id

    with TestClient(app) as client:
        login(client, "consultor@calculatuhuella.local")
        created = client.post(f"/inventarios/{inventory_id}/supuestos/nuevo", data={
            "title": "Nota metodológica sin efecto numérico",
            "basis": "Aclaración documental para el ejercicio sintético.",
            "scope_type": "Fuente", "source_id": str(source_id),
            "uncertainty_mode": "Cualitativa", "uncertainty_rationale": "La nota no modifica valores, factores ni incertidumbre.",
            "agreement_mode": "No aplica",
        }, follow_redirects=False)
        assert created.status_code == 303
        with SessionLocal() as session:
            assumption_id = session.scalar(select(MethodologicalAssumption.id).where(MethodologicalAssumption.title == "Nota metodológica sin efecto numérico"))
        client.post("/logout")
        login(client, "revisor@calculatuhuella.local")
        approved = client.post(f"/supuestos/{assumption_id}/revisar", data={
            "decision": "Aprobar", "review_notes": "Aprobado como aclaración documental sin efecto cuantitativo.",
        }, follow_redirects=False)
        assert approved.status_code == 303

    with SessionLocal() as session:
        rows = _calculation_rows(session, source_id)
        assert any(row.status in {"Calculado", "Con alerta"} for row in rows)
        assert not any(row.status == "Obsoleto" for row in rows)
        assert session.scalar(select(CalculationLifecycleEvent.id).where(CalculationLifecycleEvent.assumption_id == assumption_id)) is None
