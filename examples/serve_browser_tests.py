"""Run the browser suite's API with a fresh SQLite database."""

import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from app.core.config import Settings
from app.main import create_app


if __name__ == "__main__":
    with TemporaryDirectory(prefix="library-browser-") as directory:
        settings = Settings(
            database_url=f"sqlite+aiosqlite:///{Path(directory) / 'library.sqlite3'}",
            jwt_secret=secrets.token_hex(32),
        )
        uvicorn.run(create_app(settings), host="127.0.0.1", port=int(sys.argv[1]))
