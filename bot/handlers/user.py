"""Все действия пользователя."""
import re
from datetime import date, timedelta

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from .. import screens
from ..program import DONE, MISSED, monday
from ..ui import (B_CAL, B_HOME, B_INFO, B_PROG, B_SET, B_TODAY, B_WEEK, MENU, App, CalCB, DayCB, ExCB, HistCB, InfoCB,
                  MeasCB, Nav, Screen, SetCB)

router = Router()
STALE = "Эта кнопка устарела. Показываю актуальный экран."


class Ask(StatesGroup):
    measure = State()
    time = State()


async def build(app: App, uid: int, to: str) -> Screen:
    """Экран раздела по имени."""
    p = await app.program(uid)
    if to == "week":
        return await screens.week(app, p)
    if to == "today":
        if not p.upcoming and not p.finished and p.day(p.today).is_workout:
            return await screens.workout(app, p, p.today, "h", await app.db.user(uid))
        return await screens.home(app, p)
    if to == "calendar":
        return await screens.calendar(app, p, p.week)
    if to == "progress":
        _, total = await app.db.history(uid, 0, 1)
        return await screens.progress(app, p, total)
    if to == "measures":
        return await screens.measures(app, uid)
    if to == "info":
        return screens.articles(app)
    if to == "settings":
        return screens.settings(await app.db.user(uid), p, str(app.config.tz))
    return await screens.home(app, p)


# --- сообщения
@router.message(CommandStart())
async def start(m: Message, app: App, state: FSMContext):
    await state.clear()
    await app.ensure(m.from_user.id)
    await m.answer(app.content.text("welcome"), reply_markup=MENU, parse_mode=None)
    await app.send(m.bot, m.from_user.id, await build(app, m.from_user.id, "home"))


SECTIONS = {B_WEEK: "week", B_TODAY: "today", B_CAL: "calendar", B_PROG: "progress", B_INFO: "info",
            B_HOME: "home", B_SET: "settings"}
COMMANDS = {"menu": "home", "week": "week", "today": "today", "calendar": "calendar", "progress": "progress",
            "info": "info", "settings": "settings"}


async def open_section(m: Message, app: App, state: FSMContext, to: str):
    await state.clear()
    await app.send(m.bot, m.from_user.id, await build(app, m.from_user.id, to))
    await app.delete(m.bot, m.from_user.id, m.message_id)


@router.message(F.text.in_(SECTIONS))
async def by_button(m: Message, app: App, state: FSMContext):
    await open_section(m, app, state, SECTIONS[m.text])


@router.message(Command(*COMMANDS))
async def by_command(m: Message, app: App, state: FSMContext, command):
    await open_section(m, app, state, COMMANDS[command.command.lower()])


# --- кнопки
@router.callback_query(Nav.filter())
async def nav(cb: CallbackQuery, callback_data: Nav, app: App, state: FSMContext):
    await state.clear()
    await app.edit(cb, await build(app, cb.from_user.id, callback_data.to))


@router.callback_query(DayCB.filter())
async def day(cb: CallbackQuery, callback_data: DayCB, app: App, state: FSMContext):
    await state.clear()
    uid, c = cb.from_user.id, callback_data
    p = await app.program(uid)
    d = date.fromordinal(c.day)
    if not p.contains(d):
        await app.edit(cb, await screens.home(app, p))
        return STALE
    toast, view = None, c.act
    if c.act in ("done", "missed", "clear"):
        view = c.view
        x = p.day(d)
        if not p.can_mark(d):
            toast = "Отметить можно будет, когда начнётся эта неделя." if x.is_workout else "В этот день отдых."
        elif c.act == "clear":
            await app.db.clear_log(p.run.id, d)
            toast = "Отметка снята"
        elif x.status == c.act == DONE:
            toast = "Уже отмечено"      # повторное нажатие ничего не меняет
        else:
            await app.db.set_log(p.run.id, d, DONE if c.act == "done" else MISSED, x.workout_id, x.title, x.duration, x.kind)
            toast = "Отлично! Занятие отмечено" if c.act == "done" else "Отмечено как пропущенное"
        p = await app.program(uid)
    if view == "week":
        s = await screens.week(app, p)
    elif view == "home":
        s = await screens.home(app, p)
    elif view == "info":
        s = await screens.day_info(app, p, d, c.src)
    else:
        s = await screens.workout(app, p, d, c.src, await app.db.user(uid))
    await app.edit(cb, s)
    return toast


@router.callback_query(ExCB.filter())
async def exercise(cb: CallbackQuery, callback_data: ExCB, app: App):
    c = callback_data
    p = await app.program(cb.from_user.id)
    d = date.fromordinal(c.day)
    if not p.contains(d):
        await app.edit(cb, await screens.home(app, p))
        return STALE
    await app.db.set_user(cb.from_user.id, last_day=d, last_exercise=c.i)
    await app.edit(cb, await screens.exercise(app, p, d, c.i, c.src))


@router.callback_query(CalCB.filter())
async def calendar(cb: CallbackQuery, callback_data: CalCB, app: App):
    await app.edit(cb, await screens.calendar(app, await app.program(cb.from_user.id), callback_data.week))


@router.callback_query(HistCB.filter())
async def history(cb: CallbackQuery, callback_data: HistCB, app: App):
    await app.edit(cb, await screens.history(app, cb.from_user.id, max(callback_data.page, 0)))


@router.callback_query(InfoCB.filter())
async def article(cb: CallbackQuery, callback_data: InfoCB, app: App):
    s = screens.article(app, callback_data.id)
    await app.edit(cb, s or screens.articles(app))
    return None if s else STALE


# --- замеры
@router.callback_query(MeasCB.filter(F.metric.in_(screens.METRICS)))
async def measure(cb: CallbackQuery, callback_data: MeasCB, app: App, state: FSMContext):
    c = callback_data
    if c.act == "add":
        await state.set_state(Ask.measure)
        await state.set_data({"metric": c.metric})
        await app.edit(cb, screens.measure_ask(c.metric))
        return
    if c.act == "drop":
        await app.db.drop_last_measurement(cb.from_user.id, c.metric)
    await app.edit(cb, await screens.measure(app, cb.from_user.id, c.metric))
    return "Запись удалена" if c.act == "drop" else None


@router.message(Ask.measure, F.text, ~F.text.startswith("/"))
async def measure_value(m: Message, app: App, state: FSMContext):
    metric = (await state.get_data())["metric"]
    name, unit, lo, hi, _ = screens.METRICS[metric]
    found = re.fullmatch(r"\s*(\d{1,3}(?:[.,]\d+)?)\s*(?:кг|см|kg|cm)?\.?\s*", m.text, re.I)
    value = round(float(found[1].replace(",", ".")), 1) if found else None
    if value is None or not lo <= value <= hi:
        await m.answer(f"Не получилось распознать. Отправь одно число от {lo} до {hi}, например {'62,5' if unit == 'кг' else '70'}.")
        return
    await state.clear()
    await app.db.set_measurement(m.from_user.id, metric, app.today(), value)
    await app.send(m.bot, m.from_user.id, await screens.measure(app, m.from_user.id, metric))


# --- настройки
async def set_time(app: App, uid: int, value: str) -> None:
    """Включает напоминание. Если время сегодня уже прошло, первое придёт в следующий день занятия."""
    now = app.now()
    passed = value <= now.strftime("%H:%M")
    await app.db.set_user(uid, reminder_on=True, reminder_time=value, reminded_on=now.date() if passed else None)


@router.callback_query(SetCB.filter())
async def settings(cb: CallbackQuery, callback_data: SetCB, app: App, state: FSMContext):
    await state.clear()
    uid, act, val = cb.from_user.id, callback_data.act, callback_data.val
    p = await app.program(uid)
    if act == "time":
        await state.set_state(Ask.time)
        await app.edit(cb, screens.reminder_times())
        return
    if act == "restart":
        await app.edit(cb, screens.restart(p))
        return
    if act == "new" or act == "start":
        if act == "start" and p.logs:
            await app.edit(cb, await screens.home(app, p))
            return "Программа уже идёт. Начать заново можно в настройках."
        today = app.today()
        first = monday(today) + timedelta(days=7 if val == "next" else 0)
        await app.db.new_run(uid, first, max(first, today))
        await app.edit(cb, await build(app, uid, "home"))
        return "Готово"
    toast = None
    if act == "rem":
        if val == "on":
            await set_time(app, uid, (await app.db.user(uid)).reminder_time)
        else:
            await app.db.set_user(uid, reminder_on=False)
        toast = "Напоминания включены" if val == "on" else "Напоминания выключены"
    elif act == "at" and re.fullmatch(r"([01]\d|2[0-3])[0-5]\d", val):
        await set_time(app, uid, f"{val[:2]}:{val[2:]}")
        toast = f"Напомню в {val[:2]}:{val[2:]}"
    await app.edit(cb, await build(app, uid, "settings"))
    return toast


@router.message(Ask.time, F.text, ~F.text.startswith("/"))
async def time_value(m: Message, app: App, state: FSMContext):
    found = re.fullmatch(r"\s*([01]?\d|2[0-3])[:. -]([0-5]\d)\s*", m.text)
    if not found:
        await m.answer("Не получилось распознать время. Отправь его так: 18:30.")
        return
    await state.clear()
    await set_time(app, m.from_user.id, f"{int(found[1]):02}:{found[2]}")
    await app.send(m.bot, m.from_user.id, await build(app, m.from_user.id, "settings"))


# --- всё остальное (подключается последним)
fallback = Router()


@fallback.message(StateFilter("*"))
async def unknown(m: Message):
    await m.answer("Я понимаю только кнопки. Выбери раздел в меню внизу.", reply_markup=MENU)


@fallback.callback_query()
async def unknown_button(cb: CallbackQuery, app: App):
    await app.edit(cb, await build(app, cb.from_user.id, "home"))
    return STALE
