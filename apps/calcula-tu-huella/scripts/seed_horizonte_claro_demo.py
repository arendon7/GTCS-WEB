from __future__ import annotations

import argparse
import csv
import getpass
import hashlib
import io
import json
import os
import sys as _sys
from datetime import date
from pathlib import Path as _BootstrapPath
from typing import Mapping

_PROJECT_ROOT = _BootstrapPath(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_PROJECT_ROOT))

import sys
from pathlib import Path

from app.config import INSTANCE_DIR, settings
from app.database import (
    ActivityData,
    AppUser,
    DataRequest,
    EmissionSource,
    EvidenceDocument,
    Facility,
    Inventory,
    InventoryFacility,
    Organization,
    OrganizationMembership,
    ReviewObservation,
    SessionLocal,
    add_audit,
    hash_password,
    init_db,
    refresh_progress,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session


SEED_ID = "HORIZONTE-CLARO-SYNTHETIC-2025-V1"
ORG_NAME = "Centro Médico Horizonte Claro S.A.S. · Demo"
INVENTORY_NAME = "Inventario organizacional 2025 · Horizonte Claro (demo)"
ROLE_ACCOUNTS = {
    "admin": ("horizonte-admin@demo.local", "Administración demo", "Administrador"),
    "cliente": ("horizonte-cliente@demo.local", "Responsable de información demo", "Cliente"),
    "revisor": ("horizonte-revisor@demo.local", "Revisor independiente demo", "Revisor"),
}

SOURCES = (
    ("Electricidad comprada en instalaciones", 2, "Energía adquirida", "kWh"),
    ("Combustibles de plantas de emergencia", 1, "Combustión estacionaria", "L"),
    ("Fugas de refrigerantes y gases de climatización", 1, "Emisiones fugitivas", "kg"),
    ("Gases anestésicos o medicinales liberados", 1, "Emisiones de proceso", "kg"),
    ("Insumos y servicios de salud adquiridos", 3, "Bienes y servicios adquiridos", "COP"),
    ("Residuos generados en la operación", 3, "Residuos", "kg"),
    ("Viajes de negocio y formación", 3, "Viajes de negocio", "km"),
    ("Desplazamiento de empleados", 3, "Desplazamiento de empleados", "pasajero-km"),
)


def _csv_bytes(source: str, period: str, value: float, unit: str, uncertainty: float) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["EVIDENCIA SINTETICA DE DEMOSTRACION - NO ES FACTURA NI REGISTRO REAL"])
    writer.writerow(["Fuente", source])
    writer.writerow(["Periodo", period])
    writer.writerow(["Dato ilustrativo", value, unit])
    writer.writerow(["Incertidumbre supuesta para la demo", f"±{uncertainty}%"])
    writer.writerow(["Uso", "Solo práctica local; no representa operación del cliente"])
    return output.getvalue().encode("utf-8")


def _ensure_demo_file(upload_root: Path, source: str, period: str, value: float, unit: str, uncertainty: float) -> tuple[str, str, int]:
    payload = _csv_bytes(source, period, value, unit, uncertainty)
    digest = hashlib.sha256(payload).hexdigest()
    relative = Path("seed-horizonte-claro") / f"{digest}.csv"
    target = upload_root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.read_bytes() != payload:
        raise RuntimeError(f"El archivo sintético existente no coincide: {relative}")
    if not target.exists():
        target.write_bytes(payload)
    return relative.as_posix(), digest, len(payload)


def seed_horizonte_claro(
    session: Session,
    upload_root: Path,
    passwords: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """Create an isolated, repeatable synthetic tenant; never merge into another tenant."""
    existing_org = session.scalar(select(Organization).where(Organization.name == ORG_NAME))
    if existing_org:
        organization_count = session.scalar(select(func.count()).select_from(Organization))
        if organization_count != 1:
            raise RuntimeError("La base no está aislada: la semilla exige que Horizonte Claro sea la única organización.")
        inventory = session.scalar(select(Inventory).where(Inventory.organization_id == existing_org.id))
        if inventory and SEED_ID in (inventory.notes or ""):
            return {"created": False, "organization": ORG_NAME, "inventory": inventory.name, "seed_id": SEED_ID}
        raise RuntimeError("Horizonte Claro ya existe, pero no tiene el marcador de esta semilla; no se modifica.")
    if session.scalar(select(Organization.id).limit(1)) is not None:
        raise RuntimeError("La base ya contiene otra organización; usa un INSTANCE_DIR nuevo y vacío.")
    if passwords is None or set(passwords) != set(ROLE_ACCOUNTS):
        raise ValueError("Se requieren claves locales para admin, cliente y revisor; no se guardan en archivos.")
    if any(len(passwords[key]) < 12 for key in ROLE_ACCOUNTS):
        raise ValueError("Cada clave de demo debe tener al menos 12 caracteres.")
    if len(set(passwords.values())) != len(ROLE_ACCOUNTS):
        raise ValueError("Usa una clave distinta para cada rol de demo.")

    org = Organization(
        name=ORG_NAME,
        trade_name="Horizonte Claro Demo",
        tax_id="DEMO-NIT-NO-VALIDO",
        sector="Salud y laboratorios",
        ciiu_code="DEMO",
        country="Colombia",
        department="Antioquia",
        city="Medellín",
        employees=126,
        annual_revenue=0,
        contact_name="Contacto ficticio de demostración",
        contact_email="contacto@horizonte-demo.local",
        status="Activa",
    )
    session.add(org)
    session.flush()

    users: dict[str, AppUser] = {}
    for key, (email, name, role) in ROLE_ACCOUNTS.items():
        user = AppUser(
            organization_id=org.id,
            email=email,
            name=name,
            role=role,
            password_hash=hash_password(passwords[key]),
            active=True,
        )
        session.add(user)
        session.flush()
        session.add(OrganizationMembership(user_id=user.id, organization_id=org.id, role=role, active=True))
        users[key] = user

    facilities = [
        Facility(organization_id=org.id, name="Sede Ambulatoria Demo", facility_type="Centro médico", city="Medellín", address="Dirección ficticia de demostración 001", employees=92),
        Facility(organization_id=org.id, name="Sede Diagnóstica Demo", facility_type="Laboratorio", city="Medellín", address="Dirección ficticia de demostración 002", employees=34),
    ]
    session.add_all(facilities)
    session.flush()

    inventory = Inventory(
        organization_id=org.id,
        name=INVENTORY_NAME,
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
        objective="Línea base y gestión interna · ejercicio sintético",
        base_year=2025,
        methodology="GHG Protocol",
        methodology_version="Corporate Standard 2004",
        gwp_version="IPCC AR6 · 100 años",
        consolidation_approach="Control operacional",
        materiality_threshold=10,
        status="En configuración",
        progress=0,
        current_stage="Recolección",
        notes=f"{SEED_ID}; todos los datos, sedes, personas, soportes y documentos son ficticios. No usar como reporte real.",
    )
    session.add(inventory)
    session.flush()
    session.add_all([
        InventoryFacility(inventory_id=inventory.id, facility_id=facility.id, included=True, inclusion_percentage=100)
        for facility in facilities
    ])

    source_rows = []
    for name, scope, category, unit in SOURCES:
        row = EmissionSource(
            inventory_id=inventory.id,
            name=name,
            scope=scope,
            category=category,
            responsible="Responsable de información demo",
            materiality="Alta" if scope == 1 else "Media",
            data_frequency="Mensual",
            preferred_unit=unit,
            included=True,
            status="Pendiente",
            progress=0,
        )
        session.add(row)
        source_rows.append(row)
    session.flush()
    by_name = {row.name: row for row in source_rows}

    record_specs = [
        ("Electricidad comprada en instalaciones", "2025-01", date(2025, 1, 1), date(2025, 1, 31), 12450, "kWh", 5, "En revisión", "Energía estimada sintética para dos sedes."),
        ("Electricidad comprada en instalaciones", "2025-12", date(2025, 12, 1), date(2025, 12, 31), 15000, "kWh", 10, "En revisión", "Estimación sintética 9.600 + 5.400 kWh."),
        ("Combustibles de plantas de emergencia", "2025-10", date(2025, 10, 1), date(2025, 10, 31), 35, "L", 15, "En revisión", "Consumo ilustrativo de práctica."),
        ("Combustibles de plantas de emergencia", "2025-11", date(2025, 11, 1), date(2025, 11, 30), 42, "L", 5, "En revisión", "Balance sintético de práctica."),
        ("Combustibles de plantas de emergencia", "2025-12", date(2025, 12, 1), date(2025, 12, 31), 180, "L", 10, "En revisión", "Proxy sintético de combustible consumido; no es una compra real."),
        ("Fugas de refrigerantes y gases de climatización", "2025-09", date(2025, 9, 1), date(2025, 9, 30), 2.4, "kg", 10, "Devuelto", "Reemplazo total ficticio por mantenimiento; no equivale a fuga."),
        ("Gases anestésicos o medicinales liberados", "2025-10", date(2025, 10, 1), date(2025, 10, 31), 8, "kg", 10, "Provisional", "N2O sintético; no tiene factor asignado en esta semilla."),
        ("Insumos y servicios de salud adquiridos", "2025-01", date(2025, 1, 1), date(2025, 1, 31), 18400000, "COP", 10, "En revisión", "Gasto sintético de práctica; sin factor asignado."),
        ("Residuos generados en la operación", "2025-01", date(2025, 1, 1), date(2025, 1, 31), 420, "kg", 10, "En revisión", "Corriente agregada sintética; un solo factor no validado."),
        ("Viajes de negocio y formación", "2025-01", date(2025, 1, 1), date(2025, 1, 31), 860, "km", 10, "En revisión", "Distancia sintética de práctica; sin factor asignado."),
        ("Desplazamiento de empleados", "2025-01", date(2025, 1, 1), date(2025, 1, 31), 18600, "pasajero-km", 10, "En revisión", "Movilidad sintética de práctica; sin factor asignado."),
    ]
    activities: dict[tuple[str, str], ActivityData] = {}
    for source_name, period, starts, ends, value, unit, uncertainty, status, note in record_specs:
        source = by_name[source_name]
        stored_name, digest, file_size = _ensure_demo_file(upload_root, source_name, period, value, unit, uncertainty)
        evidence = EvidenceDocument(
            inventory_id=inventory.id,
            source_id=source.id,
            name=f"Evidencia sintética · {source_name} · {period}",
            stored_name=stored_name,
            document_type="Registro operativo",
            source_name=source_name,
            period_label=period,
            status="Cargado",
            uploaded_by=users["cliente"].name,
            file_size=file_size,
            sha256=digest,
            notes="ARCHIVO SINTÉTICO DE DEMOSTRACIÓN; no es factura ni evidencia de operación real.",
        )
        session.add(evidence)
        session.flush()
        activity = ActivityData(
            source_id=source.id,
            evidence_id=evidence.id,
            period_start=starts,
            period_end=ends,
            value=value,
            unit=unit,
            data_origin="Estimación sintética",
            quality_level="C" if status == "Provisional" else "B",
            is_estimated=True,
            uncertainty_percentage=uncertainty,
            uncertainty_basis="Supuesto ilustrativo de la práctica; no es estadística de medición.",
            notes=f"{note} Solo escenario de demostración. No representa datos del cliente.",
            status=status,
            created_by=users["cliente"].email,
        )
        session.add(activity)
        activities[(source_name, period)] = activity

    session.flush()
    refrigerant = activities[("Fugas de refrigerantes y gases de climatización", "2025-09")]
    session.add(DataRequest(
        inventory_id=inventory.id,
        source_id=refrigerant.source_id,
        title="Aclarar el mantenimiento de refrigeración (demo)",
        source_name="Fugas de refrigerantes y gases de climatización",
        requested_to=users["cliente"].email,
        due_date=date(2025, 12, 31),
        status="Pendiente",
        instructions="Ejercicio sintético: distinguir carga, cantidad recuperada y cualquier liberación; no convertir automáticamente la carga reemplazada en fuga.",
    ))
    session.add(ReviewObservation(
        inventory_id=inventory.id,
        source_id=refrigerant.source_id,
        activity_data_id=refrigerant.id,
        entity_type="Dato de actividad",
        entity_label="Refrigerante · reemplazo total por mantenimiento · demo",
        title="Aclarar recuperación y destino del refrigerante (demo)",
        description="La cantidad reemplazada no demuestra por sí sola una fuga. Para este ejercicio, documentar recuperación y destino antes de tratarla como emisión.",
        severity="Media",
        status="Abierta",
        assigned_to=users["cliente"].email,
        due_date=date(2025, 12, 31),
        created_by=users["revisor"].email,
    ))
    add_audit(session, org.id, users["admin"].email, "seed_demo_created", "Inventario", INVENTORY_NAME,
              detail="Semilla reproducible, sintética y local; sin factores ni cálculos de emisiones.", reason=SEED_ID)
    session.flush()
    refresh_progress(session, inventory)
    session.commit()
    return {
        "created": True,
        "organization": ORG_NAME,
        "inventory": INVENTORY_NAME,
        "source_count": len(source_rows),
        "activity_count": len(record_specs),
        "synthetic_evidence_count": len(record_specs),
        "seed_id": SEED_ID,
    }


def _prompt_password(label: str) -> str:
    while True:
        password = getpass.getpass(f"Clave local para {label} (mínimo 12 caracteres): ")
        confirmation = getpass.getpass("Repite la clave: ")
        if password != confirmation:
            print("Las claves no coinciden; intenta de nuevo.", file=sys.stderr)
        elif len(password) < 12:
            print("Usa al menos 12 caracteres.", file=sys.stderr)
        else:
            return password


def main() -> int:
    parser = argparse.ArgumentParser(description="Crea un tenant Horizonte Claro con datos sintéticos en una instancia local aislada.")
    parser.add_argument("--check-only", action="store_true", help="Valida el entorno y no modifica la base.")
    args = parser.parse_args()

    instance_env = os.environ.get("INSTANCE_DIR", "").strip()
    if settings.environment != "local" or settings.seed_demo:
        parser.error("Usa APP_ENV=local y SEED_DEMO=false; la semilla general agrega otros tenants.")
    if settings.scheduler_enabled:
        parser.error("Desactiva SCHEDULER_ENABLED para la práctica aislada.")
    if len(settings.session_secret) < 32 or settings.session_secret == "local-demo-change-in-production-v030":
        parser.error("Define un SESSION_SECRET local aleatorio de al menos 32 caracteres.")
    if not instance_env or Path(instance_env).resolve().is_relative_to(_PROJECT_ROOT):
        parser.error("Define INSTANCE_DIR en una carpeta nueva fuera del checkout.")
    if not settings.database_url.startswith("sqlite:///"):
        parser.error("La semilla solo admite una base SQLite local aislada.")
    database_path = Path(settings.database_url.removeprefix("sqlite:///" )).resolve()
    if not database_path.is_relative_to(Path(instance_env).resolve()):
        parser.error("DATABASE_URL debe apuntar dentro de INSTANCE_DIR.")
    if args.check_only:
        print(json.dumps({"ok": True, "environment": settings.environment, "seed_demo": settings.seed_demo, "instance_dir": str(INSTANCE_DIR), "database": "SQLite bajo INSTANCE_DIR"}, ensure_ascii=False))
        return 0

    init_db()
    with SessionLocal() as session:
        organizations = session.scalars(select(Organization).order_by(Organization.id)).all()
        if organizations and (len(organizations) != 1 or organizations[0].name != ORG_NAME):
            parser.error("La base no está aislada: usa un INSTANCE_DIR nuevo y vacío.")
        if organizations:
            existing = organizations[0]
            inventories = session.scalars(select(Inventory).where(Inventory.organization_id == existing.id)).all()
            if len(inventories) != 1 or SEED_ID not in (inventories[0].notes or ""):
                parser.error("Horizonte Claro existe, pero la base no coincide con la semilla; no se modifica.")
            print(json.dumps({"created": False, "organization": ORG_NAME, "inventory": inventories[0].name, "seed_id": SEED_ID}, ensure_ascii=False, indent=2))
            return 0
        passwords = {key: _prompt_password(label) for key, (_, label, _) in ROLE_ACCOUNTS.items()}
        result = seed_horizonte_claro(session, INSTANCE_DIR / "uploads", passwords)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
