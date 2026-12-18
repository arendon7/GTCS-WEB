from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import (
    AssumptionEvent, AssumptionImprovement, Base, ENGINE, Inventory,
    MethodologicalAssumption, SessionLocal, init_db,
)
from app.main import app


def login(client: TestClient, email: str) -> None:
    response = client.post("/login", data={"email": email, "password": "Demo2026!"}, follow_redirects=False)
    assert response.status_code == 303


def make_future_inventory() -> int:
    with SessionLocal() as session:
        base = session.scalar(
            select(Inventory)
            .where(Inventory.organization_id == 1, Inventory.locked.is_(False))
            .order_by(Inventory.id)
        )
        row = Inventory(
            organization_id=base.organization_id, name="Inventario sintético de prueba 2027",
            start_date=date(2027, 1, 1), end_date=date(2027, 12, 31), base_year=2027,
            methodology="GHG Protocol Corporate Standard",
        )
        session.add(row)
        session.commit()
        return row.id


def demo_inventory_id() -> int:
    with SessionLocal() as session:
        inventory = session.scalar(
            select(Inventory)
            .where(Inventory.organization_id == 1, Inventory.locked.is_(False))
            .order_by(Inventory.id)
        )
        assert inventory is not None
        return inventory.id


def reset_demo_database() -> None:
    Base.metadata.drop_all(ENGINE)
    init_db()


def test_assumption_requires_independent_review_and_carries_as_inactive_proposal():
    reset_demo_database()
    with TestClient(app) as client:
        login(client, "consultor@calculatuhuella.local")
        inventory_id = demo_inventory_id()
        page = client.get(f"/inventarios/{inventory_id}/supuestos")
        assert page.status_code == 200
        assert "no cambia automáticamente" in page.text

        created = client.post(f"/inventarios/{inventory_id}/supuestos/nuevo", data={
            "title": "Usar factor nacional disponible",
            "basis": "La empresa no dispone del detalle por gestor; el factor se adopta como supuesto de práctica.",
            "scope_type": "Inventario", "uncertainty_mode": "No cuantificable",
            "uncertainty_rationale": "No se dispone de composición suficiente para cuantificarla.",
            "agreement_mode": "Reunión documentada", "agreement_reference": "Acta sintética 01",
            "agreement_date": "2026-12-17", "affects_factor": "true", "affects_uncertainty": "true",
            "impact_level": "Alto", "impact_override_reason": "El factor cubre la totalidad del subtotal sintético.",
        }, follow_redirects=False)
        assert created.status_code == 303

        with SessionLocal() as session:
            assumption = session.scalar(select(MethodologicalAssumption).where(MethodologicalAssumption.title == "Usar factor nacional disponible"))
            assert assumption.status == "Pendiente de revisión"
            assert assumption.recommended_impact == "Medio"
            assert assumption.impact_level == "Alto"
            assumption_id = assumption.id

        # The person who prepared the proposal cannot review it, even with review capability.
        client.post("/logout")
        login(client, "revisor@calculatuhuella.local")
        reviewed = client.post(f"/supuestos/{assumption_id}/revisar", data={
            "decision": "Aprobar", "review_notes": "Aprobado para el ejercicio; conservar limitaciones en el informe.",
        }, follow_redirects=False)
        assert reviewed.status_code == 303

        with SessionLocal() as session:
            assumption = session.get(MethodologicalAssumption, assumption_id)
            assert assumption.status == "Aprobado con supuestos"
            assert assumption.reviewed_by == "revisor@calculatuhuella.local"
            assert len(list(session.scalars(select(AssumptionEvent).where(AssumptionEvent.assumption_id == assumption_id)))) == 2

        target_id = make_future_inventory()
        client.post("/logout")
        login(client, "consultor@calculatuhuella.local")
        carried = client.post(f"/supuestos/{assumption_id}/heredar", data={"target_inventory_id": target_id}, follow_redirects=False)
        assert carried.status_code == 303
        with SessionLocal() as session:
            proposal = session.scalar(select(MethodologicalAssumption).where(MethodologicalAssumption.inventory_id == target_id))
            assert proposal.status == "Pendiente de ratificación"
            assert proposal.source_id is None and proposal.activity_data_id is None and proposal.facility_id is None
            assert "sin efecto automático" in proposal.events[0].note


def test_only_reviewer_can_approve_and_overdue_improvement_requires_justification():
    reset_demo_database()
    with TestClient(app) as client:
        login(client, "revisor@calculatuhuella.local")
        inventory_id = demo_inventory_id()
        created = client.post(f"/inventarios/{inventory_id}/supuestos/nuevo", data={
            "title": "Criterio cualitativo de práctica", "basis": "Base sintética para prueba de roles.",
            "scope_type": "Inventario", "uncertainty_mode": "Cualitativa",
            "uncertainty_rationale": "La información disponible solo permite una valoración cualitativa.",
            "agreement_mode": "No documentada", "affects_uncertainty": "true",
        }, follow_redirects=False)
        assert created.status_code == 303
        with SessionLocal() as session:
            row = session.scalar(select(MethodologicalAssumption).where(MethodologicalAssumption.title == "Criterio cualitativo de práctica"))
            assumption_id = row.id
        denied = client.post(f"/supuestos/{assumption_id}/revisar", data={"decision": "Aprobar", "review_notes": "autorrevisión"})
        assert denied.status_code == 403

        # Mark a separate item approved as an independent actor, then exercise overdue tracking.
        client.post("/logout")
        login(client, "consultor@calculatuhuella.local")
        draft = client.post(f"/inventarios/{inventory_id}/supuestos/nuevo", data={
            "title": "Supuesto para mejora", "basis": "Base sintética.", "scope_type": "Inventario",
            "uncertainty_mode": "Cuantitativa", "agreement_mode": "No documentada",
        }, follow_redirects=False)
        assert draft.status_code == 303
        with SessionLocal() as session:
            row = session.scalar(select(MethodologicalAssumption).where(MethodologicalAssumption.title == "Supuesto para mejora"))
            other_id = row.id
        client.post("/logout")
        login(client, "revisor@calculatuhuella.local")
        assert client.post(f"/supuestos/{other_id}/revisar", data={"decision": "Aprobar", "review_notes": "Aprobado para prueba."}, follow_redirects=False).status_code == 303
        client.post("/logout")
        login(client, "consultor@calculatuhuella.local")
        improvement = {
            "action": "Solicitar composición y destino de residuos al gestor.", "owner": "Coordinación ambiental",
            "due_date": (date.today() - timedelta(days=1)).isoformat(), "evidence_target": "Certificado mensual del gestor",
        }
        blocked = client.post(f"/supuestos/{other_id}/mejoras/nueva", data=improvement)
        assert blocked.status_code == 400
        improvement["overdue_justification"] = "La empresa aún espera respuesta del gestor."
        saved = client.post(f"/supuestos/{other_id}/mejoras/nueva", data=improvement, follow_redirects=False)
        assert saved.status_code == 303
        page = client.get(f"/inventarios/{inventory_id}/supuestos")
        assert "no bloquea la creación ni el cierre del siguiente inventario" in page.text
        with SessionLocal() as session:
            action = session.scalar(select(AssumptionImprovement).where(AssumptionImprovement.assumption_id == other_id))
            assert action.overdue_justification
