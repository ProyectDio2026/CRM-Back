import os

# Claves solo para las pruebas (la app no trae claves por defecto).
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret")
os.environ.setdefault("SSO_SECRET", "test-sso-secret")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.db.models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.main import app as fastapi_app


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def client(session):
    def override_db():
        yield session

    fastapi_app.dependency_overrides[get_db] = override_db
    with TestClient(fastapi_app) as test_client:
        yield test_client
    fastapi_app.dependency_overrides.clear()


def portal_token(audience: str, email: str, **claims) -> str:
    """Token firmado como lo firma el portal Login (SSO o creación de empresa)."""
    from datetime import datetime, timedelta, timezone

    import jwt

    from app.core.config import settings

    payload = {
        "iss": "dio-login",
        "aud": audience,
        "email": email,
        "exp": datetime.now(timezone.utc) + timedelta(seconds=60),
        **claims,
    }
    return jwt.encode(payload, settings.sso_secret, algorithm="HS256")


def provision(client: TestClient, company: str, email: str, name: str = "Ana Ruiz"):
    """El portal crea la empresa y su propietario."""
    token = portal_token("crm-provision", email, name=name, company_name=company)
    return client.post("/api/v1/portal/company", json={"token": token})


def sso_header(client: TestClient, email: str) -> dict[str, str]:
    """Entra al CRM como lo hace el portal: canjea un token de SSO por una sesión."""
    response = client.post("/api/v1/auth/sso", json={"token": portal_token("crm", email)})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def auth_header(client: TestClient, company: str, email: str) -> dict[str, str]:
    """Empresa nueva con su propietario, y la sesión de ese propietario."""
    assert provision(client, company, email).status_code == 200
    return sso_header(client, email)
