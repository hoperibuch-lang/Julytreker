"""Контент из JSON: тренировки, расписание, карточки, тексты.

Логика бота ничего не знает о конкретных упражнениях: всё берётся отсюда.
"""
import copy
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Callable

FILES = ("workouts", "schedule", "articles", "texts")
KINDS = ("strength", "stretch")


class ContentError(Exception):
    """Ошибка в JSON; текст можно показать администратору."""


def _need(cond: Any, message: str) -> None:
    if not cond:
        raise ContentError(message)


def _text(obj: dict, key: str, where: str, limit: int, required: bool = True) -> None:
    value = obj.get(key)
    if value in (None, "") and not required:
        return
    _need(isinstance(value, str) and value.strip(), f"{where}: заполни поле «{key}».")
    _need(len(value) <= limit, f"{where}: поле «{key}» длиннее {limit} символов.")


def validate(data: dict[str, dict]) -> None:
    workouts = data["workouts"].get("workouts")
    _need(isinstance(workouts, list) and workouts, "workouts.json: нужен непустой список «workouts».")
    seen: set[str] = set()
    for w in workouts:
        wid = w.get("id")
        where = f"Тренировка «{wid}»"
        _need(isinstance(wid, str) and re.fullmatch(r"\w{1,40}", wid), f"{where}: id — латиница, цифры и _, до 40 знаков.")
        _need(wid not in seen, f"{where}: id повторяется.")
        seen.add(wid)
        _text(w, "title", where, 60)
        _text(w, "duration", where, 30)
        _text(w, "note", where, 300, required=False)
        _need(w.get("kind") in KINDS, f"{where}: kind должен быть strength или stretch.")
        ex = w.get("exercises")
        _need(isinstance(ex, list) and 0 < len(ex) <= 20, f"{where}: нужно от 1 до 20 упражнений.")
        ids: set[str] = set()
        for e in ex:
            ew = f"{where}, упражнение «{e.get('name') or e.get('id')}»"
            _need(isinstance(e.get("id"), str) and re.fullmatch(r"\w{1,40}", e["id"]), f"{ew}: неверный id.")
            _need(e["id"] not in ids, f"{ew}: id повторяется.")
            ids.add(e["id"])
            _text(e, "name", ew, 70)
            _text(e, "reps", ew, 60)
            _text(e, "technique", ew, 450)
            _text(e, "tips", ew, 300, required=False)
            sets = e.get("sets")
            _need(sets is None or (isinstance(sets, int) and 1 <= sets <= 20), f"{ew}: sets — число от 1 до 20 или null.")
            _need(isinstance(e.get("image"), str) and Path(e["image"]).name == e["image"], f"{ew}: image — имя файла из content/images.")

    sch = data["schedule"]
    _need(isinstance(sch.get("weeks"), int) and 1 <= sch["weeks"] <= 20, "schedule.json: weeks — число от 1 до 20.")
    days = sch.get("days")
    _need(isinstance(days, list) and len(days) == 7, "schedule.json: в days должно быть ровно 7 дней.")
    for i, d in enumerate(days, 1):
        _need(d.get("workout") is None or d["workout"] in seen, f"schedule.json, день {i}: нет тренировки «{d.get('workout')}».")
        _text(d, "title", f"schedule.json, день {i}", 60)
        _text(d, "duration", f"schedule.json, день {i}", 30, required=False)

    arts = data["articles"].get("articles")
    _need(isinstance(arts, list) and len(arts) <= 60, "articles.json: нужен список «articles» (до 60 карточек).")
    aids: set[str] = set()
    for a in arts:
        where = f"Карточка «{a.get('title')}»"
        _need(isinstance(a.get("id"), str) and re.fullmatch(r"\w{1,40}", a["id"]) and a["id"] not in aids, f"{where}: неверный или повторный id.")
        aids.add(a["id"])
        _text(a, "title", where, 60)
        _text(a, "text", where, 3500)
    for key in ("welcome", "rest", "finished"):
        _text(data["texts"], key, "texts.json", 900)


class Content:
    def __init__(self, folder: Path):
        self.dir = Path(folder)
        self.images = self.dir / "images"
        self.data: dict[str, dict] = {}
        self.reload()

    def reload(self) -> None:
        """Перечитать файлы. При ошибке остаётся прежний контент."""
        data = {}
        for name in FILES:
            path = self.dir / f"{name}.json"
            try:
                data[name] = json.loads(path.read_text("utf-8-sig"))
            except FileNotFoundError:
                raise ContentError(f"Не найден файл {path.name}.") from None
            except json.JSONDecodeError as e:
                raise ContentError(f"{path.name}, строка {e.lineno}: ошибка в JSON ({e.msg}).") from None
            _need(isinstance(data[name], dict), f"{path.name}: на верхнем уровне нужен объект {{…}}.")
        validate(data)
        self.data = data

    def update(self, name: str, change: Callable[[dict], None]) -> None:
        """Изменить раздел: проверка, копия .bak, атомарная запись."""
        data = copy.deepcopy(self.data)
        change(data[name])
        validate(data)
        path = self.dir / f"{name}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data[name], ensure_ascii=False, indent=2) + "\n", "utf-8")
        shutil.copy2(path, path.with_suffix(".bak"))
        os.replace(tmp, path)
        self.data = data

    # --- чтение
    @property
    def weeks(self) -> int:
        return self.data["schedule"]["weeks"]

    @property
    def schedule(self) -> list[dict]:
        return self.data["schedule"]["days"]

    @property
    def workouts(self) -> list[dict]:
        return self.data["workouts"]["workouts"]

    @property
    def articles(self) -> list[dict]:
        return self.data["articles"]["articles"]

    def workout(self, wid: str | None) -> dict | None:
        return next((w for w in self.workouts if w["id"] == wid), None)

    def text(self, key: str) -> str:
        return self.data["texts"][key]

    def image(self, exercise: dict) -> Path | None:
        path = self.images / exercise["image"]
        return path if path.is_file() else None
