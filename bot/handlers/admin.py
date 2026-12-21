"""Редактирование контента прямо в Telegram. Доступно только ADMIN_IDS."""
import asyncio
import tempfile
import time
from html import escape
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, Message

from ..backup import make_backup
from ..content import ContentError
from ..dates import DAYS
from ..screens import exercise_text
from ..ui import HOME_BTN, App, Screen, btn

router = Router()


class AdminCB(CallbackData, prefix="a"):
    act: str
    i: int = 0      # тренировка, день или карточка
    j: int = 0      # упражнение
    f: str = ""     # поле


class Edit(StatesGroup):
    value = State()
    photo = State()


LABELS = {"name": "Название", "sets": "Подходы", "reps": "Повторения или время", "technique": "Техника", "tips": "Рекомендации",
          "title": "Название", "duration": "Продолжительность", "note": "Подсказка", "text": "Текст"}
OPTIONAL = {"tips", "note", "duration"}
BACK = btn("← Редактор", AdminCB(act="root"))


def is_admin(event, app: App) -> bool:
    return event.from_user.id in app.config.admins


def cut(s: str, n: int = 60) -> str:
    return s if len(s) <= n else s[:n - 1] + "…"


# --- экраны
def root() -> Screen:
    return Screen("<b>Редактор</b>\nИзменения видны сразу, перезапуск не нужен.", [
        [btn("Тренировки и упражнения", AdminCB(act="wl"))], [btn("Расписание", AdminCB(act="sl"))],
        [btn("Информационные карточки", AdminCB(act="al"))], [btn("Перечитать JSON-файлы", AdminCB(act="reload"))],
        [btn("Скачать резервную копию", AdminCB(act="backup"))], [HOME_BTN]])


def screen(app: App, act: str, i: int = 0, j: int = 0) -> Screen:
    c = app.content
    if act == "wl":
        return Screen("<b>Тренировки</b>", [[btn(w["title"], AdminCB(act="w", i=n))] for n, w in enumerate(c.workouts)] + [[BACK]])
    if act == "w":
        w = c.workouts[i]
        rows = [[btn(f"{n + 1}. {e['name']}", AdminCB(act="e", i=i, j=n))] for n, e in enumerate(w["exercises"])]
        rows.append([btn(LABELS[f], AdminCB(act="ew", i=i, f=f)) for f in ("title", "duration", "note")])
        return Screen(f"<b>{escape(w['title'])}</b>\n{escape(w['duration'])}\n\n{escape(w.get('note') or '')}\n\nВыбери упражнение или поле тренировки.",
                      rows + [[btn("← Тренировки", AdminCB(act="wl"))]])
    if act == "e":
        e = c.workouts[i]["exercises"][j]
        def f(x):
            return btn(LABELS[x], AdminCB(act="ee", i=i, j=j, f=x))
        return Screen(exercise_text(e), [[f("name"), f("sets")], [f("reps")], [f("technique"), f("tips")],
                      [btn("Заменить фото", AdminCB(act="ph", i=i, j=j))], [btn("← Тренировка", AdminCB(act="w", i=i))]], c.image(e))
    if act == "sl":
        return Screen("<b>Расписание</b>\nПовторяется каждую неделю.",
                      [[btn(f"{DAYS[n]}: {d['title']}", AdminCB(act="s", i=n))] for n, d in enumerate(c.schedule)] + [[BACK]])
    if act == "s":
        d = c.schedule[i]
        w = c.workout(d["workout"])
        rows = [[btn(("✓ " if x["id"] == d["workout"] else "") + x["title"], AdminCB(act="ss", i=i, j=n))] for n, x in enumerate(c.workouts)]
        rows.append([btn(("✓ " if not w else "") + "Отдых", AdminCB(act="ss", i=i, j=-1))])
        rows.append([btn(LABELS[f], AdminCB(act="es", i=i, f=f)) for f in (("title", "duration") if w else ("title",))])
        return Screen(f"<b>{DAYS[i]}</b>\n{escape(d['title'])}\n{escape(d.get('duration') or (w or {}).get('duration', ''))}\n\nВыбери занятие на этот день.",
                      rows + [[btn("← Расписание", AdminCB(act="sl"))]])
    if act == "al":
        rows = [[btn(a["title"], AdminCB(act="a", i=n))] for n, a in enumerate(c.articles)]
        return Screen("<b>Информационные карточки</b>", rows + [[btn("Добавить карточку", AdminCB(act="an"), "primary")], [BACK]])
    if act == "a":
        a = c.articles[i]
        return Screen(f"<b>{escape(a['title'])}</b>\n\n{escape(a['text'])}",
                      [[btn("Название", AdminCB(act="ea", i=i, f="title")), btn("Текст", AdminCB(act="ea", i=i, f="text"))],
                       [btn("Удалить", AdminCB(act="ad", i=i))], [btn("← Карточки", AdminCB(act="al"))]])
    return root()


def target(data: dict, kind: str, i: int, j: int) -> dict:
    """Изменяемый объект внутри раздела."""
    if kind == "ew":
        return data["workouts"][i]
    if kind == "ee":
        return data["workouts"][i]["exercises"][j]
    return data["days"][i] if kind == "es" else data["articles"][i]


# вид правки -> (файл, экран, куда вернуться)
KIND = {"ew": ("workouts", "w"), "ee": ("workouts", "e"), "es": ("schedule", "s"), "ea": ("articles", "a")}


# --- вход
@router.message(Command("admin"))
async def admin(m: Message, app: App, state: FSMContext):
    if not is_admin(m, app):
        await m.answer(f"Редактор доступен администратору. Твой Telegram ID: <code>{m.from_user.id}</code>\n\n"
                       "Если это твой бот, добавь ID в ADMIN_IDS в файле .env и перезапусти бота.")
        return
    await state.clear()
    await app.send(m.bot, m.from_user.id, root())


@router.callback_query(AdminCB.filter())
async def click(cb: CallbackQuery, callback_data: AdminCB, app: App, state: FSMContext):
    if not is_admin(cb, app):
        return "Доступно только администратору."
    await state.clear()
    act, i, j, f = callback_data.act, callback_data.i, callback_data.j, callback_data.f
    try:
        return await handle(cb, app, state, act, i, j, f)
    except IndexError:      # контент изменился после показа кнопки
        await app.edit(cb, root())
        return "Список изменился. Открой раздел ещё раз."


async def handle(cb: CallbackQuery, app: App, state: FSMContext, act: str, i: int, j: int, f: str):
    c = app.content
    if act == "reload":
        try:
            c.reload()
            return "Готово, файлы прочитаны"
        except ContentError as e:
            await cb.message.answer(f"Оставляю прежний контент.\n\n{escape(str(e))}")
            return None
    if act == "backup":
        with tempfile.TemporaryDirectory() as tmp:
            path = await asyncio.to_thread(make_backup, Path(tmp), app.config.database_url, app.content.dir)
            await cb.message.answer_document(FSInputFile(path), caption="База и контент. Храни файл в надёжном месте.")
        return None
    if act == "ss":
        w = c.workouts[j] if j >= 0 else None
        def change(d):
            d["days"][i] = {"workout": w["id"], "title": w["title"], "duration": w["duration"]} if w else {"workout": None, "title": "Отдых"}
        c.update("schedule", change)
        await app.edit(cb, screen(app, "s", i))
        return "Расписание изменено"
    if act == "ad":
        a = c.articles[i]
        await app.edit(cb, Screen(f"Удалить карточку «{escape(a['title'])}»?", [
            [btn("Удалить", AdminCB(act="adx", i=i, f=a["id"]), "danger")], [btn("Отмена", AdminCB(act="a", i=i))]]))
        return None
    if act == "adx":
        c.update("articles", lambda d: d.update(articles=[a for a in d["articles"] if a["id"] != f]))
        await app.edit(cb, screen(app, "al"))
        return "Карточка удалена"
    if act in KIND:
        obj = target(c.data[KIND[act][0]], act, i, j)
        await state.set_state(Edit.value)
        await state.set_data({"kind": act, "i": i, "j": j, "f": f})
        now = obj.get(f)
        hint = "\n\nОтправь «-», чтобы убрать." if f in OPTIONAL and act != "ew" or f in ("sets", "note") else ""
        await app.edit(cb, Screen(f"<b>{LABELS[f]}</b>\nСейчас:\n<code>{escape(str(now or '—'))}</code>\n\nОтправь новое значение.{hint}",
                                  [[btn("Отмена", AdminCB(act=KIND[act][1], i=i, j=j))]]))
        return None
    if act == "an":
        await state.set_state(Edit.value)
        await state.set_data({"kind": "new", "f": "title"})
        await app.edit(cb, Screen("<b>Новая карточка</b>\nОтправь название, до 60 символов.", [[btn("Отмена", AdminCB(act="al"))]]))
        return None
    if act == "ph":
        e = c.workouts[i]["exercises"][j]
        await state.set_state(Edit.photo)
        await state.set_data({"i": i, "j": j, "id": e["id"]})
        await app.edit(cb, Screen(f"<b>{escape(e['name'])}</b>\nОтправь новое фото. Лучше горизонтальное, 4:3.",
                                  [[btn("Отмена", AdminCB(act="e", i=i, j=j))]]))
        return None
    await app.edit(cb, screen(app, act, i, j))
    return None


@router.message(Edit.value, F.text, ~F.text.startswith("/"))
async def value(m: Message, app: App, state: FSMContext):
    if not is_admin(m, app):
        return
    data, text = await state.get_data(), m.text.strip()
    kind, f = data["kind"], data["f"]
    try:
        if kind == "new":
            if f == "title":
                if len(text) > 60:
                    raise ContentError("Название длиннее 60 символов.")
                await state.update_data(title=text, f="text")
                await m.answer("Теперь отправь текст карточки, до 3500 символов.")
                return
            app.content.update("articles", lambda d: d["articles"].append(
                {"id": f"card_{time.time_ns() // 1_000_000}", "title": data["title"], "text": text}))
            result = screen(app, "a", len(app.content.articles) - 1)
        else:
            new = None if text in ("-", "–", "—") and (f in OPTIONAL or f == "sets") else text
            if f == "sets" and new is not None:
                if not new.isdigit():
                    raise ContentError("Подходы — целое число, например 3.")
                new = int(new)
            i, j = data["i"], data["j"]
            app.content.update(KIND[kind][0], lambda d: target(d, kind, i, j).update({f: new}))
            result = screen(app, KIND[kind][1], i, j)
    except ContentError as e:
        await m.answer(f"Не сохранено. {escape(str(e))}\n\nОтправь исправленный вариант.")
        return
    except IndexError:
        result = root()
    await state.clear()
    await app.send(m.bot, m.from_user.id, result)


@router.message(Edit.photo, F.photo)
async def photo(m: Message, app: App, state: FSMContext):
    if not is_admin(m, app):
        return
    data = await state.get_data()
    i, j = data["i"], data["j"]
    name = f"{data['id']}_{time.time_ns() // 1_000_000}.jpg"
    tmp = app.content.images / (name + ".tmp")
    await m.bot.download(m.photo[-1], destination=tmp)
    tmp.replace(app.content.images / name)
    try:
        app.content.update("workouts", lambda d: d["workouts"][i]["exercises"][j].update(image=name))
        result = screen(app, "e", i, j)
    except IndexError:
        result = root()
    await state.clear()
    await app.send(m.bot, m.from_user.id, result)


@router.message(Edit.photo, ~F.text.startswith("/"))
async def not_photo(m: Message):
    await m.answer("Нужна картинка, отправленная как фото, а не как файл.")
