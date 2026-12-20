from __future__ import annotations

import hashlib

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database import (
    ActivityData,
    Base,
    DataRequest,
    EmissionCalculation,
    EmissionSource,
    EvidenceDocument,
    Inventory,
    Organization,
    ReviewObservation,
    SourceFactorAssignment,
)
from scripts.seed_horizonte_claro_demo import (
    INVENTORY_NAME,
    ORG_NAME,
    ROLE_ACCOUNTS,
    SEED_ID,
    seed_horizonte_claro,
)


def test_horizonte_seed_is_synthetic_isolated_and_idempotent(tmp_path):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    passwords = {role: f"Synthetic-Only-{role}-2026!" for role in ROLE_ACCOUNTS}

    with Session(engine) as session:
        result = seed_horizonte_claro(session, tmp_path / "uploads", passwords)
        assert result["created"] is True
        assert result["seed_id"] == SEED_ID
        assert session.scalar(select(func.count()).select_from(Organization)) == 1
        organization = session.scalar(select(Organization).where(Organization.name == ORG_NAME))
        inventory = session.scalar(select(Inventory).where(Inventory.organization_id == organization.id))
        assert inventory.name == INVENTORY_NAME
        assert SEED_ID in inventory.notes
        assert inventory.materiality_threshold == 10
        assert session.scalar(select(func.count()).select_from(EmissionSource)) == 8
        assert session.scalar(select(func.count()).select_from(ActivityData)) == 11
        assert session.scalar(select(func.count()).select_from(EvidenceDocument)) == 11
        assert session.scalar(select(func.count()).select_from(DataRequest)) == 1
        assert session.scalar(select(func.count()).select_from(ReviewObservation)) == 1
        assert session.scalar(select(func.count()).select_from(SourceFactorAssignment)) == 0
        assert session.scalar(select(func.count()).select_from(EmissionCalculation)) == 0

        documents = list(session.scalars(select(EvidenceDocument)))
        for document in documents:
            payload = (tmp_path / "uploads" / document.stored_name).read_bytes()
            assert hashlib.sha256(payload).hexdigest() == document.sha256
            assert b"SINTETICA DE DEMOSTRACION" in payload
            assert b"NO ES FACTURA NI REGISTRO REAL" in payload

        again = seed_horizonte_claro(session, tmp_path / "uploads", passwords)
        assert again["created"] is False
        assert session.scalar(select(func.count()).select_from(Organization)) == 1
        assert session.scalar(select(func.count()).select_from(ActivityData)) == 11

    engine.dispose()


def test_horizonte_seed_refuses_a_database_with_another_organization(tmp_path):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Organization(
            name="Otra organización demo",
            trade_name="Otra demo",
            tax_id="DEMO-OTHER",
            sector="Demo",
            ciiu_code="DEMO",
            country="Colombia",
            department="Antioquia",
            city="Medellín",
            employees=0,
            annual_revenue=0,
            contact_name="Contacto sintético",
            contact_email="contacto@demo.local",
            status="Activa",
        ))
        session.commit()
        try:
            seed_horizonte_claro(
                session,
                tmp_path / "uploads",
                {role: f"Synthetic-Only-{role}-2026!" for role in ROLE_ACCOUNTS},
            )
        except RuntimeError as exc:
            assert "otra organización" in str(exc)
        else:
            raise AssertionError("La semilla debe rechazar bases compartidas.")

    engine.dispose()


def test_horizonte_seed_refuses_idempotent_run_after_database_is_mixed(tmp_path):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    passwords = {role: f"Synthetic-Only-{role}-2026!" for role in ROLE_ACCOUNTS}
    with Session(engine) as session:
        seed_horizonte_claro(session, tmp_path / "uploads", passwords)
        session.add(Organization(
            name="Organización añadida después",
            trade_name="Otra demo",
            tax_id="DEMO-LATE",
            sector="Demo",
            ciiu_code="DEMO",
            country="Colombia",
            department="Antioquia",
            city="Medellín",
            employees=0,
            annual_revenue=0,
            contact_name="Contacto sintético",
            contact_email="contacto-late@demo.local",
            status="Activa",
        ))
        session.commit()

        try:
            seed_horizonte_claro(session, tmp_path / "uploads")
        except RuntimeError as exc:
            assert "no está aislada" in str(exc)
        else:
            raise AssertionError("La semilla debe rechazar una base que ahora contiene otro tenant.")

        assert session.scalar(select(func.count()).select_from(Organization)) == 2
        assert session.scalar(select(func.count()).select_from(ActivityData)) == 11

    engine.dispose()


def test_horizonte_seed_requires_distinct_local_role_passwords(tmp_path):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        try:
            seed_horizonte_claro(
                session,
                tmp_path / "uploads",
                {role: "Same-Synthetic-Password-2026!" for role in ROLE_ACCOUNTS},
            )
        except ValueError as exc:
            assert "distinta para cada rol" in str(exc)
        else:
            raise AssertionError("Los roles no deben compartir una clave local.")
        assert session.scalar(select(func.count()).select_from(Organization)) == 0

    engine.dispose()
