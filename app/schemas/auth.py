from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.schemas.common import InputModel, OutputModel


Name = Annotated[str, Field(min_length=1, max_length=100)]
Username = Annotated[str, Field(min_length=3, max_length=64, pattern=r"^[\w.-]+$")]
Password = Annotated[
    str, StringConstraints(strip_whitespace=False, min_length=8, max_length=128)
]


class Login(InputModel):
    username: Username
    password: Password


class Register(Login):
    first_name: Name
    last_name: Name


class PasswordChange(InputModel):
    old_password: Password
    new_password: Password


class Refresh(InputModel):
    refresh_token: Annotated[str, Field(min_length=1, max_length=4096)]


class UserOut(OutputModel):
    id: int
    first_name: str
    last_name: str
    username: str


class TokenPair(OutputModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
