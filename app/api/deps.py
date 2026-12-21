from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import UnauthorizedError
from app.core.security import decode_access_token
from app.db.models import TenantModel, UserModel
from app.db.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_db),
) -> UserModel:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No autorizado")
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload.get("sub", "0"))
        tenant_id = int(payload.get("tenant_id", "0"))
    except (UnauthorizedError, TypeError, ValueError) as exc:
        message = getattr(exc, "message", "Token inválido")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=message) from exc

    # Usuario y empresa en una sola consulta (cada ida a la base remota cuesta).
    row = session.execute(
        select(UserModel, TenantModel)
        .join(TenantModel, TenantModel.id == UserModel.tenant_id)
        .where(UserModel.id == user_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario no autorizado")
    user, tenant = row
    if not user.is_active or user.tenant_id != tenant_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario no autorizado")
    if not tenant.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Empresa inactiva")
    return user
