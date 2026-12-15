import asyncio
import hmac

from fastapi import HTTPException
from jwt import InvalidTokenError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import (
    TokenKind,
    hash_password,
    password_version,
    token_identity,
    verify_password,
)
from app.models import User
from app.schemas.auth import Login, PasswordChange, Register


def unauthorized(
    detail: str = "Неверные учётные данные или токен", *, invalid_token: bool = False
) -> HTTPException:
    return HTTPException(
        status_code=401,
        detail=detail,
        headers={
            "WWW-Authenticate": 'Bearer error="invalid_token"'
            if invalid_token
            else "Bearer"
        },
    )


async def register(session: AsyncSession, data: Register) -> User:
    user = User(
        username=data.username,
        first_name=data.first_name,
        last_name=data.last_name,
        password_hash=await asyncio.to_thread(hash_password, data.password),
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "Имя пользователя уже занято") from exc
    return user


async def authenticate(session: AsyncSession, data: Login) -> User:
    user = await session.scalar(select(User).where(User.username == data.username))
    # Perform the same scrypt work even when the username does not exist.
    encoded = user.password_hash if user else f"scrypt-v1${'00' * 16}${'00' * 32}"
    matches = await asyncio.to_thread(verify_password, data.password, encoded)
    if user is None or not matches:
        raise unauthorized()
    return user


async def resolve_token(
    session: AsyncSession, token: str, kind: TokenKind, settings: Settings
) -> User:
    try:
        user_id, version = token_identity(token, kind, settings)
    except (InvalidTokenError, ValueError, TypeError) as exc:
        raise unauthorized(invalid_token=True) from exc
    user = await session.get(User, user_id)
    if user is None or not hmac.compare_digest(
        version, password_version(user, settings)
    ):
        raise unauthorized(invalid_token=True)
    return user


async def change_password(
    session: AsyncSession, user: User, data: PasswordChange
) -> None:
    old_hash = user.password_hash
    if not await asyncio.to_thread(verify_password, data.old_password, old_hash):
        raise unauthorized("Неверный текущий пароль.")
    if data.old_password == data.new_password:
        raise HTTPException(422, "Новый пароль совпадает с текущим")
    new_hash = await asyncio.to_thread(hash_password, data.new_password)
    # A concurrent password change must not be overwritten using the old hash.
    changed_id = await session.scalar(
        update(User)
        .where(User.id == user.id, User.password_hash == old_hash)
        .values(password_hash=new_hash)
        .returning(User.id)
    )
    if changed_id is None:
        await session.rollback()
        raise unauthorized()
    await session.commit()
