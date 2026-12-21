from fastapi.testclient import TestClient

from tests.conftest import auth_header, portal_token, provision, sso_header


def test_portal_crea_empresa_y_pipeline(client: TestClient) -> None:
    response = provision(client, "Norte Software", "ana@example.com")
    assert response.status_code == 200
    body = response.json()
    assert body["created"] is True
    assert body["user"]["role"] == "owner"
    assert body["tenant"]["name"] == "Norte Software"

    headers = sso_header(client, "ana@example.com")
    pipelines = client.get("/api/v1/pipelines", headers=headers)
    assert pipelines.status_code == 200
    stages = pipelines.json()[0]["stages"]
    assert [stage["name"] for stage in stages] == [
        "Nuevo",
        "Calificación",
        "Propuesta",
        "Negociación",
        "Ganada",
        "Perdida",
    ]


def test_sin_token_responde_401(client: TestClient) -> None:
    response = client.get("/api/v1/accounts")
    assert response.status_code == 401


def test_aislamiento_entre_empresas(client: TestClient) -> None:
    owner = auth_header(client, "Norte", "ana@example.com")
    other = auth_header(client, "Sur", "luis@example.com")

    created = client.post("/api/v1/accounts", headers=owner, json={"name": "Cliente Norte"})
    assert created.status_code == 201
    account_id = created.json()["id"]

    hidden = client.get(f"/api/v1/accounts/{account_id}", headers=other)
    assert hidden.status_code == 404
    listed = client.get("/api/v1/accounts", headers=other)
    assert listed.json() == []


def test_visor_no_puede_escribir(client: TestClient) -> None:
    owner = auth_header(client, "Norte", "ana@example.com")
    created = client.post(
        "/api/v1/users",
        headers=owner,
        json={"name": "Vera", "email": "vera@example.com", "password": "secreto123", "role": "viewer"},
    )
    assert created.status_code == 201
    viewer = sso_header(client, "vera@example.com")

    denied = client.post("/api/v1/accounts", headers=viewer, json={"name": "No permitido"})
    assert denied.status_code == 403
    readable = client.get("/api/v1/accounts", headers=viewer)
    assert readable.status_code == 200


def test_cotizacion_calcula_totales_en_el_servidor(client: TestClient) -> None:
    headers = auth_header(client, "Norte", "ana@example.com")
    account = client.post("/api/v1/accounts", headers=headers, json={"name": "Acme"})
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"name": "Implementación", "code": "IMP", "unit_price": "100.00", "currency": "USD", "is_service": True},
    )
    quote = client.post(
        "/api/v1/quotes",
        headers=headers,
        json={
            "account_id": account.json()["id"],
            "currency": "USD",
            "items": [
                {
                    "product_id": product.json()["id"],
                    "quantity": "2",
                    "unit_price": "1.00",
                    "discount": "10.00",
                }
            ],
        },
    )
    assert quote.status_code == 201
    body = quote.json()
    assert body["items"][0]["unit_price"] == "100.00"
    assert body["subtotal"] == "200.00"
    assert body["total"] == "190.00"


def test_etapa_de_otro_pipeline_se_rechaza(client: TestClient) -> None:
    headers = auth_header(client, "Norte", "ana@example.com")
    pipelines = client.get("/api/v1/pipelines", headers=headers).json()
    default_id = pipelines[0]["id"]
    other = client.post("/api/v1/pipelines", headers=headers, json={"name": "Alianzas"})
    stage = client.post(
        f"/api/v1/pipelines/{other.json()['id']}/stages",
        headers=headers,
        json={"name": "Contacto", "probability": 20, "outcome": "open"},
    )
    opportunity = client.post(
        "/api/v1/opportunities",
        headers=headers,
        json={"title": "Licencia anual", "amount": "5000", "pipeline_id": default_id},
    )
    moved = client.post(
        f"/api/v1/opportunities/{opportunity.json()['id']}/stage",
        headers=headers,
        json={"stage_id": stage.json()["id"]},
    )
    assert moved.status_code == 409


def test_clave_de_campo_personalizado_es_unica_por_empresa(client: TestClient) -> None:
    first = auth_header(client, "Norte", "ana@example.com")
    second = auth_header(client, "Sur", "luis@example.com")
    payload = {
        "entity_type": "account",
        "label": "Sector",
        "key": "sector",
        "field_type": "text",
    }
    assert client.post("/api/v1/custom-fields", headers=first, json=payload).status_code == 201
    assert client.post("/api/v1/custom-fields", headers=first, json=payload).status_code == 409
    assert client.post("/api/v1/custom-fields", headers=second, json=payload).status_code == 201


def test_convertir_prospecto_abre_oportunidad(client: TestClient) -> None:
    headers = auth_header(client, "Norte", "ana@example.com")
    lead = client.post("/api/v1/leads", headers=headers, json={"title": "Proyecto portal", "status": "qualified"})
    converted = client.post(f"/api/v1/leads/{lead.json()['id']}/convert", headers=headers)
    assert converted.status_code == 201
    assert converted.json()["status"] == "open"
    assert converted.json()["lead_id"] == lead.json()["id"]

    panel = client.get("/api/v1/dashboard", headers=headers)
    assert panel.status_code == 200
    assert panel.json()["open_opportunities"] == 1
    assert panel.json()["open_leads"] == 0


def _sso_token(email: str, **overrides) -> str:
    return portal_token(overrides.pop("aud", "crm"), email, **overrides)


def test_sso_canjea_token_de_login_por_sesion(client: TestClient) -> None:
    auth_header(client, "Norte Software", "ana@example.com")
    response = client.post("/api/v1/auth/sso", json={"token": _sso_token("ANA@example.com")})
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == "ana@example.com"
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200


def test_sso_rechaza_token_invalido_o_usuario_inexistente(client: TestClient) -> None:
    auth_header(client, "Norte Software", "ana@example.com")
    expirado = _sso_token("ana@example.com", exp=0)
    otra_audiencia = _sso_token("ana@example.com", aud="hcm")
    for token in (expirado, otra_audiencia, "basura", _sso_token("nadie@example.com")):
        response = client.post("/api/v1/auth/sso", json={"token": token})
        assert response.status_code == 401, token


def test_admin_cambia_rol_y_desactiva_usuario(client: TestClient) -> None:
    owner = auth_header(client, "Norte Software", "ana@example.com")
    created = client.post(
        "/api/v1/users",
        headers=owner,
        json={"name": "Luis", "email": "luis@example.com", "password": "secreto123", "role": "sales"},
    ).json()

    response = client.patch(f"/api/v1/users/{created['id']}", headers=owner, json={"role": "viewer"})
    assert response.status_code == 200
    assert response.json()["role"] == "viewer"

    luis = sso_header(client, "luis@example.com")
    assert client.patch(f"/api/v1/users/{created['id']}", headers=owner, json={"is_active": False}).status_code == 200
    assert client.get("/api/v1/auth/me", headers=luis).status_code == 401

    me = client.get("/api/v1/auth/me", headers=owner).json()["user"]
    assert client.patch(f"/api/v1/users/{me['id']}", headers=owner, json={"role": "viewer"}).status_code == 403


def test_usuario_de_otra_empresa_no_se_puede_modificar(client: TestClient) -> None:
    owner_a = auth_header(client, "Norte Software", "ana@example.com")
    owner_b = auth_header(client, "Sur Datos", "beto@example.com")
    created = client.post(
        "/api/v1/users",
        headers=owner_a,
        json={"name": "Luis", "email": "luis@example.com", "password": "secreto123", "role": "sales"},
    ).json()
    assert client.patch(f"/api/v1/users/{created['id']}", headers=owner_b, json={"is_active": False}).status_code == 404


def test_sin_login_ni_registro_propios(client: TestClient) -> None:
    """El CRM no tiene login propio: no existen /auth/login ni /auth/register."""
    login = client.post("/api/v1/auth/login", json={"email": "x@example.com", "password": "secreto123"})
    register = client.post(
        "/api/v1/auth/register",
        json={"company_name": "X", "name": "X", "email": "x@example.com", "password": "secreto123"},
    )
    assert login.status_code == 404
    assert register.status_code == 404


def test_crear_empresa_solo_con_orden_del_portal(client: TestClient) -> None:
    # Un token de ingreso (aud=crm) no sirve para crear empresas, ni uno vencido o inventado.
    ingreso = portal_token("crm", "ana@example.com", name="Ana", company_name="Norte")
    vencido = portal_token("crm-provision", "ana@example.com", name="Ana", company_name="Norte", exp=0)
    for token in (ingreso, vencido, "basura"):
        assert client.post("/api/v1/portal/company", json={"token": token}).status_code == 401

    # Idempotente: repetir la orden no crea otra empresa.
    assert provision(client, "Norte", "ana@example.com").json()["created"] is True
    again = provision(client, "Norte", "ana@example.com").json()
    assert again["created"] is False

    # Un usuario que no es propietario no puede quedar como dueño de una empresa nueva.
    owner = sso_header(client, "ana@example.com")
    client.post(
        "/api/v1/users",
        headers=owner,
        json={"name": "Luis", "email": "luis@example.com", "password": "secreto123", "role": "sales"},
    )
    assert provision(client, "Otra", "luis@example.com").status_code == 409
