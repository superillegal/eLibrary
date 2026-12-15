import asyncio
from datetime import datetime, tzinfo

import jwt
import pytest
from httpx import AsyncClient

from app.core import security


PROFILE = {"first_name": "Аня", "last_name": "Петрова", "username": "reader"}
PASSWORD = "  сильный пароль  "


async def test_account_lifecycle(client: AsyncClient) -> None:
    credentials = {"username": PROFILE["username"], "password": PASSWORD}
    created = await client.post("/api/auth/register", json={**PROFILE, **credentials})
    assert created.status_code == 201
    profile = created.json()
    assert profile == {"id": profile["id"], **PROFILE}
    duplicate = await client.post("/api/auth/register", json={**PROFILE, **credentials})
    assert duplicate.status_code == 409

    logged_in = await client.post("/api/auth/login", json=credentials)
    assert logged_in.status_code == 200
    pair = logged_in.json()
    assert set(pair) == {"token_type", "access_token", "refresh_token"}
    assert pair["token_type"] == "bearer"

    def bearer(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    headers = bearer(pair["access_token"])
    me = await client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json() == profile

    wrong_kind = await client.get("/api/auth/me", headers=bearer(pair["refresh_token"]))
    assert wrong_kind.status_code == 401
    wrong_refresh = await client.post(
        "/api/auth/refresh", json={"refresh_token": pair["access_token"]}
    )
    assert wrong_refresh.status_code == 401
    refreshed = await client.post(
        "/api/auth/refresh", json={"refresh_token": pair["refresh_token"]}
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"] != pair["access_token"]
    refreshed_headers = bearer(refreshed.json()["access_token"])
    refreshed_me = await client.get("/api/auth/me", headers=refreshed_headers)
    assert refreshed_me.status_code == 200

    new_password = "ещё один пароль"
    wrong_old = await client.patch(
        "/api/auth/password",
        headers=headers,
        json={"old_password": PASSWORD.strip(), "new_password": new_password},
    )
    assert wrong_old.status_code == 401
    assert wrong_old.headers["WWW-Authenticate"] == "Bearer"
    assert wrong_old.json()["detail"] == "Неверный текущий пароль."
    unchanged = await client.patch(
        "/api/auth/password",
        headers=headers,
        json={"old_password": PASSWORD, "new_password": PASSWORD},
    )
    assert unchanged.status_code == 422
    changed = await client.patch(
        "/api/auth/password",
        headers=headers,
        json={"old_password": PASSWORD, "new_password": new_password},
    )
    assert changed.status_code == 204
    assert changed.content == b""

    for token_pair in (pair, refreshed.json()):
        stale_access = await client.get(
            "/api/auth/me", headers=bearer(token_pair["access_token"])
        )
        stale_refresh = await client.post(
            "/api/auth/refresh", json={"refresh_token": token_pair["refresh_token"]}
        )
        assert stale_access.status_code == stale_refresh.status_code == 401

    assert (await client.post("/api/auth/login", json=credentials)).status_code == 401
    login_again = await client.post(
        "/api/auth/login", json={**credentials, "password": new_password}
    )
    assert login_again.status_code == 200
    result = await client.get(
        "/api/auth/me", headers=bearer(login_again.json()["access_token"])
    )
    assert result.json() == profile


async def test_authentication_errors(client: AsyncClient) -> None:
    login = await client.post(
        "/api/auth/login", json={"username": "missing", "password": PASSWORD}
    )
    assert login.status_code == 401
    unknown = await client.post("/api/auth/refresh", json={"refresh_token": "broken"})
    assert unknown.status_code == 401
    foreign = jwt.encode({"sub": "1"}, "another-secret-key-of-valid-length", "HS256")
    for value in (None, "Basic dGVzdA==", f"Bearer {foreign}"):
        headers = {} if value is None else {"Authorization": value}
        response = await client.get("/api/auth/me", headers=headers)
        assert response.status_code == 401
        expected = (
            'Bearer error="invalid_token"' if value == f"Bearer {foreign}" else "Bearer"
        )
        assert response.headers["WWW-Authenticate"] == expected


@pytest.mark.parametrize(
    "fields",
    [
        {"first_name": "   "},
        {"last_name": "я" * 101},
        {"username": "ab"},
        {"username": "a b"},
        {"password": "short"},
        {"password": "x" * 129},
        {"id": 13},
    ],
)
async def test_registration_validation(
    client: AsyncClient, fields: dict[str, object]
) -> None:
    payload = {**PROFILE, "password": PASSWORD, **fields}
    response = await client.post("/api/auth/register", json=payload)
    assert response.status_code == 422
    assert all("input" not in err for err in response.json()["detail"])


async def test_expired_tokens(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class PastDateTime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            return cls(2000, 1, 1, tzinfo=tz)

    credentials = {"username": PROFILE["username"], "password": PASSWORD}
    created = await client.post("/api/auth/register", json={**PROFILE, **credentials})
    assert created.status_code == 201
    monkeypatch.setattr(security, "datetime", PastDateTime)
    pair = (await client.post("/api/auth/login", json=credentials)).json()
    me = await client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {pair['access_token']}"}
    )
    refresh = await client.post(
        "/api/auth/refresh", json={"refresh_token": pair["refresh_token"]}
    )
    assert me.status_code == refresh.status_code == 401


def test_scrypt_uses_independent_salts() -> None:
    first = security.hash_password(PASSWORD)
    second = security.hash_password(PASSWORD)
    assert first != second
    assert PASSWORD not in first
    assert security.verify_password(PASSWORD, first)
    assert security.verify_password(PASSWORD, second)
    assert not security.verify_password(PASSWORD.strip(), first)


async def test_concurrent_password_changes(client: AsyncClient) -> None:
    credentials = {"username": PROFILE["username"], "password": PASSWORD}
    created = await client.post("/api/auth/register", json={**PROFILE, **credentials})
    assert created.status_code == 201
    pair = (await client.post("/api/auth/login", json=credentials)).json()
    headers = {"Authorization": f"Bearer {pair['access_token']}"}
    passwords = ["first new password", "second new password"]
    changes = await asyncio.gather(
        *(
            client.patch(
                "/api/auth/password",
                headers=headers,
                json={"old_password": PASSWORD, "new_password": password},
            )
            for password in passwords
        )
    )
    outcomes = [response.status_code for response in changes]
    assert sorted(outcomes) == [204, 401]
    result = await client.post(
        "/api/auth/login",
        json={**credentials, "password": passwords[outcomes.index(204)]},
    )
    assert result.status_code == 200
