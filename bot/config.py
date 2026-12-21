"""Настройки из файла .env."""
import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    token: str
    admins: frozenset[int]
    allowed: frozenset[int]
    tz: ZoneInfo
    database_url: str
    content_dir: Path = ROOT / "content"


def _ids(name: str) -> frozenset[int]:
    raw = os.getenv(name, "").replace(";", ",")
    try:
        return frozenset(int(x) for x in raw.split(",") if x.strip())
    except ValueError:
        raise ConfigError(f"{name}: нужны числовые ID через запятую, а указано «{raw}».") from None


def database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip() or "sqlite+aiosqlite:///data/fitness.db"
    prefix = "sqlite+aiosqlite:///"
    if url.startswith(prefix):
        path = Path(url[len(prefix):])
        if not path.is_absolute():
            path = ROOT / path
        path.parent.mkdir(parents=True, exist_ok=True)
        url = prefix + path.as_posix()
    return url


def load_config() -> Config:
    load_dotenv(ROOT / ".env")
    token = os.getenv("BOT_TOKEN", "").strip()
    if ":" not in token:
        raise ConfigError("Не указан BOT_TOKEN. Скопируй .env.example в .env и вставь токен от @BotFather.")
    tz_name = os.getenv("TIMEZONE", "").strip() or "Europe/Minsk"
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ConfigError(f"TIMEZONE: не знаю часовой пояс «{tz_name}». Пример: Europe/Minsk.") from None
    return Config(token, _ids("ADMIN_IDS"), _ids("ALLOWED_USER_IDS"), tz, database_url())
