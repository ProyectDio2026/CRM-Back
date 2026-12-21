# DIO CRM — backend

API de un CRM empresarial multiempresa. Cada operación autenticada queda limitada a la empresa del token. PostgreSQL guarda los datos. FastAPI publica la API REST y su contrato OpenAPI.

La organización por capas —configuración, sesión de base de datos, modelos, servicios y rutas— toma como referencia la estructura técnica de `table_assistant`. El dominio comercial se diseñó para DIO CRM.

## Arranque local

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
docker compose up -d db
alembic upgrade head
uvicorn app.main:app --reload
```

- API: http://localhost:8000/api/v1
- Salud: http://localhost:8000/health
- Postgres del contenedor: `localhost:5433`
- Swagger: http://localhost:8000/docs

## Arranque con Docker

Desde la carpeta que contiene `CRM-Back` y `CRM-Front`:

```bash
docker compose up --build
```

Ese `compose.yaml` levanta PostgreSQL, la API y nginx. Nginx publica la interfaz y reenvía `/api`, `/health` y `/docs` a la API.

- Aplicación: http://localhost y http://localhost:4200
- API directa: http://localhost:8000
- Postgres publicado en el host: `localhost:5433`

## Pruebas

```bash
pytest
```

Las pruebas usan SQLite en memoria. Cubren el alta de empresa, el aislamiento entre empresas, el rol de consulta, el total de cotización calculado en el servidor, el rechazo de una etapa de otro pipeline y la unicidad de campos personalizados.

## Ramas

El trabajo nuevo va en `feature/<modulo>`, `fix/<tema>` o `docs/<tema>`. Los commits los hace quien mantiene el repositorio.

## Ingreso

El CRM no tiene login ni registro propios: todo pasa por el portal DIO (proyecto Login), que firma sus órdenes con `SSO_SECRET`.

- **Entrar:** el portal envía un token de un solo uso y la API lo canjea en `POST /api/v1/auth/sso` (audiencia `crm`).
- **Crear la empresa y su propietario:** `POST /api/v1/portal/company` con una orden firmada por el portal (audiencia `crm-provision`). Lo hace `npm run crear-admin` en el proyecto Login. Es idempotente y la contraseña del propietario es aleatoria: nadie la conoce.
- **Usuarios:** el módulo Permisos del portal los crea, les cambia el rol o los desactiva con la API `/api/v1/users`, actuando como el propietario.
