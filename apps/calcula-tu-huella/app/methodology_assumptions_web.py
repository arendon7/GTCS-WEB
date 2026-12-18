from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi import Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .database import (
    ActivityData, AssumptionEvent, AssumptionImprovement, EmissionSource, Facility,
    Inventory, InventoryFacility, MethodologicalAssumption, add_audit, get_db,
)
from .services.assumption_invalidation import invalidate_for_approved_assumption


def recommend_impact(*, affects_boundary: bool, affects_emissions: bool, affects_factor: bool, affects_uncertainty: bool) -> tuple[str, str]:
    """Explainable first-pass triage; a professional may override with a reason."""
    if affects_boundary or affects_emissions:
        return "Alto", "Puede cambiar límites o cuantificación de emisiones."
    if affects_factor or affects_uncertainty:
        return "Medio", "Puede cambiar representatividad del factor o incertidumbre."
    return "Bajo", "No se indicó efecto directo en límites, emisiones, factor o incertidumbre."


def _parse_optional_date(value: str) -> date | None:
    if not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise HTTPException(400, "Fecha inválida") from exc


def _record_event(session: Session, row: MethodologicalAssumption, actor: str, action: str, before: str, after: str, note: str = "") -> None:
    session.add(AssumptionEvent(
        assumption_id=row.id, organization_id=row.organization_id, actor_email=actor,
        action=action, from_status=before, to_status=after, note=note,
    ))


def register_methodology_assumption_routes(app, templates, common_context, require_user, ensure_capability, set_flash, get_inventory) -> None:
    @app.get("/metodologia/supuestos")
    def assumption_register_default(session: Session = Depends(get_db), user: dict = Depends(require_user)):
        ensure_capability(user, "view_methodology")
        inventory = get_inventory(session, user)
        return RedirectResponse(f"/inventarios/{inventory.id}/supuestos", status_code=303)

    @app.get("/inventarios/{inventory_id}/supuestos", response_class=HTMLResponse)
    def assumption_register_page(inventory_id: int, request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
        ensure_capability(user, "view_methodology")
        inventory = get_inventory(session, user, inventory_id)
        rows = list(session.scalars(
            select(MethodologicalAssumption)
            .where(MethodologicalAssumption.organization_id == int(user["organization_id"]), MethodologicalAssumption.inventory_id == inventory.id)
            .options(selectinload(MethodologicalAssumption.events), selectinload(MethodologicalAssumption.improvements))
            .order_by(MethodologicalAssumption.created_at.desc(), MethodologicalAssumption.id.desc())
        ))
        sources = list(session.scalars(select(EmissionSource).where(EmissionSource.inventory_id == inventory.id).order_by(EmissionSource.name)))
        facilities = list(session.scalars(
            select(Facility).join(InventoryFacility, InventoryFacility.facility_id == Facility.id)
            .where(InventoryFacility.inventory_id == inventory.id, InventoryFacility.included.is_(True))
            .order_by(Facility.name)
        ))
        inventories = list(session.scalars(
            select(Inventory).where(Inventory.organization_id == int(user["organization_id"]), Inventory.id != inventory.id)
            .order_by(Inventory.base_year, Inventory.id)
        ))
        today = date.today()
        overdue = [item for row in rows for item in row.improvements if item.status != "Completada" and item.due_date < today]
        return templates.TemplateResponse(request=request, name="methodology_assumptions.html", context=common_context(
            request, session, user, "methodology_assumptions", inventory=inventory, rows=rows,
            sources=sources, facilities=facilities, inventories=inventories, today=today, overdue=overdue,
        ))

    @app.post("/inventarios/{inventory_id}/supuestos/nuevo")
    def assumption_create(
        inventory_id: int, request: Request,
        title: str = Form(...), basis: str = Form(...), scope_type: str = Form(...),
        source_id: int = Form(0), activity_data_id: int = Form(0), facility_id: int = Form(0),
        period_start: str = Form(""), period_end: str = Form(""),
        method_reference: str = Form(""), evidence_reference: str = Form(""), limitation: str = Form(""),
        uncertainty_mode: str = Form(...), uncertainty_rationale: str = Form(""),
        agreement_mode: str = Form("No documentada"), agreement_reference: str = Form(""), agreement_date: str = Form(""),
        affects_boundary: bool = Form(False), affects_emissions: bool = Form(False), affects_factor: bool = Form(False), affects_uncertainty: bool = Form(False),
        impact_level: str = Form(""), impact_override_reason: str = Form(""), supersedes_id: int = Form(0),
        session: Session = Depends(get_db), user: dict = Depends(require_user),
    ):
        ensure_capability(user, "manage_methodology_governance")
        inventory = get_inventory(session, user, inventory_id)
        if not title.strip() or not basis.strip():
            raise HTTPException(400, "Indica el supuesto y su fundamento")
        if scope_type not in {"Inventario", "Fuente", "Actividad", "Sede", "Periodo"}:
            raise HTTPException(400, "Alcance inválido")
        if activity_data_id and scope_type != "Actividad":
            raise HTTPException(400, "Solo selecciona una actividad cuando el alcance sea Actividad")
        if uncertainty_mode not in {"Cuantitativa", "Cualitativa", "No cuantificable"}:
            raise HTTPException(400, "Tratamiento de incertidumbre inválido")
        if uncertainty_mode != "Cuantitativa" and not uncertainty_rationale.strip():
            raise HTTPException(400, "Explica la evaluación de incertidumbre cualitativa o por qué no puede cuantificarse")
        if agreement_mode not in {"Reunión documentada", "Confirmación digital", "No documentada", "No aplica"}:
            raise HTTPException(400, "Mecanismo de concertación inválido")
        agreement_day = _parse_optional_date(agreement_date)
        if agreement_mode in {"Reunión documentada", "Confirmación digital"} and not agreement_reference.strip():
            raise HTTPException(400, "Incluye el acta, correo o referencia de confirmación")
        start, end = _parse_optional_date(period_start), _parse_optional_date(period_end)
        if scope_type == "Periodo" and (not start or not end):
            raise HTTPException(400, "El alcance por periodo requiere fecha inicial y final")
        if (start and end and start > end) or (start and start < inventory.start_date) or (end and end > inventory.end_date):
            raise HTTPException(400, "El periodo debe ser coherente y estar dentro del inventario")
        selected_source = None
        selected_activity = None
        selected_facility = None
        if scope_type in {"Fuente", "Actividad"} or source_id:
            selected_source = session.scalar(select(EmissionSource).where(EmissionSource.id == source_id, EmissionSource.inventory_id == inventory.id)) if source_id else None
            if not selected_source:
                raise HTTPException(400, "La fuente debe pertenecer a este inventario")
        if scope_type == "Actividad":
            selected_activity = session.scalar(select(ActivityData).where(ActivityData.id == activity_data_id, ActivityData.source_id == selected_source.id)) if activity_data_id else None
            if not selected_activity:
                raise HTTPException(400, "La actividad debe pertenecer a la fuente y al inventario elegidos")
        if scope_type == "Sede" or facility_id:
            selected_facility = session.scalar(
                select(Facility).join(InventoryFacility, InventoryFacility.facility_id == Facility.id)
                .where(Facility.id == facility_id, Facility.organization_id == inventory.organization_id, InventoryFacility.inventory_id == inventory.id, InventoryFacility.included.is_(True))
            ) if facility_id else None
            if not selected_facility:
                raise HTTPException(400, "La sede debe estar incluida en este inventario y organización")
        previous = session.scalar(select(MethodologicalAssumption).where(
            MethodologicalAssumption.id == supersedes_id,
            MethodologicalAssumption.organization_id == inventory.organization_id,
            MethodologicalAssumption.inventory_id == inventory.id,
        )) if supersedes_id else None
        if supersedes_id and not previous:
            raise HTTPException(400, "La versión previa no pertenece a este inventario")
        if previous and previous.status not in {"Devuelto", "Aprobado con supuestos", "Pendiente de ratificación"}:
            raise HTTPException(409, "Solo una decisión devuelta, aprobada o heredada puede originar una nueva versión")
        recommended, explanation = recommend_impact(
            affects_boundary=affects_boundary, affects_emissions=affects_emissions,
            affects_factor=affects_factor, affects_uncertainty=affects_uncertainty,
        )
        final_impact = impact_level or recommended
        if final_impact not in {"Bajo", "Medio", "Alto"}:
            raise HTTPException(400, "Nivel de impacto inválido")
        if final_impact != recommended and not impact_override_reason.strip():
            raise HTTPException(400, "Justifica el ajuste profesional del impacto recomendado")
        row = MethodologicalAssumption(
            organization_id=inventory.organization_id, inventory_id=inventory.id,
            supersedes_id=previous.id if previous else None, revision=(previous.revision + 1 if previous else 1),
            scope_type=scope_type,
            source_id=selected_source.id if selected_source else None,
            activity_data_id=selected_activity.id if selected_activity else None,
            facility_id=selected_facility.id if selected_facility else None,
            period_start=start, period_end=end, title=title.strip(), basis=basis.strip(),
            method_reference=method_reference.strip(), evidence_reference=evidence_reference.strip(), limitation=limitation.strip(),
            uncertainty_mode=uncertainty_mode, uncertainty_rationale=uncertainty_rationale.strip(),
            agreement_mode=agreement_mode, agreement_reference=agreement_reference.strip(), agreement_date=agreement_day,
            affects_boundary=affects_boundary, affects_emissions=affects_emissions, affects_factor=affects_factor, affects_uncertainty=affects_uncertainty,
            recommended_impact=recommended, impact_reason=explanation, impact_level=final_impact,
            impact_override_reason=impact_override_reason.strip(),
            status="Pendiente de revisión",
            created_by=str(user["email"]),
        )
        session.add(row)
        session.flush()
        _record_event(session, row, str(user["email"]), "CREAR_BORRADOR", "", row.status, f"Nueva versión {row.revision}; el historial previo se conserva." if previous else "")
        add_audit(session, inventory.organization_id, str(user["email"]), "CREAR_BORRADOR", "Supuesto metodológico", row.title, detail=f"Inventario {inventory.base_year} · {row.scope_type} · impacto {row.impact_level}")
        session.commit()
        set_flash(request, "Supuesto enviado a revisión independiente.")
        return RedirectResponse(f"/inventarios/{inventory.id}/supuestos", status_code=303)

    @app.post("/supuestos/{assumption_id}/revisar")
    def assumption_review(
        assumption_id: int, request: Request, decision: str = Form(...), review_notes: str = Form(...),
        session: Session = Depends(get_db), user: dict = Depends(require_user),
    ):
        ensure_capability(user, "review")
        if user.get("role") != "Revisor":
            raise HTTPException(403, "La decisión metodológica requiere el perfil Revisor independiente")
        row = session.scalar(select(MethodologicalAssumption).where(
            MethodologicalAssumption.id == assumption_id,
            MethodologicalAssumption.organization_id == int(user["organization_id"]),
        ))
        if not row:
            raise HTTPException(404, "Supuesto no encontrado")
        if row.created_by.casefold() == str(user["email"]).casefold():
            raise HTTPException(403, "Quien preparó la propuesta no puede aprobarla")
        if row.status not in {"Pendiente de revisión", "Pendiente de ratificación"}:
            raise HTTPException(409, "Esta versión ya tuvo una decisión; crea una nueva para modificarla")
        if row.status == "Pendiente de ratificación" or row.scope_type == "Pendiente de ratificación":
            raise HTTPException(409, "Primero crea una versión con alcance nuevo y ratificado; la propuesta heredada no se activa por sí sola")
        if decision not in {"Aprobar", "Devolver"} or not review_notes.strip():
            raise HTTPException(400, "Selecciona aprobar/devolver y documenta el criterio")
        if decision == "Aprobar" and row.uncertainty_mode == "No cuantificable" and not row.uncertainty_rationale.strip():
            raise HTTPException(400, "La excepción de incertidumbre requiere fundamento y aprobación independiente")
        before = row.status
        row.status = "Aprobado con supuestos" if decision == "Aprobar" else "Devuelto"
        row.reviewed_by = str(user["email"])
        row.reviewed_at = datetime.now(UTC)
        row.review_notes = review_notes.strip()
        _record_event(session, row, str(user["email"]), decision.upper(), before, row.status, row.review_notes)
        add_audit(session, row.organization_id, str(user["email"]), "REVISAR", "Supuesto metodológico", row.title, detail=row.review_notes, previous_value=before, new_value=row.status)
        effects = invalidate_for_approved_assumption(session, row, actor_email=str(user["email"])) if decision == "Aprobar" else {"calculations": 0, "reports": 0}
        session.commit()
        if decision == "Aprobar":
            set_flash(request, f"Supuesto aprobado. {effects['calculations']} componente(s) de cálculo quedaron obsoletos; {effects['reports']} informe(s) guardado(s) requieren una nueva versión. Las instantáneas y archivos anteriores se conservan.")
        else:
            set_flash(request, "Supuesto devuelto; no se invalidaron cálculos ni informes.")
        return RedirectResponse(f"/inventarios/{row.inventory_id}/supuestos", status_code=303)

    @app.post("/supuestos/{assumption_id}/heredar")
    def assumption_carryover(
        assumption_id: int, request: Request, target_inventory_id: int = Form(...),
        session: Session = Depends(get_db), user: dict = Depends(require_user),
    ):
        ensure_capability(user, "manage_methodology_governance")
        original = session.scalar(select(MethodologicalAssumption).where(
            MethodologicalAssumption.id == assumption_id,
            MethodologicalAssumption.organization_id == int(user["organization_id"]),
        ))
        target = session.scalar(select(Inventory).where(Inventory.id == target_inventory_id, Inventory.organization_id == int(user["organization_id"])))
        if not original or not target:
            raise HTTPException(404, "Supuesto o inventario no encontrado")
        if original.status != "Aprobado con supuestos":
            raise HTTPException(409, "Solo se pueden proponer para ratificación supuestos aprobados")
        if target.base_year <= original.inventory.base_year:
            raise HTTPException(400, "El inventario destino debe ser de un año posterior")
        if session.scalar(select(MethodologicalAssumption.id).where(MethodologicalAssumption.inventory_id == target.id, MethodologicalAssumption.supersedes_id == original.id)):
            raise HTTPException(409, "Ya existe una propuesta heredada para este inventario")
        carried = MethodologicalAssumption(
            organization_id=target.organization_id, inventory_id=target.id, supersedes_id=original.id,
            revision=original.revision + 1, scope_type="Pendiente de ratificación", title=original.title,
            basis=original.basis, method_reference=original.method_reference, evidence_reference=original.evidence_reference,
            limitation=f"Propuesta heredada del inventario {original.inventory.base_year}; requiere ratificar alcance, evidencia y aplicabilidad. {original.limitation}".strip(),
            uncertainty_mode=original.uncertainty_mode, uncertainty_rationale=original.uncertainty_rationale,
            agreement_mode="No documentada", agreement_reference="", affects_boundary=original.affects_boundary,
            affects_emissions=original.affects_emissions, affects_factor=original.affects_factor, affects_uncertainty=original.affects_uncertainty,
            recommended_impact=original.recommended_impact, impact_reason=original.impact_reason,
            impact_level=original.impact_level, impact_override_reason=original.impact_override_reason,
            status="Pendiente de ratificación", created_by=str(user["email"]),
        )
        session.add(carried)
        session.flush()
        _record_event(session, carried, str(user["email"]), "HEREDAR_PROPUESTA", "", carried.status, f"Propuesta del inventario {original.inventory.base_year}; sin efecto automático.")
        add_audit(session, target.organization_id, str(user["email"]), "HEREDAR_PROPUESTA", "Supuesto metodológico", carried.title, detail=f"Desde inventario {original.inventory.base_year}; destino {target.base_year}; pendiente de ratificación")
        session.commit()
        set_flash(request, "Supuesto copiado como propuesta pendiente; no se aplica automáticamente al nuevo inventario.")
        return RedirectResponse(f"/inventarios/{target.id}/supuestos", status_code=303)

    @app.post("/supuestos/{assumption_id}/mejoras/nueva")
    def assumption_improvement_create(
        assumption_id: int, request: Request, action: str = Form(...), owner: str = Form(...),
        due_date: str = Form(...), evidence_target: str = Form(""), overdue_justification: str = Form(""),
        session: Session = Depends(get_db), user: dict = Depends(require_user),
    ):
        ensure_capability(user, "manage_methodology_governance")
        row = session.scalar(select(MethodologicalAssumption).where(
            MethodologicalAssumption.id == assumption_id,
            MethodologicalAssumption.organization_id == int(user["organization_id"]),
        ))
        if not row:
            raise HTTPException(404, "Supuesto no encontrado")
        if row.status != "Aprobado con supuestos":
            raise HTTPException(409, "El plan de mejora se vincula a una decisión aprobada")
        due = _parse_optional_date(due_date)
        if not action.strip() or not owner.strip() or not due:
            raise HTTPException(400, "Acción, responsable y fecha son obligatorios")
        if due < date.today() and not overdue_justification.strip():
            raise HTTPException(400, "Una acción vencida requiere justificación y alerta; no bloquea el siguiente inventario")
        improvement = AssumptionImprovement(
            organization_id=row.organization_id, inventory_id=row.inventory_id, assumption_id=row.id,
            action=action.strip(), owner=owner.strip(), due_date=due, evidence_target=evidence_target.strip(),
            overdue_justification=overdue_justification.strip(), created_by=str(user["email"]),
        )
        session.add(improvement)
        add_audit(session, row.organization_id, str(user["email"]), "CREAR", "Plan de mejoramiento", row.title, detail=f"Responsable {owner.strip()} · vence {due.isoformat()}")
        session.commit()
        set_flash(request, "Acción agregada al plan de mejoramiento vinculado.")
        return RedirectResponse(f"/inventarios/{row.inventory_id}/supuestos", status_code=303)

    @app.post("/mejoras/{improvement_id}/actualizar")
    def assumption_improvement_update(
        improvement_id: int, request: Request, status: str = Form(...), overdue_justification: str = Form(""),
        session: Session = Depends(get_db), user: dict = Depends(require_user),
    ):
        ensure_capability(user, "manage_methodology_governance")
        improvement = session.scalar(select(AssumptionImprovement).where(
            AssumptionImprovement.id == improvement_id,
            AssumptionImprovement.organization_id == int(user["organization_id"]),
        ))
        if not improvement:
            raise HTTPException(404, "Acción de mejora no encontrada")
        if status not in {"Pendiente", "En curso", "Completada", "Justificada"}:
            raise HTTPException(400, "Estado inválido")
        late = improvement.due_date < date.today() and status != "Completada"
        if late and not overdue_justification.strip():
            raise HTTPException(400, "La acción vencida requiere justificar la demora")
        before = improvement.status
        improvement.status = status
        if overdue_justification.strip():
            improvement.overdue_justification = overdue_justification.strip()
        improvement.completed_at = datetime.now(UTC) if status == "Completada" else None
        add_audit(session, improvement.organization_id, str(user["email"]), "ACTUALIZAR", "Plan de mejoramiento", str(improvement.id), detail=improvement.overdue_justification, previous_value=before, new_value=status)
        session.commit()
        set_flash(request, "Acción de mejora actualizada; su vencimiento no bloquea el siguiente inventario.")
        return RedirectResponse(f"/inventarios/{improvement.inventory_id}/supuestos", status_code=303)
