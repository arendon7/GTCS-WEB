Warning: truncated output (original token count: 63686)
Total output lines: 4328

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import UTC, date, datetime
from io import BytesIO
from pathlib import Path
from urllib.parse import quote_plus

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from openpyxl import Workbook, load_workbook
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .database import (
    ActivityData,
    ActivityIndicator,
    AppUser,
    AuditEvent,
    DataRequest,
    EmissionCalculation,
    EmissionFactor,
    EmissionFactorVersion,
    EmissionSource,
    EmissionTarget,
    ReductionScenario,
    ReductionScenarioAction,
    VerificationFinding,
    EvidenceDocument,
    Facility,
    Gas,
    GWPValue,
    Inventory,
    InventoryFacility,
    InventoryDecision,
    Notification,
    NotificationPreference,
    OrganizationMembership,
    ScheduledAutomation,
    AutomationRun,
    IntegrationConnection,
    IntegrationEvent,
    PlatformSetting,
    MethodologyRelease,
    InventoryMethodologySnapshot,
    ComplianceRequirement,
    ComplianceAssessment,
    DocumentControlRecord,
    CommercialReadinessItem,
    ServicePlan,
    OrganizationSubscription,
    UsageCounter,
    CustomerOnboardingItem,
    SupportTicket,
    BillingInvoice,
    CommercialLead,
    CommercialProposal,
    PaymentTransaction,
    ServiceContract,
    ServiceOrder,
    CollectionAction,
    BillingDocumentRecord,
    CustomerSuccessProfile,
    AccountHealthSnapshot,
    ValueMilestone,
    SuccessCommitment,
    RenewalOpportunity,
    BenchmarkReference,
    ImpactSnapshot,
    ClimateRiskAssessment,
    ClimateRisk,
    ClimateRiskControl,
    ClimateTransitionRoadmap,
    ClimateTransitionAction,
    ClimateScenarioDefinition,
    ClimateDisclosureStatement,
    ClimateDisclosureRequirement,
    ClimateBoardBriefing,
    ClimateBoardDecision,
    ConsolidationFinding,
    ReleaseGate,
    JourneyValidation,
    Organization,
    ReviewObservation,
    ReductionAction,
    ReportArtifact,
    SectorTemplate,
    SectorTemplateSource,
    SourceFactorAssignment,
    Supplier,
    SupplierCampaign,
    SupplierDataRequest,
    SupplierResponse,
    UnitConversion,
    UnitDefinition,
    INSTANCE_DIR,
    UPLOAD_DIR,
    SessionLocal,
    add_audit,
    get_db,
    refresh_progress,
    hash_password,
)
from .config import settings
from .accounting import is_gross_source
from .access_control import ROLE_CAPABILITIES
from .product_registry import PRODUCT_MODULES
from .product_experience import journey_detail, navigation_for, normalize_view_mode, role_profile
from .onboarding_experience import onboarding_summary
from .consolidation import consolidation_summary, build_consolidation_workbook, summary_json
from .architecture import domain_architecture_summary
from .methodology_web import register_methodology_core_routes
from .methodology_closure_web import register_methodology_closure_routes
from .colombia_library_web import register_colombia_library_routes
from .pilot_web import register_pilot_routes
from .pilot_execution_web import register_pilot_execution_routes
from .data_quality_web import register_data_quality_routes
from .period_close_web import register_period_close_routes
from .operational_imports_web import register_operational_import_routes
from .operations_web import register_operations_routes
from .users_web import register_user_routes
from .inventories_web import register_inventory_routes
from .reports_web import register_report_routes
from .organizations_web import register_organization_routes
from .information_web import register_information_routes
from .review_web import register_review_routes
from .demo_web import register_demo_routes
from .product_intelligence_web import register_product_intelligence_routes
from .period_close import assert_periods_editable
from .pilot_execution import guided_workspace
from .storage import storage, StorageError
from .notifications import create_notification, notify_roles, get_or_create_preference, process_pending_notifications
from .automations import AUTOMATION_TYPES, CADENCES, ROLE_OPTIONS, calculate_next_run, execute_automation, process_due_automations, hash_api_key
from .security import (CSRFMiddleware, RequestContextMiddleware, SecurityHeadersMiddleware, login_throttle, password_needs_upgrade, validate_upload_bytes, verify_password)
from .operations import diagnostic_snapshot
from .observability import OperationalMetricsMiddleware
from .calculations import convert_value, recalculate_inventory, recalculate_source, source_calculation_summary
from .analytics import full_analysis, indicator_metrics, reduction_summary
from .reporting import create_report_artifact
from .scenarios import get_scenario, portfolio_macc, scenario_summary
from .verification import create_verification_package
from .customer_success import account_metrics, refresh_account_health, sync_renewal_opportunity
from .impact_intelligence import impact_metrics, refresh_impact_snapshot, compare_benchmarks, portfolio_comparison
from .climate_risk import assessment_summary, calculate_risk_scores, risk_level, synchronize_control_effectiveness, refresh_assessment_status
from .climate_disclosure import scenario_comparison, disclosure_summary, board_summary, build_board_pdf
from .supply_chain import (
    calculate_supplier_response,
    campaign_summary,
    inventory_supply_chain_summary,
    quality_level as supplier_quality_level,
    sync_supplier_source,
)

BASE_DIR = Path(__file__).resolve().parent
app = FastAPI(title=settings.app_name, version=settings.version, docs_url=None if settings.is_production else "/docs", redoc_url=None)
app.add_middleware(OperationalMetricsMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
if settings.trusted_hosts:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.trusted_hosts))
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    max_age=60 * 60 * 8,
    same_site="lax",
    https_only=settings.session_https_only,
)
app.add_middleware(CSRFMiddleware)
app.add_middleware(RequestContextMiddleware)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

def format_number(value: float, decimals: int = 1) -> str:
    formatted = f"{value:,.{decimals}f}"
    return formatted.replace(",", "X").replace(".", ",").replace("X", ".")

templates.env.filters["number_es"] = format_number
templates.env.filters["urlencode"] = quote_plus

def parse_date(value: str):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise HTTPException(400, "Fecha inválida") from exc

ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".xlsx", ".xls", ".csv", ".jpg", ".jpeg", ".png"}
MAX_UPLOAD_SIZE = settings.max_upload_mb * 1024 * 1024
ALLOWED_UNITS = ["kWh", "MWh", "L", "gal", "m³", "kg", "t", "km", "t·km", "pasajero·km", "COP", "unidad", "servicio anual", "tCO₂e"]
DATA_ORIGINS = ["Medición directa", "Factura", "Registro operativo", "Registro contable", "Información de proveedor", "Certificado", "Encuesta", "Estimación"]

def safe_filename(name: str) -> str:
    base = Path(name).name.strip().replace(" ", "_")
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return base[:140] or "archivo"

def quality_from(origin: str, is_estimated: bool, has_evidence: bool) -> str:
    if origin == "Medición directa" and has_evidence and not is_estimated:
        return "A"
    if origin in {"Factura", "Registro operativo", "Registro contable", "Información de proveedor", "Certificado"} and not is_estimated:
        return "B"
    if origin in {"Encuesta", "Estimación"} or is_estimated:
        return "C"
    return "D"

def format_bytes(value: int) -> str:
    if value < 1024:
        return f"{value} B"
    if value < 1024 * 1024:
        return f"{value / 1024:.1f} KB"
    return f"{value / (1024 * 1024):.1f} MB"

templates.env.filters["bytes"] = format_bytes

def current_user(request: Request) -> dict[str, object] | None:
    email = request.session.get("user_email")
    if not email:
        return None
    with SessionLocal() as session:
        db_user = session.scalar(select(AppUser).where(AppUser.email == email, AppUser.active.is_(True)))
        if not db_user:
            return None
        memberships = list(session.scalars(
            select(OrganizationMembership)
            .where(OrganizationMembership.user_id == db_user.id, OrganizationMembership.active.is_(True))
            .options(selectinload(OrganizationMembership.organization))
            .order_by(OrganizationMembership.id)
        ))
        if not memberships:
            membership = OrganizationMembership(user_id=db_user.id, organization_id=db_user.organization_id, role=db_user.role, active=True)
            session.add(membership)
            session.commit()
            session.refresh(membership)
            membership.organization = session.get(Organization, membership.organization_id)
            memberships = [membership]
        requested_org = request.session.get("active_org_id")
        active_membership = next((item for item in memberships if item.organization_id == requested_org), None)
        if not active_membership:
            active_membership = next((item for item in memberships if item.organization_id == db_user.organization_id), memberships[0])
            request.session["active_org_id"] = active_membership.organization_id
        role = active_membership.role
        view_mode = normalize_view_mode(request.session.get("view_mode"))
        initials = "".join(piece[0] for piece in db_user.name.split()[:2]).upper()
        capabilities = ROLE_CAPABILITIES.get(role, set())
        organization_options = [
            {"id": item.organization_id, "name": item.organization.name, "trade_name": item.organization.trade_name, "role": item.role}
            for item in memberships if item.organization
        ]
        return {
            "id": db_user.id,
            "organization_id": active_membership.organization_id,
            "primary_organization_id": db_user.organization_id,
            "email": db_user.email,
            "role": role,
            "name": db_user.name,
            "initials": initials,
            "organizations": organization_options,
            "capabilities": capabilities,
            "view_mode": view_mode,
            "profile": role_profile(role),
            "can_manage_org": "manage_org" in capabilities,
            "can_manage_inventory": "manage_inventory" in capabilities,
            "can_manage_sources": "manage_sources" in capabilities,
            "can_review": "review" in capabilities,
            "can_approve": "approve" in capabilities,
            "can_provide_data": "provide_data" in capabilities or "manage_sources" in capabilities,
            "can_view_methodology": "view_methodology" in capabilities,
            "can_external_audit": "external_audit" in capabilities,
            "can_manage_supply_chain": "manage_supply_chain" in capabilities,
            "can_manage_operations": "manage_operations" in capabilities,
            "can_manage_automations": "manage_automations" in capabilities,
            "can_manage_integrations": "manage_integrations" in capabilities,
            "can_manage_portfolio": "manage_portfolio" in capabilities,
            "can_manage_compliance": "manage_compliance" in capabilities,
            "can_view_compliance": "view_compliance" in capabilities or "manage_compliance" in capabilities,
            "can_manage_documents": "manage_documents" in capabilities,
            "can_manage_methodology_governance": "manage_methodology_governance" in capabilities,
            "can_manage_readiness": "manage_readiness" in capabilities,
            "can_manage_subscription": "manage_subscription" in capabilities,
            "can_manage_support": "manage_support" in capabilities,
            "can_manage_saas": "manage_saas" in capabilities,
            "can_manage_commercial": "manage_commercial" in capabilities,
            "can_manage_customer_success": "manage_customer_success" in capabilities,
            "can_view_customer_success": "view_customer_success" in capabilities or "manage_customer_success" in capabilities,
            "can_manage_impact": "manage_impact" in capabilities,
            "can_view_impact": "view_impact" in capabilities or "manage_impact" in capabilities,
            "can_manage_climate_risk": "manage_climate_risk" in capabilities,
            "can_view_climate_risk": "view_climate_risk" in capabilities or "manage_climate_risk" in capabilities,
            "can_manage_climate_disclosure": "manage_climate_disclosure" in capabilities,
            "can_view_climate_disclosure": "view_climate_disclosure" in capabilities or "manage_climate_disclosure" in capabilities,
            "can_manage_consolidation": "manage_consolidation" in capabilities,
            "can_view_consolidation": "view_consolidation" in capabilities or "manage_consolidation" in capabilities,
        }

def require_user(request: Request) -> dict[str, object]:
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401)
    return user

def ensure_capability(user: dict[str, object], capability: str) -> None:
    if capability not in user["capabilities"]:
        raise HTTPException(403, "Tu rol no tiene permiso para esta acción")

def set_flash(request: Request, message: str, level: str = "success") -> None:
    request.session["flash"] = {"message": message, "level": level}

def common_context(request: Request, session: Session, user: dict[str, object], active: str, **extra):
    org = session.get(Organization, int(user["organization_id"]))
    flash = request.session.pop("flash", None)
    unread_notifications = session.scalar(select(func.count(Notification.id)).where(
        Notification.organization_id == int(user["organization_id"]),
        Notification.user_id == int(user["id"]),
        Notification.read_at.is_(None),
    )) or 0
    view_mode = normalize_view_mode(user.get("view_mode"))
    return {
        "user": user,
        "org": org,
        "active": active,
        "flash": flash,
        "unread_notifications": unread_notifications,
        "navigation": navigation_for(user, view_mode),
        "role_profile": role_profile(str(user.get("role", "Cliente"))),
        "app_settings": settings,
        **extra,
    }

def get_inventory(session: Session, user: dict[str, object], inventory_id: int | None = None) -> Inventory:
    query = (
        select(Inventory)
        .where(Inventory.organization_id == int(user["organization_id"]))
        .options(
            selectinload(Inventory.sources).selectinload(EmissionSource.facility),
            selectinload(Inventory.sources).selectinload(EmissionSource.activity_records).selectinload(ActivityData.evidence),
            selectinload(Inventory.sources).selectinload(EmissionSource.activity_records).selectinload(ActivityData.calculations),
            selectinload(Inventory.sources).selectinload(EmissionSource.evidence_documents),
            selectinload(Inventory.facility_links).selectinload(InventoryFacility.facility),
            selectinload(Inventory.requests),
            selectinload(Inventory.documents),
            selectinload(Inventory.observations),
            selectinload(Inventory.decisions),
            selectinload(Inventory.indicators).selectinload(ActivityIndicator.facility),
            selectinload(Inventory.reduction_actions).selectinload(ReductionAction.source),
            selectinload(Inventory.reports),
            selectinload(Inventory.targets),
            selectinload(Inventory.reduction_scenarios).selectinload(ReductionScenario.action_links).selectinload(ReductionScenarioAction.action),
            selectinload(Inventory.verification_findings).selectinload(VerificationFinding.source),
        )
    )
    if inventory_id is not None:
        query = query.where(Inventory.id == inventory_id)
    else:
        query = query.order_by(Inventory.start_date.desc(), Inventory.id.desc()).limit(1)
    inventory = session.scalar(query)
    if not inventory:
        raise HTTPException(404, "Inventario no encontrado")
    return inventory

def inventory_metrics(inventory: Inventory) -> dict[str, object]:
    included_sources = [source for source in inventory.sources if is_gross_source(source)]
    total = round(sum(source.emissions for source in included_sources), 1)
    scopes = {scope: round(sum(source.emissions for source in included_sources if source.scope == scope), 1) for scope in (1, 2, 3)}
    completeness = round(sum(source.progress for source in included_sources) / max(len(included_sources), 1))
    monthly = {month: 0.0 for month in range(1, 13)}
    for source in included_sources:
        for record in source.activity_records:
            if record.period_start.year != inventory.base_year:
                continue
            monthly[record.period_start.month] += sum(
                calculation.co2e_kg for calculation in record.calculations if calculation.status == "Calculado"
            ) / 1000
    month_labels = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    monthly_series = [
        {"month": month_labels[month - 1], "value": round(monthly[month], 2)}
        for month in range(1, 13)
    ]
    max_monthly = max((item["value"] for item in monthly_series), default=0) or 1
    for item in monthly_series:
        item["height"] = round(item["value"] / max_monthly * 100, 1) if max_monthly else 0
    return {
        "total": total,
        "scopes": scopes,
        "completeness": completeness,
        "monthly_series": monthly_series,
        "has_monthly_data": any(item["value"] > 0 for item in monthly_series),
        "source_max": max((source.emissions for source in included_sources), default=0) or 1,
    }

def ensure_inventory_editable(inventory: Inventory) -> None:
    if inventory.locked or inventory.status == "Cerrado":
        raise HTTPException(409, "El inventario está cerrado e inmutable. Debes crear una nueva versión para modificarlo.")

def get_source_for_user(session: Session, user: dict[str, object], source_id: int) -> EmissionSource:
    source = session.scalar(
        select(EmissionSource)
        .join(Inventory)
        .where(EmissionSource.id == source_id, Inventory.organization_id == int(user["organization_id"]))
        .options(selectinload(EmissionSource.inventory))
    )
    if not source:
        raise HTTPException(404, "Fuente no encontrada")
    return source

def review_gate_summary(session: Session, inventory: Inventory) -> dict[str, object]:
    included_sources = [source for source in inventory.sources if source.included]
    incomplete = [source for source in included_sources if source.progress < 100]
    missing_factors = [source for source in included_sources if source.category != "Datos específicos de proveedores" and not any(item.active and item.factor_version.status == "Aprobado" for item in source.factor_assignments)]
    error_count = session.scalar(
        select(func.count()).select_from(EmissionCalculation).join(ActivityData).join(EmissionSource).where(
            EmissionSource.inventory_id == inventory.id, EmissionCalculation.status == "Error"
        )
    ) or 0
    open_observations = [item for item in inventory.observations if item.status != "Cerrada"]
    blocking_observations = [item for item in open_observations if item.severity in {"Mayor", "Crítica"}]
    config_ok = bool(inventory.methodology and inventory.gwp_version and inventory.facility_links)
    sources_ok = not incomplete
    factors_ok = not missing_factors and error_count == 0
    review_ok = not blocking_observations
    gates = [
        {"name": "Configuración metodológica", "status": "Aprobado" if config_ok else "Pendiente", "detail": "Metodología, GWP, periodo y límites definidos." if config_ok else "Completa metodología, GWP y sedes incluidas."},
        {"name": "Cobertura de fuentes", "status": "Aprobado" if sources_ok else "En progreso", "detail": "Todas las fuentes incluidas tienen cobertura completa." if sources_ok else f"{len(incomplete)} fuente(s) todavía no tienen cobertura completa."},
        {"name": "Factores y cálculos", "status": "Aprobado" if factors_ok else "En progreso", "detail": "Todas las fuentes tienen factores aprobados y cálculos sin error." if factors_ok else f"{len(missing_factors)} fuente(s) sin factor y {error_count} error(es) de cálculo."},
        {"name": "Revisión profesional", "status": "Aprobado" if review_ok else "En progreso", "detail": "No existen observaciones mayores o críticas abiertas." if review_ok else f"{len(blocking_observations)} observación(es) bloqueante(s) abierta(s)."},
    ]
    blockers = []
    if not config_ok:
        blockers.append("Configuración metodológica incompleta")
    if incomplete:
        blockers.append(f"{len(incomplete)} fuentes incompletas")
    if missing_factors:
        blockers.append(f"{len(missing_factors)} fuentes sin factor aprobado")
    if error_count:
        blockers.append(f"{error_count} errores de cálculo")
    if blocking_observations:
        blockers.append(f"{len(blocking_observations)} observaciones mayores o críticas")
    return {
        "gates": gates,
        "blockers": blockers,
        "can_approve": not blockers,
        "open_observations": open_observations,
        "blocking_observations": blocking_observations,
        "incomplete_sources": incomplete,
        "error_count": error_count,
    }

def next_inventory_version(version: str) -> str:
    version = version or "1.0"
    match = re.search(r"-r(\d+)$", version)
    if match:
        return re.sub(r"-r(\d+)$", lambda m: f"-r{int(m.group(1)) + 1}", version)
    return f"{version}-r1"

def clone_inventory_version(session: Session, inventory: Inventory, user: dict[str, object], reason: str) -> Inventory:
    new_inventory = Inventory(
        organization_id=inventory.organization_id,
        name=f"{inventory.name} · revisión",
        start_date=inventory.start_date,
        end_date=inventory.end_date,
        objective=inventory.objective,
        base_year=inventory.base_year,
        methodology=inventory.methodology,
        methodology_version=inventory.methodology_version,
        gwp_version=inventory.gwp_version,
        consolidation_approach=inventory.consolidation_approach,
        materiality_threshold=inventory.materiality_threshold,
        status="Borrador",
        progress=inventory.progress,
        current_stage="Corrección",
        notes=f"Nueva versión creada desde el inventario cerrado #{inventory.id}. Motivo: {reason}",
        version=next_inventory_version(inventory.version),
        parent_inventory_id=inventory.id,
        locked=False,
    )
    session.add(new_inventory)
    session.flush()
    for link in inventory.facility_links:
        session.add(InventoryFacility(
            inventory_id=new_inventory.id,
            facility_id=link.facility_id,
            included=link.included,
            inclusion_percentage=link.inclusion_percentage,
            exclusion_reason=link.exclusion_reason,
        ))
    source_map: dict[int, EmissionSource] = {}
    for old_source in inventory.sources:
        new_source = EmissionSource(
            inventory_id=new_inventory.id,
            facility_id=old_source.facility_id,
            name=old_source.name,
            scope=old_source.scope,
            category=old_source.category,
            responsible=old_source.responsible,
            materiality=old_source.materiality,
            data_frequency=old_source.data_frequency,
            preferred_unit=old_source.preferred_unit,
            included=old_source.included,
            exclusion_reason=old_source.exclusion_reason,
            progress=old_source.progress,
            status=old_source.status,
            emissions=old_source.emissions,
            unit=old_source.unit,
            icon=old_source.icon,
        )
        session.add(new_source)
        session.flush()
        source_map[old_source.id] = new_source
        for assignment in old_source.factor_assignments:
            session.add(SourceFactorAssignment(
                source_id=new_source.id,
                factor_version_id=assignment.factor_version_id,
                active=assignment.active,
                assigned_by=str(user["email"]),
                notes=f"Copiado desde inventario #{inventory.id}",
            ))
    document_map: dict[int, EvidenceDocument] = {}
    for old_document in inventory.documents:
        new_document = EvidenceDocument(
            inventory_id=new_inventory.id,
            source_id=source_map[old_document.source_id].id if old_document.source_id in source_map else None,
            name=old_document.name,
            stored_name=old_document.stored_name,
            document_type=old_document.document_type,
            source_name=old_document.source_name,
            period_label=old_document.period_label,
            status=old_document.status,
            uploaded_by=old_document.uploaded_by,
            uploaded_at=old_document.uploaded_at,
            file_size=old_document.file_size,
            sha256=old_document.sha256,
            notes=f"Referencia heredada del inventario #{inventory.id}. {old_document.notes}",
        )
        session.add(new_document)
        session.flush()
        document_map[old_document.id] = new_document
    for old_source in inventory.sources:
        new_source = source_map[old_source.id]
        for old_record in old_source.activity_records:
            session.add(ActivityData(
                source_id=new_source.id,
                evidence_id=document_map[old_record.evidence_id].id if old_record.evidence_id in document_map else None,
                period_start=old_record.period_start,
                period_end=old_record.period_end,
                value=old_record.value,
                unit=old_record.unit,
                data_origin=old_record.data_origin,
                quality_level=old_record.quality_level,
                is_estimated=old_record.is_estimated,
                notes=old_record.notes,
                status="En revisión" if old_record.status == "Aprobado" else old_record.status,
                created_by=str(user["email"]),
            ))
    for old_indicator in inventory.indicators:
        session.add(ActivityIndicator(
            inventory_id=new_inventory.id, facility_id=old_indicator.facility_id, evidence_id=None,
            period_start=old_indicator.period_start, period_end=old_indicator.period_end,
            indicator_type=old_indicator.indicator_type, value=old_indicator.value, unit=old_indicator.unit,
            source_name=old_indicator.source_name, notes=old_indicator.notes, status="En revisión",
            created_by=str(user["email"]),
        ))
    action_map: dict[int, ReductionAction] = {}
    for old_action in inventory.reduction_actions:
        new_action = ReductionAction(
            inventory_id=new_inventory.id,
            source_id=source_map[old_action.source_id].id if old_action.source_id in source_map else None,
            title=old_action.title, description=old_action.description, baseline_emissions=old_action.baseline_emissions,
            expected_reduction=old_action.expected_reduction, investment_cost=old_action.investment_cost,
            annual_savings=old_action.annual_savings, priority=old_action.priority, responsible=old_action.responsible,
            target_date=old_action.target_date, status=old_action.status, progress_percent=old_action.progress_percent,
            actual_reduction=old_action.actual_reduction, actual_savings=old_action.actual_savings,
            useful_life_years=old_action.useful_life_years, implementation_year=old_action.implementation_year,
            feasibility=old_action.feasibility, risk_level=old_action.risk_level,
            created_by=str(user["email"]),
        )
        session.add(new_action)
        session.flush()
        action_map[old_action.id] = new_action
    for old_target in inventory.targets:
        session.add(EmissionTarget(
            inventory_id=new_inventory.id, name=old_target.name, metric_type=old_target.metric_type,
            baseline_year=old_target.baseline_year, target_year=old_target.target_year,
            baseline_value=old_target.baseline_value, target_value=old_target.target_value,
            current_value=old_target.current_value, unit=old_target.unit, status=old_target.status,
            notes=old_target.notes, created_by=str(user["email"]),
        ))
    for old_scenario in inventory.reduction_scenarios:
        new_scenario = ReductionScenario(
            inventory_id=new_inventory.id, name=old_scenario.name, description=old_scenario.description,
            start_year=old_scenario.start_year, target_year=old_scenario.target_year,
            discount_rate=old_scenario.discount_rate, status="Borrador", created_by=str(user["email"]),
        )
        session.add(new_scenario)
        session.flush()
        for old_link in old_scenario.action_links:
            if old_link.action_id in action_map:
                session.add(ReductionScenarioAction(
                    scenario_id=new_scenario.id, action_id=action_map[old_link.action_id].id,
                    included=old_link.included, implementation_year=old_link.implementation_year,
                    adoption_percent=old_link.adoption_percent,
                ))
    for old_campaign in inventory.supplier_campaigns:
        new_campaign = SupplierCampaign(
            inventory_id=new_inventory.id, name=old_campaign.name, category=old_campaign.category,
            due_date=old_campaign.due_date, status="Borrador", methodology=old_campaign.methodology,
            description=f"Copiada del inventario #{inventory.id}. {old_campaign.description}", created_by=str(user["email"]),
        )
        session.add(new_campaign)
        session.flush()
        for old_request in old_campaign.requests:
            new_request = SupplierDataRequest(
                campaign_id=new_campaign.id, supplier_id=old_request.supplier_id, product_service=old_request.product_service,
                quantity=old_request.quantity, unit=old_request.unit, spend_cop=old_request.spend_cop,
                requested_method=old_request.requested_method, status="Pendiente", due_date=old_request.due_date,
                access_token=secrets.token_urlsafe(24), token_expires_at=old_request.token_expires_at, notes=old_request.notes,
            )
            session.add(new_request)
            session.flush()
            if old_request.response:
                old_response = old_request.response
                session.add(SupplierResponse(
                    request_id=new_request.id, method=old_response.method, activity_value=old_response.activity_value,
                    activity_unit=old_response.activity_unit, emission_factor=old_response.emission_factor, factor_unit=old_response.factor_unit,
                    reported_emissions_tco2e=old_response.reported_emissions_tco2e, calculated_emissions_tco2e=old_response.calculated_emissions_tco2e,
                    methodology=old_response.methodology, boundary=old_response.boundary, verified=old_response.verified,
                    quality_level=old_response.quality_level, evidence_name=old_response.evidence_name,
                    evidence_stored_name=old_response.evidence_stored_name, evidence_sha256=old_response.evidence_sha256,
                    evidence_size=old_response.evidence_size, notes=old_response.notes, review_status="Pendiente",
                ))
    session.add(ReviewObservation(
        inventory_id=new_inventory.id,
        entity_type="Inventario",
        entity_label=new_inventory.name,
        title="Revisión generada por reapertura",
        description=reason,
        severity="Mayor",
        status="Abierta",
        assigned_to=str(user["name"]),
        created_by=str(user["email"]),
    ))
    session.flush()
    refresh_progress(session, new_inventory)
    recalculate_inventory(session, new_inventory)
    return new_inventory

@app.exception_handler(401)
async def unauthorized_handler(request: Request, exc: HTTPException):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": str(exc.detail)}, status_code=401)
    return RedirectResponse("/login", status_code=303)

@app.exception_handler(403)
async def forbidden_handler(request: Request, exc: HTTPException):
    user = current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    with SessionLocal() as session:
        return templates.TemplateResponse(
            request=request,
            name="error.html",
            context=common_context(request, session, user, "", title="Acceso restringido", message=str(exc.detail)),
            status_code=403,
        )

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = current_user(request)
    return templates.TemplateResponse(request=request, name="public_home.html", context={"user": user, "app_settings": settings})

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    existing_user = current_user(request)
    if existing_user:
        return RedirectResponse("/verificacion" if existing_user["role"] == "Verificador" else "/dashboard", status_code=303)
    return templates.TemplateResponse(request=request, name="login.html", context={"error": None, "app_settings": settings})

@app.post("/login", response_class=HTMLResponse)
def login(request: Request, email: str = Form(...), password: str = Form(...)):
    normalized_email = email.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    throttle = login_throttle.status(normalized_email, client_ip)
    if throttle.blocked:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": f"Demasiados intentos. Intenta nuevamente en {throttle.retry_after} segundos.", "app_settings": settings},
            status_code=429,
            headers={"Retry-After": str(throttle.retry_after)},
        )
    with SessionLocal() as session:
        db_user = session.scalar(select(AppUser).where(AppUser.email == normalized_email, AppUser.active.is_(True)))
        valid = db_user is not None and verify_password(password, db_user.password_hash)
        if not valid:
            blocked = login_throttle.failure(normalized_email, client_ip)
            message = "Credenciales incorrectas." + (" Usa uno de los usuarios demostrativos." if settings.seed_demo else "")
            status_code = 400
            headers = None
            if blocked.blocked:
                message = f"Acceso bloqueado temporalmente por seguridad. Intenta en {blocked.retry_after} segundos."
                status_code = 429
                headers = {"Retry-After": str(blocked.retry_after)}
            return templates.TemplateResponse(
                request=request,
                name="login.html",
                context={"error": message, "app_settings": settings},
                status_code=status_code,
                headers=headers,
            )
        if password_needs_upgrade(db_user.password_hash):
            db_user.password_hash = hash_password(password)
        db_user.last_login = datetime.now(UTC)
        add_audit(session, db_user.organization_id, db_user.email, "LOGIN", "Sesión", client_ip, "Acceso exitoso")
        session.commit()
    login_throttle.success(normalized_email, client_ip)
    request.session.clear()
    request.session["user_email"] = normalized_email
    request.session["active_org_id"] = db_user.organization_id
    return RedirectResponse("/verificacion" if db_user.role == "Verificador" else "/dashboard", status_code=303)

@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)

@app.post("/preferencias/vista")
def update_view_mode(
    request: Request,
    mode: str = Form(...),
    return_url: str = Form("/dashboard"),
    user: dict = Depends(require_user),
):
    request.session["view_mode"] = normalize_view_mode(mode)
    destination = return_url if return_url.startswith("/") and not return_url.startswith("//") else "/dashboard"
    set_flash(
        request,
        "Vista esencial activada: se prioriza el flujo del inventario."
        if request.session["view_mode"] == "essential"
        else "Vista completa activada: se muestran capacidades avanzadas e internas.",
    )
    return RedirectResponse(destination, status_code=303)

@app.get("/recorrido-inventario", response_class=HTMLResponse)
def inventory_journey_page(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    inventory = get_inventory(session, user)
    workspace = guided_workspace(session, user, inventory)
    journey = journey_detail(workspace, str(user["role"]))
    session.commit()
    return templates.TemplateResponse(
        request=request,
        name="inventory_journey.html",
        context=common_context(
            request,
            session,
            user,
            "journey",
            inventory=inventory,
            journey=journey,
        ),
    )

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    inventory = get_inventory(session, user)
    metrics = inventory_metrics(inventory)
    inventories = list(session.scalars(select(Inventory).where(Inventory.organization_id == int(user["organization_id"])).order_by(Inventory.start_date.desc())))
    tasks = list(session.scalars(
        select(DataRequest)
        .where(
            DataRequest.inventory_id == inventory.id,
            DataRequest.status.notin_(["Completada", "Cerrada"]),
        )
        .order_by(DataRequest.due_date)
    ))
    workspace = guided_workspace(session, user, inventory)
    onboarding_rows = list(session.scalars(select(CustomerOnboardingItem).where(
        CustomerOnboardingItem.organization_id == int(user["organization_id"])
    ).order_by(CustomerOnboardingItem.display_order)))
    onboarding_state = onboarding_summary(onboarding_rows, inventory_id=inventory.id)
    session.commit()
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context=common_context(
            request, session, user, "dashboard", inventory=inventory, inventories=inventories,
            tasks=tasks, sources=inventory.sources, workspace=workspace,
            journey=journey_detail(workspace, str(user["role"])), onboarding=onboarding_state, **metrics,
        ),
    )

@app.get("/sectorizacion", response_class=HTMLResponse)
def sectorization_page(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    inventory = get_inventory(session, user)
    templates_list = list(session.scalars(select(SectorTemplate).where(SectorTemplate.active.is_(True)).options(selectinload(SectorTemplate.source_items)).order_by(SectorTemplate.sector)))
    selected_template = next((item for item in templates_list if item.sector == inventory.organization.sector), None)
    return templates.TemplateResponse(request=request, name="sectorization.html", context=common_context(request, session, user, "sectorization", inventory=inventory, templates_list=templates_list, selected_template=selected_template, facilities=[link.facility for link in inventory.facility_links if link.included]))

@app.post("/sectorizacion/aplicar")
def apply_sector_template(request: Request, inventory_id: int = Form(...), template_id: int = Form(...), facility_id: int | None = Form(None), include_optional: bool = Form(False), session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "manage_sources")
    inventory = get_inventory(session, user, inventory_id)
    ensure_inventory_editable(inventory)
    template = session.scalar(select(SectorTemplate).where(SectorTemplate.id == template_id, SectorTemplate.active.is_(True)).options(selectinload(SectorTemplate.source_items)))
    if not template:
        raise HTTPException(404, "Plantilla sectorial no encontrada")
    allowed_facilities = {link.facility_id for link in inventory.facility_links if link.included}
    selected_facility_id = facility_id if facility_id in allowed_facilities else (next(iter(allowed_facilities)) if allowed_facilities else None)
    existing_keys = {(source.name.strip().lower(), source.category.strip().lower()) for source in inventory.sources}
    created = 0
    assigned = 0
    for item in template.source_items:
        if not item.recommended and not include_optional:
            continue
        key = (item.name.strip().lower(), item.category.strip().lower())
        if key in existing_keys:
            continue
        source = EmissionSource(inventory_id=inventory.id, facility_id=selected_facility_id, name=item.name, scope=item.scope, category=item.category, responsible=item.responsible, materiality=item.materiality, data_frequency=item.data_frequency, preferred_unit=item.preferred_unit, icon=item.icon, included=True, status="Pendiente", progress=0)
        session.add(source)
        session.flush()
        existing_keys.add(key)
        created += 1
        if item.factor_activity_type:
            factor_versions = list(session.scalars(select(EmissionFactorVersion).join(EmissionFactor).where(EmissionFactor.activity_type == item.factor_activity_type, EmissionFactorVersion.status == "Aprobado")))
            for version in factor_versions:
                session.add(SourceFactorAssignment(source_id=source.id, factor_version_id=version.id, active=True, assigned_by=str(user["email"]), notes=f"Asignación automática desde {template.name}"))
                assigned += 1
    refresh_progress(session, inventory)
    add_audit(session, int(user["organization_id"]), str(user["email"]), "APLICAR", "Plantilla sectorial", template.name, f"{created} fuentes creadas; {assigned} factores asignados")
    session.commit()
    set_flash(request, f"Plantilla aplicada: {created} fuentes nuevas y {assigned} asignaciones de factor.")
    return RedirectResponse("/sectorizacion", status_code=303)

def _parse_excel_period(value: object, inventory: Inventory) -> tuple[date, date]:
    if isinstance(value, datetime):
        parsed = value.date()
    elif isinstance(value, date):
        parsed = value
    else:
        text = str(value or "").strip()
        for pattern in ("%Y-%m", "%Y-%m-%d", "%d/%m/%Y"):
            try:
                parsed = datetime.strptime(text, pattern).date()
                break
            except ValueError:
                parsed = None
        if parsed is None:
            raise ValueError("periodo inválido")
    start = date(parsed.year, parsed.month, 1)
    if parsed.month == 12:
        next_month = date(parsed.year + 1, 1, 1)
    else:
        next_month = date(parsed.year, parsed.month + 1, 1)
    end = date.fromordinal(next_month.toordinal() - 1)
    if start < inventory.start_date or end > inventory.end_date:
        raise ValueError("periodo fuera del inventario")
    return start, end

@app.get("/calculos", response_class=HTMLResponse)
def calculations_page(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    inventory = get_inventory(session, user)
    source_rows = []
    total_calculations = 0
    total_alerts = 0
    total_errors = 0
    for source in inventory.sources:
        summary = source_calculation_summary(session, source.id)
        source_rows.append({"source": source, "summary": summary, "assignments": len([item for item in source.factor_assignments if item.active])})
        total_calculations += len(summary["calculations"])
        total_alerts += int(summary["alerts"])
        total_errors += int(summary["errors"])
    return templates.TemplateResponse(
        request=request,
        name="calculations.html",
        context=common_context(
            request,
            session,
            user,
            "calculations",
            inventory=inventory,
            source_rows=source_rows,
            total_calculations=total_calculations,
            total_alerts=total_alerts,
            total_errors=total_errors,
        ),
    )

@app.post("/inventarios/{inventory_id}/recalcular")
def inventory_recalculate(inventory_id: int, request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "view_methodology")
    inventory = get_inventory(session, user, inventory_id)
    ensure_inventory_editable(inventory)
    result = recalculate_inventory(session, inventory)
    add_audit(session, int(user["organization_id"]), str(user["email"]), "RECALCULAR", "Inventario", inventory.name, f"{result['sources']} fuentes · {result['calculations']} cálculos · {len(result['warnings'])} alertas")
    session.commit()
    set_flash(request, f"Inventario recalculado: {result['calculations']} componentes y {len(result['warnings'])} alertas.", "error" if result["warnings"] else "success")
    return RedirectResponse("/calculos", status_code=303)

@app.get("/metodologia", response_class=HTMLResponse)
def methodology_page(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "view_methodology")
    factors = list(
        session.scalars(
            select(EmissionFactor)
            .options(selectinload(EmissionFactor.versions).selectinload(EmissionFactorVersion.gas))
            .order_by(EmissionFactor.activity_type, EmissionFactor.name)
        )
    )
    units = list(session.scalars(select(UnitDefinition).order_by(UnitDefinition.dimension, UnitDefinition.code)))
    conversions = list(session.scalars(select(UnitConversion).where(UnitConversion.active.is_(True)).order_by(UnitConversion.from_unit, UnitConversion.to_unit)))
    gases = list(session.scalars(select(Gas).options(selectinload(Gas.gwp_values)).order_by(Gas.code)))
    return templates.TemplateResponse(
        request=request,
        name="methodology.html",
        context=common_context(
            request,
            session,
            user,
            "methodology",
            factors=factors,
            units=units,
            conversions=conversions,
            gases=gases,
            allowed_units=ALLOWED_UNITS,
        ),
    )

@app.post("/metodologia/factores/nuevo")
def factor_create(
    request: Request,
    name: str = Form(...),
    activity_type: str = Form(...),
    gas_id: int = Form(...),
    value: float = Form(...),
    input_unit: str = Form(...),
    output_unit: str = Form("kg gas"),
    version: str = Form("1.0"),
    source_organization: str = Form(...),
    source_document: str = Form(""),
    publication_year: int = Form(...),
    geographic_scope: str = Form("Colombia"),
    technology_scope: str = Form("Genérico"),
    uncertainty_percentage: float = Form(0),
    notes: str = Form(""),
    session: Session = Depends(get_db),
    user: dict = Depends(require_user),
):
    ensure_capability(user, "view_methodology")
    if input_unit not in ALLOWED_UNITS:
        raise HTTPException(400, "Unidad no autorizada")
    gas = session.get(Gas, gas_id)
    if not gas or value < 0:
        raise HTTPException(400, "Gas o valor inválido")
    factor = session.scalar(select(EmissionFactor).where(EmissionFactor.name == name.strip()))
    if not factor:
        factor = EmissionFactor(name=name.strip(), activity_type=activity_type.strip(), country="Colombia", sector="Multisectorial", status="Activo", is_demo=False)
        session.add(factor)
        session.flush()
    duplicate = session.scalar(select(EmissionFactorVersion).where(EmissionFactorVersion.factor_id == factor.id, EmissionFactorVersion.version == version.strip(), EmissionFactorVersion.gas_id == gas.id))
    if duplicate:
        set_flash(request, "Ya existe esa versión para el gas seleccionado.", "error")
        return RedirectResponse("/metodologia", status_code=303)
    factor_version = EmissionFactorVersion(
        factor_id=factor.id,
        gas_id=gas.id,
        version=version.strip(),
        value=value,
        input_unit=input_unit,
        output_unit=output_unit.strip(),
        source_organization=source_organization.strip(),
        source_document=source_document.strip(),
        publication_year=publication_year,
        geographic_scope=geographic_scope.strip(),
        technology_scope=technology_scope.strip(),
        uncertainty_percentage=max(0, uncertainty_percentage),
        status="Pendiente de revisión",
        notes=notes.strip(),
    )
    session.add(factor_version)
    add_audit(session, int(user["organization_id"]), str(user["email"]), "CREAR", "Factor", factor.name, f"Versión {factor_version.version} · {gas.code} · pendiente")
    session.commit()
    set_flash(request, "El factor fue creado como pendiente de revisión.")
    return RedirectResponse("/metodologia", status_code=303)

@app.post("/metodologia/factores/{version_id}/estado")
def factor_status_update(
    version_id: int,
    request: Request,
    status: str = Form(...),
    session: Session = Depends(get_db),
    user: dict = Depends(require_user),
):
    if not user["can_review"]:
        raise HTTPException(403, "Solo un revisor puede aprobar factores")
    factor_version = session.scalar(select(EmissionFactorVersion).where(EmissionFactorVersion.id == version_id).options(selectinload(EmissionFactorVersion.factor)))
    if not factor_version:
        raise HTTPException(404, "Factor no encontrado")
    if status not in {"Pendiente de revisión", "Aprobado", "Retirado"}:
        raise HTTPException(400, "Estado inválido")
    factor_version.status = status
    factor_version.approved_by = str(user["name"]) if status == "Aprobado" else factor_version.approved_by
    factor_version.approved_at = datetime.now(UTC) if status == "Aprobado" else factor_version.approved_at
    add_audit(session, int(user["organization_id"]), str(user["email"]), "REVISAR", "Factor", factor_version.factor.name, f"Estado {status}")
    session.commit()
    set_flash(request, "El estado del factor fue actualizado.")
    return RedirectResponse("/metodologia", status_code=303)

@app.post("/metodologia/conversiones/nueva")
def conversion_create(
    request: Request,
    from_unit: str = Form(...),
    to_unit: str = Form(...),
    multiplier: float = Form(...),
    source: str = Form("Conversión interna aprobada"),
    session: Session = Depends(get_db),
    user: dict = Depends(require_user),
):
    ensure_capability(user, "view_methodology")
    if from_unit == to_unit or multiplier <= 0:
        raise HTTPException(400, "Conversión inválida")
    source_definition = session.scalar(select(UnitDefinition).where(UnitDefinition.code == from_unit))
    target_definition = session.scalar(select(UnitDefinition).where(UnitDefinition.code == to_unit))
    if not source_definition or not target_definition or source_definition.dimension != target_definition.dimension:
        raise HTTPException(400, "Las unidades no existen o tienen dimensiones incompatibles")
    conversion = session.scalar(select(UnitConversion).where(UnitConversion.from_unit == from_unit, UnitConversion.to_unit == to_unit))
    if conversion:
        conversion.multiplier = multiplier
        conversion.source = source.strip()
        conversion.active = True
    else:
        session.add(UnitConversion(from_unit=from_unit, to_unit=to_unit, multiplier=multiplier, source=source.strip(), active=True))
    add_audit(session, int(user["organization_id"]), str(user["email"]), "CONFIGURAR", "Conversión", f"{from_unit} → {to_unit}", f"Multiplicador {multiplier:g}")
    session.commit()
    set_flash(request, "La conversión fue guardada.")
    return RedirectResponse("/metodologia", status_code=303)

@app.get("/analisis", response_class=HTMLResponse)
def analysis_page(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    inventory = get_inventory(session, user)
    analysis = full_analysis(session, inventory)
    return templates.TemplateResponse(
        request=request,
        name="analysis.html",
        context=common_context(
            request, session, user, "analysis", inventory=inventory,
            indicator_types=[("Producción", "t"), ("Empleados", "personas"), ("Ingresos", "COP"), ("Servicios", "servicios"), ("Área", "m²")],
            **analysis,
        ),
    )

@app.post("/analisis/indicadores/nuevo")
def create_indicator(
    request: Request,
    inventory_id: int = Form(...),
    indicator_type: str = Form(...),
    value: float = Form(...),
    unit: str = Form(...),
    period_start: str = Form(...),
    period_end: str = Form(...),
    source_name: str = Form("Registro operativo"),
    facility_id: int | None = Form(None),
    notes: str = Form(""),
    session: Session = Depends(get_db),
    user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_inventory")
    inventory = get_inventory(session, user, inventory_id)
    ensure_inventory_editable(inventory)
    if value < 0:
        raise HTTPException(400, "El valor del indicador no puede ser negativo")
    indicator = ActivityIndicator(
        inventory_id=inventory.id, facility_id=facility_id or None,
        period_start=parse_date(period_start), period_end=parse_date(period_end),
        indicator_type=indicator_type.strip(), value=value, unit=unit.strip(),
        source_name=source_name.strip() or "Registro operativo", notes=notes.strip(),
        status="Cargado", created_by=str(user["email"]),
    )
    session.add(indicator)
    add_audit(session, int(user["organization_id"]), str(user["email"]), "CREAR", "Indicador", indicator.indicator_type, f"{value} {unit}")
    session.commit()
    set_flash(request, "Indicador operativo registrado.")
    return RedirectResponse("/analisis", status_code=303)

@app.post("/analisis/indicadores/{indicator_id}/editar")
def update_indicator(
    indicator_id: int, request: Request, value: float = Form(...), unit: str = Form(...),
    source_name: str = Form("Registro operativo"), notes: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_inventory")
    indicator = session.scalar(
        select(ActivityIndicator).join(Inventory).where(
            ActivityIndicator.id == indicator_id, Inventory.organization_id == int(user["organization_id"])
        )
    )
    if not indicator:
        raise HTTPException(404, "Indicador no encontrado")
    inventory = get_inventory(session, user, indicator.inventory_id)
    ensure_inventory_editable(inventory)
    previous = f"{indicator.value} {indicator.unit}"
    indicator.value = value
    indicator.unit = unit.strip()
    indicator.source_name = source_name.strip() or indicator.source_name
    indicator.notes = notes.strip()
    add_audit(session, int(user["organization_id"]), str(user["email"]), "EDITAR", "Indicador", indicator.indicator_type, previous_value=previous, new_value=f"{value} {unit}")
    session.commit()
    set_flash(request, "Indicador actualizado.")
    return RedirectResponse("/analisis", status_code=303)

@app.post("/reduccion/metas/nueva")
def create_emission_target(request: Request, inventory_id: int = Form(...), name: str = Form(...), metric_type: str = Form("Absoluta"), baseline_year: int = Form(...), target_year: int = Form(...), baseline_value: float = Form(...), target_value: float = Form(...), unit: str = Form("tCO₂e"), notes: str = Form(""), session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "manage_inventory")
    inventory = get_inventory(session, user, inventory_id)
    ensure_inventory_editable(inventory)
    if target_year <= baseline_year:
        raise HTTPException(400, "El año meta debe ser posterior al año base")
    if baseline_value <= 0 or target_value < 0 or target_value >= baseline_value:
        raise HTTPException(400, "La meta debe representar una reducción frente a la línea base")
    target = EmissionTarget(inventory_id=inventory.id, name=name.strip(), metric_type=metric_type, baseline_year=baseline_year, target_year=target_year, baseline_value=baseline_value, target_value=target_value, current_value=inventory_metrics(inventory)["total"] if metric_type == "Absoluta" else baseline_value, unit=unit.strip(), status="Activa", notes=notes.strip(), created_by=str(user["email"]))
    session.add(target)
    add_audit(session, int(user["organization_id"]), str(user["email"]), "CREAR", "Meta climática", target.name, f"{target_value} {unit} al {target_year}")
    session.commit()
    set_flash(request, "Meta climática creada.")
    return RedirectResponse("/reduccion", status_code=303)

@app.post("/reduccion/metas/{target_id}/actualizar")
def update_emission_target(target_id: int, request: Request, current_value: float = Form(...), status: str = Form(...), notes: str = Form(""), session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "manage_inventory")
    target = session.scalar(select(EmissionTarget).join(Inventory).where(EmissionTarget.id == target_id, Inventory.organization_id == int(user["organization_id"])))
    if not target:
        raise HTTPException(404, "Meta no encontrada")
    inventory = get_inventory(session, user, target.inventory_id)
    ensure_inventory_editable(inventory)
    target.current_value = max(current_value, 0)
    target.status = status
    target.notes = notes.strip()
    add_audit(session, int(user["organization_id"]), str(user["email"]), "EDITAR", "Meta climática", target.name, f"Valor actual {target.current_value} {target.unit}")
    session.commit()
    set_flash(request, "Meta actualizada.")
    return RedirectResponse("/reduccion", status_code=303)

@app.post("/reduccion/metas/{target_id}/sincronizar")
def sync_emission_target(target_id: int, request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "manage_inventory")
    target = session.scalar(select(EmissionTarget).join(Inventory).where(EmissionTarget.id == target_id, Inventory.organization_id == int(user["organization_id"])))
    if not target:
        raise HTTPException(404, "Meta no encontrada")
    inventory = get_inventory(session, user, target.inventory_id)
    ensure_inventory_editable(inventory)
    if target.metric_type == "Absoluta":
        target.current_value = float(inventory_metrics(inventory)["total"])
    add_audit(session, int(user["organization_id"]), str(user["email"]), "SINCRONIZAR", "Meta climática", target.name, f"Valor actual {target.current_value} {target.unit}")
    session.commit()
    set_flash(request, "Meta sincronizada con el inventario actual.")
    return RedirectResponse("/reduccion", status_code=303)

@app.post("/reduccion/acciones/nueva")
def create_reduction_action(
    request: Request, inventory_id: int = Form(...), title: str = Form(...), description: str = Form(""),
    sourc…33686 tokens truncated…ta", new_value=lifecycle_stage)
    session.commit()
    set_flash(request, "Perfil de éxito del cliente actualizado.")
    return RedirectResponse("/exito-cliente", status_code=303)

@app.post("/exito-cliente/salud/recalcular")
def customer_success_recalculate(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "manage_customer_success")
    organization_id = int(user["organization_id"])
    snapshot = refresh_account_health(session, organization_id, str(user["email"]))
    renewal = sync_renewal_opportunity(session, organization_id, snapshot, str(user["email"]))
    add_audit(
        session, organization_id, str(user["email"]), "RECALCULAR", "Salud de cuenta", str(snapshot.id),
        new_value=f"{snapshot.overall_score} · {snapshot.risk_level}",
        detail=f"Renovación: {renewal.probability}%" if renewal else "Sin contrato vigente",
    )
    session.commit()
    set_flash(request, f"Salud recalculada: {snapshot.overall_score}/100 · {snapshot.risk_level}.")
    return RedirectResponse("/exito-cliente", status_code=303)

@app.post("/exito-cliente/hitos/nuevo")
def customer_success_milestone_create(
    request: Request, title: str = Form(...), category: str = Form("Resultado climático"),
    inventory_id: str = Form(""), owner: str = Form("Equipo de éxito del cliente"),
    target_date: str = Form(""), expected_value: float = Form(0), realized_value: float = Form(0),
    unit: str = Form(""), status: str = Form("Planeado"), evidence_note: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_customer_success")
    organization_id = int(user["organization_id"])
    inventory = session.get(Inventory, int(inventory_id)) if inventory_id.strip().isdigit() else None
    if inventory and inventory.organization_id != organization_id:
        raise HTTPException(409, "El inventario no corresponde a la organización activa")
    allowed = {"Planeado", "En progreso", "Completado", "Cancelado"}
    if status not in allowed:
        raise HTTPException(400, "Estado de hito inválido")
    milestone = ValueMilestone(
        organization_id=organization_id, inventory_id=inventory.id if inventory else None,
        title=title.strip(), category=category.strip() or "Resultado climático", owner=owner.strip(),
        target_date=parse_date(target_date) if target_date else None,
        expected_value=max(0, expected_value), realized_value=max(0, realized_value), unit=unit.strip(),
        status=status, evidence_note=evidence_note.strip(), created_by=str(user["email"]),
        completed_at=datetime.now(UTC) if status == "Completado" else None,
    )
    session.add(milestone)
    add_audit(session, organization_id, str(user["email"]), "CREAR", "Hito de valor", milestone.title, new_value=status)
    session.commit()
    set_flash(request, "Hito de valor creado.")
    return RedirectResponse("/exito-cliente", status_code=303)

@app.post("/exito-cliente/hitos/{milestone_id}/estado")
def customer_success_milestone_update(
    milestone_id: int, request: Request, status: str = Form(...), realized_value: float = Form(0),
    evidence_note: str = Form(""), session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_customer_success")
    milestone = session.get(ValueMilestone, milestone_id)
    if not milestone or milestone.organization_id != int(user["organization_id"]):
        raise HTTPException(404, "Hito no encontrado")
    allowed = {"Planeado", "En progreso", "Completado", "Cancelado"}
    if status not in allowed:
        raise HTTPException(400, "Estado de hito inválido")
    previous = milestone.status
    milestone.status = status
    milestone.realized_value = max(0, realized_value)
    milestone.evidence_note = evidence_note.strip() or milestone.evidence_note
    milestone.completed_at = datetime.now(UTC) if status == "Completado" else None
    add_audit(session, milestone.organization_id, str(user["email"]), "ACTUALIZAR", "Hito de valor", milestone.title, previous_value=previous, new_value=status)
    session.commit()
    set_flash(request, "Hito actualizado.")
    return RedirectResponse("/exito-cliente", status_code=303)

@app.post("/exito-cliente/compromisos/nuevo")
def customer_success_commitment_create(
    request: Request, title: str = Form(...), description: str = Form(""), owner: str = Form(""),
    due_date: str = Form(""), priority: str = Form("Media"), source: str = Form("Plan de éxito"),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_customer_success")
    organization_id = int(user["organization_id"])
    commitment = SuccessCommitment(
        organization_id=organization_id, title=title.strip(), description=description.strip(),
        owner=owner.strip() or "Equipo de éxito del cliente", due_date=parse_date(due_date) if due_date else None,
        priority=priority if priority in {"Baja", "Media", "Alta", "Crítica"} else "Media",
        status="Pendiente", source=source.strip() or "Plan de éxito", created_by=str(user["email"]),
    )
    session.add(commitment)
    add_audit(session, organization_id, str(user["email"]), "CREAR", "Compromiso de éxito", commitment.title, new_value=commitment.priority)
    session.commit()
    set_flash(request, "Compromiso creado.")
    return RedirectResponse("/exito-cliente", status_code=303)

@app.post("/exito-cliente/compromisos/{commitment_id}/estado")
def customer_success_commitment_update(
    commitment_id: int, request: Request, status: str = Form(...),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_customer_success")
    commitment = session.get(SuccessCommitment, commitment_id)
    if not commitment or commitment.organization_id != int(user["organization_id"]):
        raise HTTPException(404, "Compromiso no encontrado")
    allowed = {"Pendiente", "En progreso", "Completado", "Bloqueado", "Cancelado"}
    if status not in allowed:
        raise HTTPException(400, "Estado de compromiso inválido")
    previous = commitment.status
    commitment.status = status
    commitment.completed_at = datetime.now(UTC) if status == "Completado" else None
    add_audit(session, commitment.organization_id, str(user["email"]), "ACTUALIZAR", "Compromiso de éxito", commitment.title, previous_value=previous, new_value=status)
    session.commit()
    set_flash(request, "Compromiso actualizado.")
    return RedirectResponse("/exito-cliente", status_code=303)

@app.post("/exito-cliente/renovacion/{renewal_id}/actualizar")
def customer_success_renewal_update(
    renewal_id: int, request: Request, status: str = Form(...), probability: int = Form(...),
    strategy: str = Form(""), blockers: str = Form(""), next_action: str = Form(""),
    next_action_date: str = Form(""), decision_notes: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_customer_success")
    renewal = session.get(RenewalOpportunity, renewal_id)
    if not renewal or renewal.organization_id != int(user["organization_id"]):
        raise HTTPException(404, "Oportunidad de renovación no encontrada")
    allowed = {"Por preparar", "Bien encaminada", "En riesgo", "Propuesta enviada", "Renovada", "No renovada"}
    if status not in allowed or not 0 <= probability <= 100:
        raise HTTPException(400, "Estado o probabilidad inválidos")
    previous = f"{renewal.status} · {renewal.probability}%"
    renewal.status = status
    renewal.probability = probability
    renewal.strategy = strategy.strip()
    renewal.blockers = blockers.strip()
    renewal.next_action = next_action.strip()
    renewal.next_action_date = parse_date(next_action_date) if next_action_date else None
    renewal.decision_notes = decision_notes.strip()
    renewal.updated_by = str(user["email"])
    add_audit(session, renewal.organization_id, str(user["email"]), "ACTUALIZAR", "Renovación", str(renewal.id), previous_value=previous, new_value=f"{status} · {probability}%")
    session.commit()
    set_flash(request, "Estrategia de renovación actualizada.")
    return RedirectResponse("/exito-cliente", status_code=303)

def _require_impact_view(user: dict[str, object]) -> None:
    capabilities = user.get("capabilities", set())
    if "view_impact" not in capabilities and "manage_impact" not in capabilities:
        raise HTTPException(403, "Tu rol no tiene acceso a inteligencia de impacto")

@app.get("/inteligencia-impacto", response_class=HTMLResponse)
def impact_intelligence_page(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    _require_impact_view(user)
    organization_id = int(user["organization_id"])
    metrics = impact_metrics(session, organization_id)
    snapshot = session.scalar(
        select(ImpactSnapshot).where(ImpactSnapshot.organization_id == organization_id).order_by(ImpactSnapshot.calculated_at.desc())
    )
    if not snapshot:
        snapshot = refresh_impact_snapshot(session, organization_id, created_by=str(user["email"]))
        session.commit()
    references = list(session.scalars(
        select(BenchmarkReference).where(BenchmarkReference.organization_id == organization_id, BenchmarkReference.status == "Activo").order_by(BenchmarkReference.metric_name)
    ))
    comparisons = compare_benchmarks(metrics, references)
    history = list(session.scalars(
        select(ImpactSnapshot).where(ImpactSnapshot.organization_id == organization_id).order_by(ImpactSnapshot.calculated_at.desc()).limit(12)
    ))
    organization_ids = [int(item["id"]) for item in user.get("organizations", [])]
    portfolio = portfolio_comparison(session, organization_ids or [organization_id], organization_id)
    return templates.TemplateResponse(
        request=request, name="impact_intelligence.html",
        context=common_context(request, session, user, "impact", metrics=metrics, snapshot=snapshot, references=references, comparisons=comparisons, history=history, portfolio=portfolio),
    )

@app.post("/inteligencia-impacto/recalcular")
def recalculate_impact(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "manage_impact")
    snapshot = refresh_impact_snapshot(session, int(user["organization_id"]), created_by=str(user["email"]))
    add_audit(session, int(user["organization_id"]), str(user["email"]), "RECALCULAR", "Analítica de impacto", str(snapshot.id), new_value=f"Puntaje {snapshot.impact_score}/100")
    session.commit()
    set_flash(request, "Analítica de impacto actualizada.")
    return RedirectResponse("/inteligencia-impacto", status_code=303)

@app.post("/inteligencia-impacto/benchmarks/nuevo")
def create_benchmark(
    request: Request, name: str = Form(...), metric_code: str = Form(...), metric_name: str = Form(...),
    period_label: str = Form("Referencia"), unit: str = Form(...), median_value: float = Form(...),
    top_quartile_value: float = Form(...), lower_is_better: str = Form("true"), source_type: str = Form("Referencia interna"),
    source_reference: str = Form(""), confidence_level: str = Form("Media"), notes: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_impact")
    allowed_metrics = {"intensity_employee", "intensity_revenue_billion", "intensity_production", "quality_score", "evidence_coverage"}
    if metric_code not in allowed_metrics or median_value < 0 or top_quartile_value < 0:
        raise HTTPException(400, "Métrica o valores de referencia inválidos")
    org = session.get(Organization, int(user["organization_id"]))
    reference = BenchmarkReference(
        organization_id=org.id, name=name.strip(), sector=org.sector, metric_code=metric_code, metric_name=metric_name.strip(),
        period_label=period_label.strip(), unit=unit.strip(), median_value=median_value, top_quartile_value=top_quartile_value,
        lower_is_better=lower_is_better.lower() in {"1", "true", "si", "sí", "on"}, source_type=source_type.strip(),
        source_reference=source_reference.strip(), confidence_level=confidence_level, notes=notes.strip(), created_by=str(user["email"]),
    )
    session.add(reference)
    add_audit(session, org.id, str(user["email"]), "CREAR", "Benchmark", reference.name, f"{metric_name}: mediana {median_value}; cuartil {top_quartile_value}")
    session.commit()
    set_flash(request, "Referencia de benchmark registrada.")
    return RedirectResponse("/inteligencia-impacto", status_code=303)

@app.post("/inteligencia-impacto/benchmarks/{reference_id}/estado")
def update_benchmark_status(reference_id: int, request: Request, status: str = Form(...), session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "manage_impact")
    reference = session.scalar(select(BenchmarkReference).where(BenchmarkReference.id == reference_id, BenchmarkReference.organization_id == int(user["organization_id"])))
    if not reference:
        raise HTTPException(404, "Benchmark no encontrado")
    if status not in {"Activo", "Archivado"}:
        raise HTTPException(400, "Estado inválido")
    reference.status = status
    add_audit(session, reference.organization_id, str(user["email"]), "ACTUALIZAR", "Benchmark", reference.name, new_value=status)
    session.commit()
    set_flash(request, "Estado del benchmark actualizado.")
    return RedirectResponse("/inteligencia-impacto", status_code=303)

@app.get("/inteligencia-impacto/exportar.xlsx")
def export_impact_intelligence(session: Session = Depends(get_db), user: dict = Depends(require_user)):
    _require_impact_view(user)
    organization_id = int(user["organization_id"])
    metrics = impact_metrics(session, organization_id)
    references = list(session.scalars(select(BenchmarkReference).where(BenchmarkReference.organization_id == organization_id)))
    comparisons = compare_benchmarks(metrics, references)
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen de impacto"
    ws.append(["Métrica", "Valor", "Unidad"])
    units = {"total_emissions": "tCO2e", "intensity_employee": "tCO2e/empleado", "intensity_revenue_billion": "tCO2e/mil millones COP", "quality_score": "%", "evidence_coverage": "%", "expected_reduction": "tCO2e", "annual_savings": "COP/año", "value_per_tonne": "COP/tCO2e"}
    for key in ["total_emissions", "intensity_employee", "intensity_revenue_billion", "quality_score", "evidence_coverage", "expected_reduction", "annual_savings", "value_per_tonne"]:
        ws.append([key, metrics.get(key, 0), units[key]])
    ws2 = wb.create_sheet("Benchmark")
    ws2.append(["Referencia", "Métrica", "Actual", "Mediana", "Cuartil superior", "Unidad", "Estado", "Fuente", "Confianza"])
    for row in comparisons:
        ref = row["reference"]
        ws2.append([ref.name, ref.metric_name, row["current"], ref.median_value, ref.top_quartile_value, ref.unit, row["status"], ref.source_reference, ref.confidence_level])
    buffer = BytesIO()
    wb.save(buffer)
    filename = f"inteligencia_impacto_{organization_id}.xlsx"
    return Response(content=buffer.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{filename}"'})

def _require_climate_risk_view(user: dict[str, object]) -> None:
    capabilities = user["capabilities"]
    if "view_climate_risk" not in capabilities and "manage_climate_risk" not in capabilities:
        raise HTTPException(403, "Tu rol no tiene acceso a riesgos climáticos")

@app.get("/riesgos-climaticos", response_class=HTMLResponse)
def climate_risk_page(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    _require_climate_risk_view(user)
    organization_id = int(user["organization_id"])
    summary = assessment_summary(session, organization_id)
    inventories = list(session.scalars(select(Inventory).where(Inventory.organization_id == organization_id).order_by(Inventory.start_date.desc())))
    return templates.TemplateResponse(
        request=request, name="climate_risk.html",
        context=common_context(request, session, user, "climate_risk", summary=summary, inventories=inventories, risk_level=risk_level),
    )

@app.post("/riesgos-climaticos/evaluacion")
def climate_assessment_save(
    request: Request, name: str = Form(...), inventory_id: str = Form(""), methodology: str = Form("Análisis corporativo de escenarios"),
    scenario: str = Form("Escenario central"), base_year: int = Form(...), short_horizon: int = Form(...), medium_horizon: int = Form(...),
    long_horizon: int = Form(...), currency: str = Form("COP"), owner: str = Form(...), status: str = Form("En evaluación"), notes: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_risk")
    organization_id = int(user["organization_id"])
    if not (base_year <= short_horizon <= medium_horizon <= long_horizon):
        raise HTTPException(400, "Los horizontes deben estar ordenados desde el año base hasta el largo plazo")
    summary = assessment_summary(session, organization_id)
    assessment = summary["assessment"] or ClimateRiskAssessment(organization_id=organization_id, name=name.strip(), created_by=str(user["email"]))
    if not summary["assessment"]:
        session.add(assessment)
    assessment.name = name.strip(); assessment.inventory_id = int(inventory_id) if inventory_id else None
    assessment.methodology = methodology.strip(); assessment.scenario = scenario.strip(); assessment.base_year = base_year
    assessment.short_horizon = short_horizon; assessment.medium_horizon = medium_horizon; assessment.long_horizon = long_horizon
    assessment.currency = currency.strip().upper()[:20]; assessment.owner = owner.strip(); assessment.status = status; assessment.notes = notes.strip()
    refresh_assessment_status(session, assessment, str(user["email"])) if assessment.id else None
    add_audit(session, organization_id, str(user["email"]), "ACTUALIZAR", "Evaluación climática", assessment.name, new_value=assessment.status)
    session.commit(); set_flash(request, "Evaluación climática guardada.")
    return RedirectResponse("/riesgos-climaticos", status_code=303)

@app.post("/riesgos-climaticos/riesgos/nuevo")
def climate_risk_create(
    request: Request, risk_type: str = Form(...), category: str = Form(...), hazard: str = Form(...), description: str = Form(""),
    location: str = Form("Corporativo"), value_chain_stage: str = Form("Operación propia"), time_horizon: str = Form("Mediano plazo"),
    scenario: str = Form("Escenario central"), likelihood: int = Form(...), financial_impact: int = Form(...), operational_impact: int = Form(...),
    reputational_impact: int = Form(...), control_effectiveness: int = Form(0), financial_exposure: float = Form(0), owner: str = Form(...),
    response_strategy: str = Form("Mitigar"), response_detail: str = Form(""), status: str = Form("Abierto"), source_reference: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_risk")
    organization_id = int(user["organization_id"]); summary = assessment_summary(session, organization_id)
    assessment = summary["assessment"]
    if not assessment: raise HTTPException(409, "Primero crea la evaluación climática")
    if risk_type not in {"Físico", "Transición", "Oportunidad"}: raise HTTPException(400, "Tipo de riesgo inválido")
    likelihood = max(1, min(5, likelihood)); financial_impact = max(1, min(5, financial_impact))
    operational_impact = max(1, min(5, operational_impact)); reputational_impact = max(1, min(5, reputational_impact))
    inherent, residual = calculate_risk_scores(likelihood, financial_impact, operational_impact, reputational_impact, control_effectiveness)
    risk = ClimateRisk(
        assessment_id=assessment.id, organization_id=organization_id, risk_type=risk_type, category=category.strip(), hazard=hazard.strip(),
        description=description.strip(), location=location.strip(), value_chain_stage=value_chain_stage.strip(), time_horizon=time_horizon,
        scenario=scenario.strip(), likelihood=likelihood, financial_impact=financial_impact, operational_impact=operational_impact,
        reputational_impact=reputational_impact, inherent_score=inherent, control_effectiveness=max(0, min(100, control_effectiveness)),
        residual_score=residual, financial_exposure=max(0, financial_exposure), owner=owner.strip(), response_strategy=response_strategy,
        response_detail=response_detail.strip(), status=status, source_reference=source_reference.strip(), created_by=str(user["email"]),
    )
    session.add(risk); add_audit(session, organization_id, str(user["email"]), "CREAR", "Riesgo climático", risk.hazard, new_value=f"{risk_type} · {risk_level(residual)}")
    session.commit(); set_flash(request, "Riesgo climático registrado.")
    return RedirectResponse("/riesgos-climaticos", status_code=303)

@app.post("/riesgos-climaticos/riesgos/{risk_id}/actualizar")
def climate_risk_update(
    risk_id: int, request: Request, likelihood: int = Form(...), financial_impact: int = Form(...), operational_impact: int = Form(...),
    reputational_impact: int = Form(...), financial_exposure: float = Form(0), owner: str = Form(...), response_strategy: str = Form(...),
    response_detail: str = Form(""), status: str = Form(...), source_reference: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_risk")
    risk = session.get(ClimateRisk, risk_id)
    if not risk or risk.organization_id != int(user["organization_id"]): raise HTTPException(404, "Riesgo no encontrado")
    risk.likelihood=max(1,min(5,likelihood)); risk.financial_impact=max(1,min(5,financial_impact)); risk.operational_impact=max(1,min(5,operational_impact)); risk.reputational_impact=max(1,min(5,reputational_impact))
    risk.financial_exposure=max(0, financial_exposure); risk.owner=owner.strip(); risk.response_strategy=response_strategy; risk.response_detail=response_detail.strip(); risk.status=status; risk.source_reference=source_reference.strip()
    synchronize_control_effectiveness(session, risk)
    add_audit(session, risk.organization_id, str(user["email"]), "ACTUALIZAR", "Riesgo climático", risk.hazard, new_value=f"Residual {risk.residual_score}")
    session.commit(); set_flash(request, "Riesgo actualizado.")
    return RedirectResponse("/riesgos-climaticos", status_code=303)

@app.post("/riesgos-climaticos/controles/nuevo")
def climate_control_create(
    request: Request, risk_id: int = Form(...), name: str = Form(...), control_type: str = Form(...), owner: str = Form(...),
    status: str = Form(...), effectiveness: int = Form(...), implementation_date: str = Form(""), next_review: str = Form(""),
    annual_cost: float = Form(0), evidence: str = Form(""), session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_risk")
    organization_id = int(user["organization_id"]); risk = session.get(ClimateRisk, risk_id)
    if not risk or risk.organization_id != organization_id: raise HTTPException(404, "Riesgo no encontrado")
    control = ClimateRiskControl(risk_id=risk.id, organization_id=organization_id, name=name.strip(), control_type=control_type,
        owner=owner.strip(), status=status, effectiveness=max(0, min(100, effectiveness)),
        implementation_date=parse_date(implementation_date) if implementation_date else None, next_review=parse_date(next_review) if next_review else None,
        annual_cost=max(0, annual_cost), evidence=evidence.strip(), created_by=str(user["email"]))
    session.add(control); session.flush(); synchronize_control_effectiveness(session, risk)
    add_audit(session, organization_id, str(user["email"]), "CREAR", "Control climático", control.name, new_value=f"Efectividad {control.effectiveness}%")
    session.commit(); set_flash(request, "Control registrado y riesgo residual recalculado.")
    return RedirectResponse("/riesgos-climaticos", status_code=303)

@app.post("/riesgos-climaticos/hoja-ruta")
def climate_roadmap_save(
    request: Request, name: str = Form(...), baseline_year: int = Form(...), target_year: int = Form(...), owner: str = Form(...),
    governance: str = Form(""), approved_budget: float = Form(0), status: str = Form(...), notes: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_risk")
    organization_id = int(user["organization_id"]); summary=assessment_summary(session, organization_id); assessment=summary["assessment"]
    if target_year < baseline_year: raise HTTPException(400, "El año objetivo no puede ser anterior al año base")
    if not assessment: raise HTTPException(409, "Primero crea la evaluación climática")
    roadmap = summary["roadmap"] or ClimateTransitionRoadmap(organization_id=organization_id, assessment_id=assessment.id, name=name.strip(), created_by=str(user["email"]))
    if not summary["roadmap"]: session.add(roadmap)
    roadmap.name=name.strip(); roadmap.baseline_year=baseline_year; roadmap.target_year=target_year; roadmap.owner=owner.strip(); roadmap.governance=governance.strip(); roadmap.approved_budget=max(0, approved_budget); roadmap.status=status; roadmap.notes=notes.strip()
    add_audit(session, organization_id, str(user["email"]), "ACTUALIZAR", "Hoja de ruta climática", roadmap.name, new_value=roadmap.status)
    session.commit(); set_flash(request, "Hoja de ruta guardada.")
    return RedirectResponse("/riesgos-climaticos", status_code=303)

@app.post("/riesgos-climaticos/acciones/nueva")
def climate_action_create(
    request: Request, risk_id: str = Form(""), category: str = Form(...), title: str = Form(...), description: str = Form(""), owner: str = Form(...),
    start_date: str = Form(""), end_date: str = Form(""), priority: str = Form("Media"), status: str = Form("Planeada"), progress: int = Form(0),
    expected_reduction_tco2e: float = Form(0), capex: float = Form(0), annual_opex: float = Form(0), annual_savings: float = Form(0),
    avoided_loss: float = Form(0), indicator: str = Form(""), target_value: float = Form(0), current_value: float = Form(0), unit: str = Form(""),
    dependencies: str = Form(""), evidence_note: str = Form(""), session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_risk")
    organization_id=int(user["organization_id"]); summary=assessment_summary(session, organization_id); roadmap=summary["roadmap"]
    parsed_start = parse_date(start_date) if start_date else None; parsed_end = parse_date(end_date) if end_date else None
    if parsed_start and parsed_end and parsed_end < parsed_start: raise HTTPException(400, "La fecha final no puede ser anterior a la fecha inicial")
    if not roadmap: raise HTTPException(409, "Primero crea la hoja de ruta")
    linked_risk = session.get(ClimateRisk, int(risk_id)) if risk_id else None
    if linked_risk and linked_risk.organization_id != organization_id: raise HTTPException(404, "Riesgo no encontrado")
    action=ClimateTransitionAction(roadmap_id=roadmap.id, organization_id=organization_id, risk_id=linked_risk.id if linked_risk else None,
        category=category.strip(), title=title.strip(), description=description.strip(), owner=owner.strip(), start_date=parsed_start,
        end_date=parsed_end, priority=priority, status=status, progress=max(0,min(100,progress)), expected_reduction_tco2e=max(0,expected_reduction_tco2e),
        capex=max(0,capex), annual_opex=max(0,annual_opex), annual_savings=max(0,annual_savings), avoided_loss=max(0,avoided_loss), indicator=indicator.strip(),
        target_value=target_value, current_value=current_value, unit=unit.strip(), dependencies=dependencies.strip(), evidence_note=evidence_note.strip(), created_by=str(user["email"]))
    session.add(action); add_audit(session, organization_id, str(user["email"]), "CREAR", "Acción climática", action.title, new_value=action.status)
    session.commit(); set_flash(request, "Acción añadida a la hoja de ruta.")
    return RedirectResponse("/riesgos-climaticos", status_code=303)

@app.post("/riesgos-climaticos/acciones/{action_id}/estado")
def climate_action_update(
    action_id: int, request: Request, status: str = Form(...), progress: int = Form(...), current_value: float = Form(0), evidence_note: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_risk")
    action=session.get(ClimateTransitionAction, action_id)
    if not action or action.organization_id != int(user["organization_id"]): raise HTTPException(404, "Acción no encontrada")
    action.status=status; action.progress=max(0,min(100,progress)); action.current_value=current_value; action.evidence_note=evidence_note.strip()
    add_audit(session, action.organization_id, str(user["email"]), "ACTUALIZAR", "Acción climática", action.title, new_value=f"{status} · {action.progress}%")
    session.commit(); set_flash(request, "Avance de la acción actualizado.")
    return RedirectResponse("/riesgos-climaticos", status_code=303)

@app.get("/riesgos-climaticos/exportar.xlsx")
def climate_risk_export(session: Session = Depends(get_db), user: dict = Depends(require_user)):
    _require_climate_risk_view(user); organization_id=int(user["organization_id"]); summary=assessment_summary(session, organization_id)
    wb=Workbook(); ws=wb.active; ws.title="Resumen"
    ws.append(["Evaluación", summary["assessment"].name if summary["assessment"] else ""]); ws.append(["Riesgos", summary["counts"]["total"]]); ws.append(["Exposición bruta", summary["financial"]["gross_exposure"]]); ws.append(["Exposición residual", summary["financial"]["residual_exposure"]]); ws.append(["Exposición evitada", summary["financial"]["avoided_exposure"]]); ws.append(["Valor de oportunidades", summary["financial"]["opportunity_value"]]); ws.append(["Costo anual de controles", summary["financial"]["control_cost"]]); ws.append(["Preparación", summary["readiness_score"]])
    ws2=wb.create_sheet("Riesgos"); ws2.append(["Tipo","Categoría","Riesgo u oportunidad","Ubicación","Horizonte","Probabilidad","Impacto máximo","Inherente","Controles %","Residual","Nivel","Exposición","Responsable","Estrategia","Estado","Fuente"])
    for risk in summary["risks"]: ws2.append([risk.risk_type,risk.category,risk.hazard,risk.location,risk.time_horizon,risk.likelihood,max(risk.financial_impact,risk.operational_impact,risk.reputational_impact),risk.inherent_score,risk.control_effectiveness,risk.residual_score,risk_level(risk.residual_score),risk.financial_exposure,risk.owner,risk.response_strategy,risk.status,risk.source_reference])
    ws3=wb.create_sheet("Controles"); ws3.append(["Riesgo","Control","Tipo","Responsable","Estado","Efectividad %","Costo anual","Próxima revisión","Evidencia"])
    risk_map={risk.id:risk.hazard for risk in summary["risks"]}
    for control in summary["controls"]: ws3.append([risk_map.get(control.risk_id,""),control.name,control.control_type,control.owner,control.status,control.effectiveness,control.annual_cost,control.next_review,control.evidence])
    ws4=wb.create_sheet("Hoja de ruta"); ws4.append(["Categoría","Acción","Riesgo vinculado","Responsable","Inicio","Fin","Prioridad","Estado","Avance %","Reducción tCO2e","CAPEX","OPEX anual","Ahorro anual","Pérdida evitada","Indicador","Meta","Actual","Unidad","Dependencias"])
    for action in summary["actions"]: ws4.append([action.category,action.title,risk_map.get(action.risk_id,""),action.owner,action.start_date,action.end_date,action.priority,action.status,action.progress,action.expected_reduction_tco2e,action.capex,action.annual_opex,action.annual_savings,action.avoided_loss,action.indicator,action.target_value,action.current_value,action.unit,action.dependencies])
    buffer=BytesIO(); wb.save(buffer)
    return Response(content=buffer.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="riesgos_climaticos_{organization_id}.xlsx"'})

def _require_climate_disclosure_view(user: dict[str, object]) -> None:
    capabilities = user["capabilities"]
    if "view_climate_disclosure" not in capabilities and "manage_climate_disclosure" not in capabilities:
        raise HTTPException(403, "Tu rol no tiene acceso a divulgación climática")

@app.get("/divulgacion-climatica", response_class=HTMLResponse)
def climate_disclosure_page(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    _require_climate_disclosure_view(user)
    organization_id = int(user["organization_id"])
    comparison = scenario_comparison(session, organization_id)
    disclosure = disclosure_summary(session, organization_id)
    board = board_summary(session, organization_id)
    inventories = list(session.scalars(
        select(Inventory).where(Inventory.organization_id == organization_id).order_by(Inventory.start_date.desc())
    ))
    return templates.TemplateResponse(
        request=request, name="climate_disclosure.html",
        context=common_context(
            request, session, user, "climate_disclosure", comparison=comparison,
            disclosure=disclosure, board=board, inventories=inventories, today=date.today(),
        ),
    )

@app.post("/divulgacion-climatica/escenarios/nuevo")
def climate_scenario_create(
    request: Request, name: str = Form(...), code: str = Form(...), scenario_type: str = Form(...),
    temperature_pathway: str = Form("No especificada"), physical_multiplier: float = Form(1.0),
    transition_multiplier: float = Form(1.0), opportunity_multiplier: float = Form(1.0),
    carbon_price_2030: float = Form(0), energy_cost_change_pct: float = Form(0),
    demand_change_pct: float = Form(0), probability_weight: float = Form(0), narrative: str = Form(""),
    source_reference: str = Form(""), status: str = Form("Activo"),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_disclosure")
    organization_id = int(user["organization_id"])
    normalized_code = code.strip().upper()[:40]
    duplicate = session.scalar(select(ClimateScenarioDefinition).where(
        ClimateScenarioDefinition.organization_id == organization_id,
        ClimateScenarioDefinition.code == normalized_code,
    ))
    if duplicate:
        raise HTTPException(409, "Ya existe un escenario con ese código")
    comparison = scenario_comparison(session, organization_id)
    assessment = comparison["risk_summary"]["assessment"]
    scenario = ClimateScenarioDefinition(
        organization_id=organization_id, assessment_id=assessment.id if assessment else None,
        name=name.strip(), code=normalized_code, scenario_type=scenario_type.strip(),
        temperature_pathway=temperature_pathway.strip(), physical_multiplier=max(0.1, min(3.0, physical_multiplier)),
        transition_multiplier=max(0.1, min(3.0, transition_multiplier)),
        opportunity_multiplier=max(0.1, min(3.0, opportunity_multiplier)),
        carbon_price_2030=max(0, carbon_price_2030), energy_cost_change_pct=max(-100, min(500, energy_cost_change_pct)),
        demand_change_pct=max(-100, min(500, demand_change_pct)), probability_weight=max(0, min(100, probability_weight)),
        narrative=narrative.strip(), source_reference=source_reference.strip(), status=status, created_by=str(user["email"]),
    )
    session.add(scenario)
    add_audit(session, organization_id, str(user["email"]), "CREAR", "Escenario climático", scenario.name, new_value=scenario.code)
    session.commit(); set_flash(request, "Escenario climático registrado.")
    return RedirectResponse("/divulgacion-climatica", status_code=303)

@app.post("/divulgacion-climatica/escenarios/{scenario_id}/actualizar")
def climate_scenario_update(
    scenario_id: int, request: Request, physical_multiplier: float = Form(...), transition_multiplier: float = Form(...),
    opportunity_multiplier: float = Form(...), carbon_price_2030: float = Form(0),
    energy_cost_change_pct: float = Form(0), demand_change_pct: float = Form(0),
    probability_weight: float = Form(0), narrative: str = Form(""), source_reference: str = Form(""),
    status: str = Form("Activo"), session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_disclosure")
    scenario = session.get(ClimateScenarioDefinition, scenario_id)
    if not scenario or scenario.organization_id != int(user["organization_id"]):
        raise HTTPException(404, "Escenario no encontrado")
    scenario.physical_multiplier = max(0.1, min(3.0, physical_multiplier))
    scenario.transition_multiplier = max(0.1, min(3.0, transition_multiplier))
    scenario.opportunity_multiplier = max(0.1, min(3.0, opportunity_multiplier))
    scenario.carbon_price_2030 = max(0, carbon_price_2030)
    scenario.energy_cost_change_pct = max(-100, min(500, energy_cost_change_pct))
    scenario.demand_change_pct = max(-100, min(500, demand_change_pct))
    scenario.probability_weight = max(0, min(100, probability_weight))
    scenario.narrative = narrative.strip(); scenario.source_reference = source_reference.strip(); scenario.status = status
    add_audit(session, scenario.organization_id, str(user["email"]), "ACTUALIZAR", "Escenario climático", scenario.name, new_value=f"Peso {scenario.probability_weight}%")
    session.commit(); set_flash(request, "Supuestos del escenario actualizados.")
    return RedirectResponse("/divulgacion-climatica", status_code=303)

@app.post("/divulgacion-climatica/declaracion")
def climate_disclosure_save(
    request: Request, title: str = Form(...), inventory_id: str = Form(""), framework: str = Form(...),
    reporting_period: str = Form(...), scope_description: str = Form(""), materiality_basis: str = Form(""),
    owner: str = Form(...), status: str = Form("Borrador"), notes: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_disclosure")
    organization_id = int(user["organization_id"])
    summary = disclosure_summary(session, organization_id)
    statement = summary["statement"] or ClimateDisclosureStatement(organization_id=organization_id, title=title.strip(), created_by=str(user["email"]))
    if not summary["statement"]:
        session.add(statement)
    statement.title = title.strip(); statement.inventory_id = int(inventory_id) if inventory_id else None
    statement.framework = framework.strip(); statement.reporting_period = reporting_period.strip()
    statement.scope_description = scope_description.strip(); statement.materiality_basis = materiality_basis.strip()
    statement.owner = owner.strip(); statement.status = status; statement.notes = notes.strip()
    if status == "Aprobada":
        ensure_capability(user, "approve")
        statement.approved_by = str(user["email"]); statement.approved_at = datetime.now(UTC)
    add_audit(session, organization_id, str(user["email"]), "ACTUALIZAR", "Divulgación climática", statement.title, new_value=status)
    session.commit(); set_flash(request, "Ficha de divulgación guardada.")
    return RedirectResponse("/divulgacion-climatica", status_code=303)

@app.post("/divulgacion-climatica/requisitos/nuevo")
def climate_requirement_create(
    request: Request, pillar: str = Form(...), code: str = Form(...), requirement: str = Form(...),
    response: str = Form(""), status: str = Form("Pendiente"), evidence_reference: str = Form(""),
    owner: str = Form(...), due_date: str = Form(""), session: Session = Depends(get_db),
    user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_disclosure")
    organization_id = int(user["organization_id"]); summary = disclosure_summary(session, organization_id)
    if status not in {"Completo", "Parcial", "Pendiente", "No aplica"}:
        raise HTTPException(400, "Estado de requisito inválido")
    statement = summary["statement"]
    if not statement:
        raise HTTPException(409, "Primero crea la ficha de divulgación")
    normalized_code = code.strip().upper()[:40]
    duplicate = session.scalar(select(ClimateDisclosureRequirement).where(
        ClimateDisclosureRequirement.statement_id == statement.id,
        ClimateDisclosureRequirement.code == normalized_code,
    ))
    if duplicate:
        raise HTTPException(409, "Ya existe un requisito con ese código")
    item = ClimateDisclosureRequirement(
        statement_id=statement.id, organization_id=organization_id, pillar=pillar.strip(), code=normalized_code,
        requirement=requirement.strip(), response=response.strip(), status=status,
        evidence_reference=evidence_reference.strip(), owner=owner.strip(),
        due_date=parse_date(due_date) if due_date else None, updated_by=str(user["email"]),
    )
    session.add(item); add_audit(session, organization_id, str(user["email"]), "CREAR", "Requisito de divulgación", item.code, new_value=item.pillar)
    session.commit(); set_flash(request, "Requisito de divulgación registrado.")
    return RedirectResponse("/divulgacion-climatica", status_code=303)

@app.post("/divulgacion-climatica/requisitos/{requirement_id}/actualizar")
def climate_requirement_update(
    requirement_id: int, request: Request, response: str = Form(""), status: str = Form(...),
    evidence_reference: str = Form(""), owner: str = Form(...), due_date: str = Form(""),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_disclosure")
    requirement = session.get(ClimateDisclosureRequirement, requirement_id)
    if not requirement or requirement.organization_id != int(user["organization_id"]):
        raise HTTPException(404, "Requisito no encontrado")
    if status not in {"Completo", "Parcial", "Pendiente", "No aplica"}:
        raise HTTPException(400, "Estado de requisito inválido")
    requirement.response = response.strip(); requirement.status = status
    requirement.evidence_reference = evidence_reference.strip(); requirement.owner = owner.strip()
    requirement.due_date = parse_date(due_date) if due_date else None; requirement.updated_by = str(user["email"])
    add_audit(session, requirement.organization_id, str(user["email"]), "ACTUALIZAR", "Requisito de divulgación", requirement.code, new_value=status)
    session.commit(); set_flash(request, "Requisito de divulgación actualizado.")
    return RedirectResponse("/divulgacion-climatica", status_code=303)

@app.post("/divulgacion-climatica/comite")
def climate_board_save(
    request: Request, title: str = Form(...), meeting_date: str = Form(""), audience: str = Form("Comité directivo"),
    status: str = Form("Borrador"), executive_summary: str = Form(""), decisions_required: str = Form(""),
    key_message: str = Form(""), prepared_by: str = Form(...),
    session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_disclosure")
    organization_id = int(user["organization_id"])
    summary = board_summary(session, organization_id)
    briefing = summary["briefing"] or ClimateBoardBriefing(organization_id=organization_id, title=title.strip(), created_by=str(user["email"]))
    if not summary["briefing"]:
        session.add(briefing)
    risk_assessment = summary["risk_summary"]["assessment"]
    statement = summary["disclosure"]["statement"]
    briefing.assessment_id = risk_assessment.id if risk_assessment else None
    briefing.disclosure_id = statement.id if statement else None
    briefing.title = title.strip(); briefing.meeting_date = parse_date(meeting_date) if meeting_date else None
    briefing.audience = audience.strip(); briefing.status = status; briefing.executive_summary = executive_summary.strip()
    briefing.decisions_required = decisions_required.strip(); briefing.key_message = key_message.strip(); briefing.prepared_by = prepared_by.strip()
    if status == "Aprobado":
        ensure_capability(user, "approve")
        briefing.approved_by = str(user["email"]); briefing.approved_at = datetime.now(UTC)
    add_audit(session, organization_id, str(user["email"]), "ACTUALIZAR", "Informe de comité", briefing.title, new_value=status)
    session.commit(); set_flash(request, "Informe para comité actualizado.")
    return RedirectResponse("/divulgacion-climatica", status_code=303)

@app.post("/divulgacion-climatica/decisiones/nueva")
def climate_board_decision_create(
    request: Request, topic: str = Form(...), decision: str = Form(""), owner: str = Form(...),
    due_date: str = Form(""), status: str = Form("Pendiente"), rationale: str = Form(""),
    evidence_reference: str = Form(""), session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_disclosure")
    organization_id = int(user["organization_id"]); summary = board_summary(session, organization_id)
    briefing = summary["briefing"]
    if not briefing:
        raise HTTPException(409, "Primero crea el informe para comité")
    item = ClimateBoardDecision(
        briefing_id=briefing.id, organization_id=organization_id, topic=topic.strip(), decision=decision.strip(),
        owner=owner.strip(), due_date=parse_date(due_date) if due_date else None, status=status,
        rationale=rationale.strip(), evidence_reference=evidence_reference.strip(), created_by=str(user["email"]),
    )
    session.add(item); add_audit(session, organization_id, str(user["email"]), "CREAR", "Decisión de comité", item.topic, new_value=status)
    session.commit(); set_flash(request, "Decisión registrada.")
    return RedirectResponse("/divulgacion-climatica", status_code=303)

@app.post("/divulgacion-climatica/decisiones/{decision_id}/estado")
def climate_board_decision_update(
    decision_id: int, request: Request, decision: str = Form(""), owner: str = Form(...),
    due_date: str = Form(""), status: str = Form(...), rationale: str = Form(""),
    evidence_reference: str = Form(""), session: Session = Depends(get_db), user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_climate_disclosure")
    item = session.get(ClimateBoardDecision, decision_id)
    if not item or item.organization_id != int(user["organization_id"]):
        raise HTTPException(404, "Decisión no encontrada")
    item.decision = decision.strip(); item.owner = owner.strip(); item.due_date = parse_date(due_date) if due_date else None
    item.status = status; item.rationale = rationale.strip(); item.evidence_reference = evidence_reference.strip()
    add_audit(session, item.organization_id, str(user["email"]), "ACTUALIZAR", "Decisión de comité", item.topic, new_value=status)
    session.commit(); set_flash(request, "Estado de la decisión actualizado.")
    return RedirectResponse("/divulgacion-climatica", status_code=303)

@app.get("/divulgacion-climatica/exportar.xlsx")
def climate_disclosure_export(session: Session = Depends(get_db), user: dict = Depends(require_user)):
    _require_climate_disclosure_view(user)
    organization_id = int(user["organization_id"])
    comparison = scenario_comparison(session, organization_id); disclosure = disclosure_summary(session, organization_id); board = board_summary(session, organization_id)
    wb = Workbook(); ws = wb.active; ws.title = "Comparación"
    ws.append(["Escenario", "Código", "Trayectoria", "Probabilidad %", "Exposición", "Costo carbono", "Oportunidad", "Presión neta", "Presión ponderada", "Resiliencia", "Riesgos críticos"])
    for result in comparison["results"]:
        scenario = result["scenario"]
        ws.append([scenario.name, scenario.code, scenario.temperature_pathway, scenario.probability_weight, result["downside_exposure"], result["carbon_cost"], result["opportunity_value"], result["net_financial_pressure"], result["weighted_pressure"], result["resilience_score"], result["critical_risks"]])
    ws2 = wb.create_sheet("Supuestos"); ws2.append(["Escenario", "Tipo", "Multiplicador físico", "Multiplicador transición", "Multiplicador oportunidad", "Precio carbono 2030", "Cambio energía %", "Cambio demanda %", "Narrativa", "Fuente", "Estado"])
    for scenario in comparison["scenarios"]:
        ws2.append([scenario.name, scenario.scenario_type, scenario.physical_multiplier, scenario.transition_multiplier, scenario.opportunity_multiplier, scenario.carbon_price_2030, scenario.energy_cost_change_pct, scenario.demand_change_pct, scenario.narrative, scenario.source_reference, scenario.status])
    ws3 = wb.create_sheet("Divulgación"); ws3.append(["Pilar", "Código", "Requisito", "Respuesta", "Estado", "Evidencia", "Responsable", "Vencimiento"])
    for requirement in disclosure["requirements"]:
        ws3.append([requirement.pillar, requirement.code, requirement.requirement, requirement.response, requirement.status, requirement.evidence_reference, requirement.owner, requirement.due_date])
    ws4 = wb.create_sheet("Decisiones"); ws4.append(["Tema", "Decisión", "Responsable", "Vencimiento", "Estado", "Justificación", "Evidencia"])
    for item in board["decisions"]:
        ws4.append([item.topic, item.decision, item.owner, item.due_date, item.status, item.rationale, item.evidence_reference])
    buffer = BytesIO(); wb.save(buffer)
    return Response(content=buffer.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="divulgacion_climatica_{organization_id}.xlsx"'})

@app.get("/divulgacion-climatica/comite.pdf")
def climate_board_pdf(session: Session = Depends(get_db), user: dict = Depends(require_user)):
    _require_climate_disclosure_view(user)
    organization_id = int(user["organization_id"]); org = session.get(Organization, organization_id)
    summary = board_summary(session, organization_id)
    content, digest = build_board_pdf(summary, org.name)
    briefing = summary["briefing"]
    if briefing:
        briefing.document_hash = digest
        session.commit()
    return Response(content=content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="informe_comite_climatico_{organization_id}.pdf"', "X-Document-SHA256": digest})

@app.get("/consolidacion", response_class=HTMLResponse)
def consolidation_page(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "view_consolidation")
    summary = consolidation_summary(session, int(user["organization_id"]), BASE_DIR.parent)
    architecture = domain_architecture_summary(app, BASE_DIR.parent)
    return templates.TemplateResponse(
        request=request,
        name="consolidation.html",
        context=common_context(
            request,
            session,
            user,
            "consolidation",
            summary=summary,
            domain_architecture=architecture,
        ),
    )

@app.post("/consolidacion/hallazgos/{finding_id}")
def update_consolidation_finding(
    finding_id: int,
    request: Request,
    status: str = Form(...),
    owner: str = Form(""),
    target_version: str = Form("V1.0"),
    evidence: str = Form(""),
    session: Session = Depends(get_db),
    user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_consolidation")
    finding = session.scalar(select(ConsolidationFinding).where(
        ConsolidationFinding.id == finding_id,
        ConsolidationFinding.organization_id == int(user["organization_id"]),
    ))
    if not finding:
        raise HTTPException(404, "Hallazgo no encontrado")
    if status not in {"Abierto", "En curso", "Bloqueado", "Resuelto", "Aceptado"}:
        raise HTTPException(400, "Estado inválido")
    previous = finding.status
    finding.status = status
    finding.owner = owner.strip() or finding.owner
    finding.target_version = target_version.strip() or finding.target_version
    finding.evidence = evidence.strip()
    add_audit(session, int(user["organization_id"]), str(user["email"]), "ACTUALIZAR", "Hallazgo de consolidación", finding.code, previous_value=previous, new_value=status, detail=finding.title)
    session.commit()
    set_flash(request, f"Hallazgo {finding.code} actualizado.")
    return RedirectResponse("/consolidacion#hallazgos", status_code=303)

@app.post("/consolidacion/puertas/{gate_id}")
def update_release_gate(
    gate_id: int,
    request: Request,
    status: str = Form(...),
    responsible: str = Form(""),
    evidence: str = Form(""),
    notes: str = Form(""),
    session: Session = Depends(get_db),
    user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_consolidation")
    gate = session.scalar(select(ReleaseGate).where(
        ReleaseGate.id == gate_id,
        ReleaseGate.organization_id == int(user["organization_id"]),
    ))
    if not gate:
        raise HTTPException(404, "Puerta de salida no encontrada")
    if status not in {"Pendiente", "Parcial", "En revisión", "Aprobado", "Bloqueado"}:
        raise HTTPException(400, "Estado inválido")
    previous = gate.status
    gate.status = status
    gate.responsible = responsible.strip() or gate.responsible
    gate.evidence = evidence.strip()
    gate.notes = notes.strip()
    add_audit(session, int(user["organization_id"]), str(user["email"]), "ACTUALIZAR", "Puerta V1.0", gate.code, previous_value=previous, new_value=status, detail=gate.name)
    session.commit()
    set_flash(request, f"Puerta {gate.code} actualizada.")
    return RedirectResponse("/consolidacion#puertas", status_code=303)

@app.post("/consolidacion/recorridos/{validation_id}")
def update_journey_validation(
    validation_id: int,
    request: Request,
    status: str = Form(...),
    notes: str = Form(""),
    session: Session = Depends(get_db),
    user: dict = Depends(require_user),
):
    ensure_capability(user, "manage_consolidation")
    validation = session.scalar(select(JourneyValidation).where(
        JourneyValidation.id == validation_id,
        JourneyValidation.organization_id == int(user["organization_id"]),
    ))
    if not validation:
        raise HTTPException(404, "Recorrido no encontrado")
    if status not in {"No probado", "En prueba", "Con bloqueos", "Aprobado"}:
        raise HTTPException(400, "Estado inválido")
    previous = validation.status
    validation.status = status
    validation.notes = notes.strip()
    validation.tested_by = str(user["email"]) if status != "No probado" else ""
    validation.tested_at = datetime.now(UTC) if status != "No probado" else None
    add_audit(session, int(user["organization_id"]), str(user["email"]), "VALIDAR", "Recorrido por rol", validation.journey_code, previous_value=previous, new_value=status, detail=validation.notes)
    session.commit()
    set_flash(request, f"Recorrido {validation.journey_code} actualizado.")
    return RedirectResponse("/consolidacion#recorridos", status_code=303)

@app.get("/consolidacion/exportar.xlsx")
def export_consolidation(session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "view_consolidation")
    summary = consolidation_summary(session, int(user["organization_id"]), BASE_DIR.parent)
    content = build_consolidation_workbook(summary)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="consolidacion_v1_0.xlsx"'},
    )

@app.get("/api/arquitectura/resumen")
def architecture_api(user: dict = Depends(require_user)):
    ensure_capability(user, "view_consolidation")
    return domain_architecture_summary(app, BASE_DIR.parent)

@app.get("/api/consolidacion/resumen")
def consolidation_api(session: Session = Depends(get_db), user: dict = Depends(require_user)):
    ensure_capability(user, "view_consolidation")
    summary = consolidation_summary(session, int(user["organization_id"]), BASE_DIR.parent)
    return Response(content=summary_json(summary), media_type="application/json")

register_organization_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash
)
register_information_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash,
    parse_date, get_inventory, ensure_inventory_editable, quality_from, safe_filename,
    format_bytes, ALLOWED_UPLOAD_EXTENSIONS, MAX_UPLOAD_SIZE, ALLOWED_UNITS,
    DATA_ORIGINS, _parse_excel_period,
)
register_review_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash,
    parse_date, get_inventory, get_source_for_user, ensure_inventory_editable,
    review_gate_summary, clone_inventory_version,
)

register_user_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash
)
register_inventory_routes(
    app,
    templates,
    common_context,
    require_user,
    ensure_capability,
    set_flash,
    parse_date,
    get_inventory,
    get_source_for_user,
    ensure_inventory_editable,
    inventory_metrics,
    ALLOWED_UNITS,
    DATA_ORIGINS,
)
register_report_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash, get_inventory
)

register_methodology_core_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash
)
register_methodology_closure_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash, get_inventory, ensure_inventory_editable
)

register_colombia_library_routes(
    app, templates, common_context, require_user, ensure_capability
)

register_pilot_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash
)

register_pilot_execution_routes(
    app, templates, common_context, require_user, set_flash
)

register_data_quality_routes(
    app, templates, common_context, require_user, set_flash
)
register_period_close_routes(
    app, templates, common_context, require_user, set_flash
)
register_operational_import_routes(
    app, templates, common_context, require_user, set_flash, INSTANCE_DIR, MAX_UPLOAD_SIZE
)
register_operations_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash
)
register_demo_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash
)
register_product_intelligence_routes(
    app, templates, common_context, require_user, ensure_capability, set_flash, settings
)

@app.get("/modulos", response_class=HTMLResponse)
def modules_page(request: Request, session: Session = Depends(get_db), user: dict = Depends(require_user)):
    return templates.TemplateResponse(
        request=request,
        name="modules.html",
        context=common_context(request, session, user, "modules", modules=PRODUCT_MODULES),
    )

@app.get("/api/health")
def health():
    return {"status": "ok", "app": settings.app_name, "version": settings.version, "environment": settings.environment}

@app.get("/api/ready")
def ready():
    snapshot = diagnostic_snapshot()
    status_code = 200 if snapshot["status"] == "ready" else 503
    return Response(
        content=json.dumps(snapshot, ensure_ascii=False, default=str),
        media_type="application/json",
        status_code=status_code,
    )
