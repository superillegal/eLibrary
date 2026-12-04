from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, SessionDep, SettingsDep
from app.core.security import make_token_pair
from app.models import User
from app.schemas.auth import (
    Login,
    PasswordChange,
    Refresh,
    Register,
    TokenPair,
    UserOut,
)
from app.services import auth


router = APIRouter(prefix="/auth", tags=["Аутентификация"])


@router.post("/register", response_model=UserOut, status_code=201)
async def register_user(data: Register, session: SessionDep) -> User:
    return await auth.register(session, data)


@router.post("/login", response_model=TokenPair)
async def login(data: Login, session: SessionDep, settings: SettingsDep) -> TokenPair:
    user = await auth.authenticate(session, data)
    return make_token_pair(user, settings)


@router.post("/refresh", response_model=TokenPair)
async def refresh(
    data: Refresh, session: SessionDep, settings: SettingsDep
) -> TokenPair:
    user = await auth.resolve_token(session, data.refresh_token, "refresh", settings)
    return make_token_pair(user, settings)


@router.get("/me", response_model=UserOut)
async def current_profile(user: CurrentUser) -> User:
    return user


@router.patch("/password", status_code=204)
async def set_password(
    data: PasswordChange, user: CurrentUser, session: SessionDep
) -> Response:
    await auth.change_password(session, user, data)
    return Response(status_code=204)
