from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
import os


ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
UPLOADS_DIR = ROOT_DIR / "uploads"
LOGS_DIR = ROOT_DIR / "logs"


@dataclass(frozen=True)
class Settings:
    proxyapi_key: str | None
    proxyapi_base_url: str | None
    model: str
    sqlite_path: Path
    basic_auth_user: str | None
    basic_auth_pass: str | None


def get_settings() -> Settings:
    load_dotenv()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    sqlite_path = Path(os.getenv("SQLITE_PATH", str(DATA_DIR / "app.sqlite3")))
    return Settings(
        proxyapi_key=os.getenv("PROXYAPI_KEY"),
        proxyapi_base_url=os.getenv("PROXYAPI_BASE_URL"),
        model=os.getenv("MODEL", "gpt-4.1-mini"),
        sqlite_path=sqlite_path,
        basic_auth_user=os.getenv("BASIC_AUTH_USER") or None,
        basic_auth_pass=os.getenv("BASIC_AUTH_PASS") or None,
    )
