"""Резервная копия: python -m bot.backup [папка]

Копия базы делается средствами SQLite, поэтому бота останавливать не нужно.
"""
import os
import sqlite3
import sys
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from .config import ROOT, database_url

KEEP = 14


def make_backup(folder: Path, url: str, content: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"fitness-{datetime.now():%Y-%m-%d_%H-%M-%S}.zip"
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        if url.startswith("sqlite"):
            src = Path(url.split(":///", 1)[1])
            if not src.is_file():
                raise FileNotFoundError(f"Нет базы {src}: бот ещё не запускался?")
            copy = Path(tmp) / "fitness.db"
            with closing(sqlite3.connect(src)) as a, closing(sqlite3.connect(copy)) as b:
                a.backup(b)
            z.write(copy, "data/fitness.db")
        for f in sorted(content.rglob("*")):
            if f.is_file() and f.suffix not in (".tmp", ".bak"):
                z.write(f, Path("content") / f.relative_to(content))
    return out


def main() -> None:
    load_dotenv(ROOT / ".env")
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "backups"
    url = database_url()
    try:
        path = make_backup(folder, url, ROOT / "content")
    except FileNotFoundError as e:
        sys.exit(str(e))
    for old in sorted(folder.glob("fitness-*.zip"))[:-KEEP]:
        os.remove(old)
    print("Сохранено:", path)
    if not url.startswith("sqlite"):
        print("В архиве только контент. Базу PostgreSQL сохраняй через pg_dump.")


if __name__ == "__main__":
    main()
