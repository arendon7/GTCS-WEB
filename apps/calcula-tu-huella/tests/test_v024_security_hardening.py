import asyncio
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import zipfile

import httpx2
import pytest
from fastapi import FastAPI, File, UploadFile
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import AuditEvent, Base, ENGINE, EvidenceDocument, SessionLocal, add_audit, init_db
from app.main import app
from app.operations import create_backup, verify_audit_integrity, verify_backup_archive
from app.security import login_throttle, validate_upload_bytes
import app.security as app_security


@pytest.fixture(autouse=True)
def fresh_database_v024():
    Base.metadata.drop_all(ENGINE)
    init_db()
    yield


def test_v024_health_and_request_id():
    with TestClient(app) as client:
        response = client.get("/api/health", headers={"X-Request-ID": "test-request-024"})
        assert response.status_code == 200
        assert response.json()["version"] == "0.45.5"
        assert response.headers["x-request-id"] == "test-request-024"


def test_v024_csrf_cookie_is_issued(monkeypatch):
    # CI disables CSRF for most legacy integration tests; enable it explicitly here.
    monkeypatch.setattr(
        app_security,
        "settings",
        replace(app_security.settings, csrf_enabled=True),
    )
    with TestClient(app) as client:
        response = client.get("/login")
        assert response.status_code == 200
        assert client.cookies.get("cth_csrf")
        assert "_csrf_token" in response.text or "app.js" in response.text


def test_v024_csrf_rejects_declared_oversized_form_before_reading_body(monkeypatch):
    monkeypatch.setattr(
        app_security,
        "settings",
        replace(app_security.settings, csrf_enabled=True, max_upload_mb=0),
    )
    token = "c" * 32
    downstream_called = False
    receive_called = False
    statuses = []

    async def downstream(scope, receive, send):
        nonlocal downstream_called
        downstream_called = True

    async def receive():
        nonlocal receive_called
        receive_called = True
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        if message.get("type") == "http.response.start":
            statuses.append(message["status"])

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/informacion",
        "headers": [
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"cookie", f"cth_csrf={token}".encode()),
            (b"x-csrf-token", token.encode()),
            (b"content-length", b"131073"),
        ],
        "client": ("198.51.100.10", 443),
    }

    asyncio.run(app_security.CSRFMiddleware(downstream)(scope, receive, send))

    assert statuses == [413]
    assert receive_called is False
    assert downstream_called is False


def test_v024_csrf_rejects_chunked_oversized_form_and_replays_allowed_body(monkeypatch):
    monkeypatch.setattr(
        app_security,
        "settings",
        replace(app_security.settings, csrf_enabled=True, max_upload_mb=0),
    )
    token = "c" * 32

    async def run_request(chunks):
        downstream_bodies = []
        statuses = []
        iterator = iter(chunks)

        async def downstream(scope, receive, send):
            message = await receive()
            downstream_bodies.append(message["body"])
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        async def receive():
            return next(iterator)

        async def send(message):
            if message.get("type") == "http.response.start":
                statuses.append(message["status"])

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/informacion",
            "headers": [
                (b"content-type", b"application/x-www-form-urlencoded"),
                (b"cookie", f"cth_csrf={token}".encode()),
                (b"x-csrf-token", token.encode()),
            ],
            "client": ("198.51.100.10", 443),
        }
        await app_security.CSRFMiddleware(downstream)(scope, receive, send)
        return statuses, downstream_bodies

    limit = app_security.CSRF_FORM_OVERHEAD_BYTES
    too_large = asyncio.run(run_request([
        {"type": "http.request", "body": b"x" * limit, "more_body": True},
        {"type": "http.request", "body": b"x", "more_body": False},
    ]))
    assert too_large == ([413], [])

    valid = asyncio.run(run_request([
        {"type": "http.request", "body": b"x" * limit, "more_body": False},
    ]))
    assert valid == ([204], [b"x" * limit])


def test_v024_csrf_enforces_limit_on_real_multipart_upload_route(monkeypatch):
    monkeypatch.setattr(
        app_security,
        "settings",
        replace(app_security.settings, csrf_enabled=True, max_upload_mb=0),
    )
    token = "m" * 32
    upload_app = FastAPI()
    upload_app.add_middleware(app_security.CSRFMiddleware)

    @upload_app.post("/upload")
    async def receive_upload(file: UploadFile = File(...)):
        payload = await file.read()
        return {"size": len(payload)}

    async def submit(payload: bytes):
        async with httpx2.AsyncClient(
            base_url="http://upload.test",
            transport=httpx2.ASGITransport(app=upload_app, client=("198.51.100.12", 443)),
            headers={"cookie": f"cth_csrf={token}", "x-csrf-token": token},
        ) as client:
            return await client.post(
                "/upload",
                files={"file": ("evidence.csv", payload, "text/csv")},
            )

    accepted = asyncio.run(submit(b"a" * 100_000))
    assert accepted.status_code == 200
    assert accepted.json() == {"size": 100_000}

    rejected = asyncio.run(submit(b"a" * (app_security.CSRF_FORM_OVERHEAD_BYTES + 1)))
    assert rejected.status_code == 413
    assert "tamaño máximo" in rejected.text


def test_v024_real_evidence_upload_route_rejects_file_over_application_limit():
    payload = b"x" * (app_security.settings.max_upload_mb * 1024 * 1024 + 1)
    with TestClient(app) as client:
        login = client.post(
            "/login",
            data={"email": "cliente@calculatuhuella.local", "password": "Demo2026!"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        response = client.post(
            "/informacion/evidencias/nueva",
            data={"document_type": "Registro operativo", "period_label": "2025-01"},
            files={"file": ("evidencia.csv", payload, "text/csv")},
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert response.headers["location"] == "/informacion"
    with SessionLocal() as session:
        assert session.scalar(
            select(EvidenceDocument).where(EvidenceDocument.name == "evidencia.csv")
        ) is None


def test_v024_real_activity_import_route_rejects_file_over_application_limit():
    payload = b"x" * (app_security.settings.max_upload_mb * 1024 * 1024 + 1)
    with TestClient(app) as client:
        login = client.post(
            "/login",
            data={"email": "cliente@calculatuhuella.local", "password": "Demo2026!"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        response = client.post(
            "/informacion/importar",
            files={"file": ("datos.xlsx", payload, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            follow_redirects=False,
        )

    assert response.status_code == 400
    assert "El archivo supera 10 MB" in response.text


def test_v024_app_csrf_middleware_bounds_real_evidence_upload_for_non_test_client(monkeypatch):
    monkeypatch.setattr(
        app_security,
        "settings",
        replace(app_security.settings, csrf_enabled=True, max_upload_mb=10),
    )
    with TestClient(app) as browser:
        browser.get("/login")
        login = browser.post(
            "/login",
            data={"email": "cliente@calculatuhuella.local", "password": "Demo2026!"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        csrf_token = browser.cookies.get("cth_csrf")
        session_cookie = browser.cookies.get("session")
        assert csrf_token and session_cookie

    async def submit(payload: bytes):
        async with httpx2.AsyncClient(
            base_url="http://testserver",
            transport=httpx2.ASGITransport(app=app, client=("198.51.100.20", 443)),
            cookies={"cth_csrf": csrf_token, "session": session_cookie},
            headers={"x-csrf-token": csrf_token},
        ) as client:
            return await client.post(
                "/informacion/evidencias/nueva",
                data={"document_type": "Registro operativo", "period_label": "2025-01"},
                files={"file": ("evidencia_csrf.csv", payload, "text/csv")},
                follow_redirects=False,
            )

    application_oversized = asyncio.run(
        submit(b"x" * (10 * 1024 * 1024 + 1))
    )
    assert application_oversized.status_code == 303
    middleware_oversized = asyncio.run(
        submit(b"x" * (10 * 1024 * 1024 + app_security.CSRF_FORM_OVERHEAD_BYTES + 1))
    )
    assert middleware_oversized.status_code == 413
    assert "formulario supera el tamaño máximo" in middleware_oversized.text


def test_v024_persistent_login_throttle_survives_instances():
    email = "seguridad@example.test"
    ip = "198.51.100.9"
    login_throttle.success(email, ip)
    for _ in range(4):
        assert login_throttle.failure(email, ip).blocked is False
    blocked = login_throttle.failure(email, ip)
    assert blocked.blocked is True
    assert login_throttle.status(email, ip).blocked is True
    login_throttle.success(email, ip)
    assert login_throttle.status(email, ip).blocked is False


def test_v024_audit_chain_detects_tampering():
    with SessionLocal() as session:
        add_audit(session, 1, "admin@test", "CREAR", "Prueba", "Uno", detail="Primero")
        add_audit(session, 1, "admin@test", "EDITAR", "Prueba", "Dos", detail="Segundo")
        session.commit()
    result = verify_audit_integrity()
    assert result["ok"] is True
    assert result["checked"] >= 2

    with SessionLocal() as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.action == "EDITAR"))
        event.detail = "Manipulado"
        session.commit()
    result = verify_audit_integrity()
    assert result["ok"] is False
    assert result["failure_count"] >= 1
    init_db()  # Reiniciar no debe "reparar" una manipulación.
    assert verify_audit_integrity()["ok"] is False


def test_v024_upload_signature_validation():
    ok, _, mime = validate_upload_bytes("evidencia.pdf", b"%PDF-1.7\ncontenido", "application/pdf", {".pdf"})
    assert ok is True and mime == "application/pdf"
    ok, message, _ = validate_upload_bytes("evidencia.pdf", b"MZnot-a-pdf", "application/pdf", {".pdf"})
    assert ok is False and "ejecutable" in message

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types />")
        archive.writestr("xl/workbook.xml", "<workbook />")
    ok, _, mime = validate_upload_bytes(
        "datos.xlsx",
        buffer.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        {".xlsx"},
    )
    assert ok is True and "spreadsheet" in mime


def test_v024_backup_integrity_verification():
    result = create_backup(created_by="prueba", label="seguridad")
    verified = verify_backup_archive(Path(result["path"]))
    assert verified["ok"] is True
    assert verified["sha256"] == result["sha256"]
    assert verified["members"] >= 2


def test_v024_operations_dashboard_shows_security_controls():
    with TestClient(app) as client:
        login = client.post(
            "/login",
            data={"email": "admin@calculatuhuella.local", "password": "Demo2026!"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        response = client.get("/operacion")
        assert response.status_code == 200
        assert "Protección CSRF" in response.text
        assert "Cadena de auditoría" in response.text
        assert "Registro estructurado" in response.text
