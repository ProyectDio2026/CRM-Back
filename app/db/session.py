import re
import time
from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy import exc as exc_mod
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


def use_schema(engine: Engine, schema: str) -> None:
    """Fija el search_path de cada conexión nueva al esquema del CRM."""
    if schema == "public":
        return
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", schema):
        raise ValueError(f"Nombre de esquema no válido: {schema!r}")

    @event.listens_for(engine, "connect")
    def _set_search_path(dbapi_connection, _record) -> None:
        autocommit = dbapi_connection.autocommit
        dbapi_connection.autocommit = True
        with dbapi_connection.cursor() as cursor:
            cursor.execute(f'SET search_path TO "{schema}"')
        dbapi_connection.autocommit = autocommit


def ping_if_idle(engine: Engine, idle_seconds: float = 60) -> None:
    """Comprueba la conexión solo si estuvo inactiva un rato.

    `pool_pre_ping` hace un SELECT 1 en cada petición, que contra una base remota
    cuesta una ida y vuelta completa. Aquí solo se paga cuando la conexión lleva
    más de `idle_seconds` sin usarse (cuando el pooler pudo haberla cerrado).
    """
    if engine.dialect.name != "postgresql":
        return

    @event.listens_for(engine, "checkin")
    def _on_checkin(_dbapi_connection, record) -> None:
        record.info["idle_since"] = time.monotonic()

    @event.listens_for(engine, "checkout")
    def _on_checkout(dbapi_connection, record, _proxy) -> None:
        idle_since = record.info.get("idle_since")
        if idle_since is None or time.monotonic() - idle_since < idle_seconds:
            return
        try:
            autocommit = dbapi_connection.autocommit
            dbapi_connection.autocommit = True  # sin BEGIN: una sola ida y vuelta
            with dbapi_connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            dbapi_connection.autocommit = autocommit
        except Exception as exc:  # conexión muerta: el pool abre otra
            raise exc_mod.DisconnectionError() from exc


engine = create_engine(settings.database_url, pool_size=10, max_overflow=10, pool_recycle=1800)
use_schema(engine, settings.postgres_schema)
ping_if_idle(engine)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
