from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import get_session
from app.models import User
from app.schemas.common import InputModel
from app.services.auth import resolve_token, unauthorized


SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_settings(request: Request) -> Settings:
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_settings)]
Bearer = Annotated[
    HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
]


async def get_current_user(
    session: SessionDep, settings: SettingsDep, credentials: Bearer
) -> User:
    if credentials is None:
        raise unauthorized()
    return await resolve_token(session, credentials.credentials, "access", settings)


CurrentUser = Annotated[User, Depends(get_current_user)]


def delete_snapshot[T: InputModel](expected: T | None, if_unchanged: bool) -> T | None:
    if if_unchanged and expected is None:
        raise HTTPException(422, "Для проверки передайте исходные значения записи.")
    return expected
