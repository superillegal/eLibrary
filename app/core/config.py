import os
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import BaseModel, Field
from sqlalchemy.engine import make_url


DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///./data/library.sqlite3"


def database_path(url: str) -> Path:
    parsed = make_url(url)
    if parsed.drivername != "sqlite+aiosqlite" or not parsed.database:
        raise ValueError("DATABASE_URL must reference a local aiosqlite database")
    return Path(parsed.database)


def persistent_secret(directory: Path) -> str:
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / ".jwt-secret"
    if not target.exists():
        # Publish a complete, private key atomically even during parallel startup.
        with NamedTemporaryFile(dir=directory, mode="w") as temporary:
            temporary.write(secrets.token_hex(32))
            temporary.flush()
            try:
                os.link(temporary.name, target)
            except FileExistsError:
                pass
    return target.read_text().strip()


class Settings(BaseModel):
    database_url: str = DEFAULT_DATABASE_URL
    jwt_secret: str = Field(min_length=32)
    access_minutes: int = Field(default=15, ge=1)
    refresh_days: int = Field(default=7, ge=1)

    @classmethod
    def from_env(cls) -> "Settings":
        url = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
        secret = os.getenv("JWT_SECRET") or persistent_secret(database_path(url).parent)
        return cls(
            database_url=url,
            jwt_secret=secret,
            access_minutes=int(os.getenv("ACCESS_MINUTES", "15")),
            refresh_days=int(os.getenv("REFRESH_DAYS", "7")),
        )
