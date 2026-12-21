"""Показ экранов: один экран — одно сообщение, которое обновляется на месте."""
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (BufferedInputFile, CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup,
                           InputMediaPhoto, KeyboardButton, Message, ReplyKeyboardMarkup)

from .config import Config
from .content import Content
from .db import Run, Storage, User
from .program import Program, monday

log = logging.getLogger(__name__)

B_WEEK, B_TODAY, B_CAL = "🏠 Моя неделя", "💪 Тренировка сегодня", "📅 Календарь"
B_PROG, B_INFO, B_HOME, B_SET = "📊 Мой прогресс", "📚 Полезная информация", "Главное меню", "⚙️ Настройки"

MENU = ReplyKeyboardMarkup(resize_keyboard=True, is_persistent=True, keyboard=[
    [KeyboardButton(text=B_WEEK), KeyboardButton(text=B_TODAY)],
    [KeyboardButton(text=B_CAL), KeyboardButton(text=B_PROG)],
    [KeyboardButton(text=B_INFO)],
    [KeyboardButton(text=B_HOME), KeyboardButton(text=B_SET)],
])


# --- данные кнопок. day — порядковый номер даты; src — куда вернуться: h, w или c
class Nav(CallbackData, prefix="n"):
    to: str


class DayCB(CallbackData, prefix="d"):
    act: str        # open | info | done | missed | clear
    day: int
    src: str = "h"
    view: str = "open"      # что показать после отметки: open | info | week


class ExCB(CallbackData, prefix="e"):
    day: int
    i: int
    src: str


class CalCB(CallbackData, prefix="c"):
    week: int


class InfoCB(CallbackData, prefix="i"):
    id: str


class HistCB(CallbackData, prefix="h"):
    page: int


class MeasCB(CallbackData, prefix="m"):
    act: str        # view | add | drop
    metric: str


class SetCB(CallbackData, prefix="s"):
    act: str
    val: str = ""


def btn(text: str, cb: CallbackData, style: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=cb.pack(), style=style)


HOME_BTN = btn("Главное меню", Nav(to="home"))


@dataclass
class Screen:
    text: str
    rows: list[list[InlineKeyboardButton]] = field(default_factory=list)
    photo: bytes | Path | None = None

    @property
    def kb(self) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=self.rows)


@dataclass
class App:
    """Общие зависимости; передаются во все обработчики."""
    config: Config
    db: Storage
    content: Content

    def now(self) -> datetime:
        return datetime.now(self.config.tz)

    def today(self) -> date:
        return self.now().date()

    async def ensure(self, uid: int) -> tuple[User, Run]:
        user = await self.db.user(uid) or await self.db.add_user(uid)
        run = await self.db.run(uid)
        if not run:
            today = self.today()
            run = await self.db.new_run(uid, monday(today), today)
        return user, run

    async def program(self, uid: int) -> Program:
        _, run = await self.ensure(uid)
        return Program(run, await self.db.logs(run.id), self.content, self.today())

    # --- отправка
    async def _media(self, bot: Bot, photo: bytes | Path, fresh=False):
        """(что отправить, ключ кэша). Файлы грузятся в Telegram один раз, дальше — file_id."""
        if isinstance(photo, bytes):
            return BufferedInputFile(photo, "screen.jpg"), None
        st = photo.stat()
        key = f"{bot.id}:{photo.name}:{st.st_mtime_ns}:{st.st_size}"
        cached = None if fresh else await self.db.file_id(key)
        return cached or FSInputFile(photo), key

    async def _remember(self, key: str | None, media, msg) -> None:
        if key and not isinstance(media, str) and isinstance(msg, Message) and msg.photo:
            await self.db.set_file_id(key, msg.photo[-1].file_id)

    async def send(self, bot: Bot, uid: int, screen: Screen) -> Message:
        """Новый экран. Предыдущий убирается, чтобы чат не засорялся."""
        if screen.photo is None:
            msg = await bot.send_message(uid, screen.text, reply_markup=screen.kb)
        else:
            media, key = await self._media(bot, screen.photo)
            try:
                msg = await bot.send_photo(uid, media, caption=screen.text, reply_markup=screen.kb)
            except TelegramBadRequest:
                if not isinstance(media, str):
                    raise
                media, key = await self._media(bot, screen.photo, fresh=True)      # file_id устарел
                msg = await bot.send_photo(uid, media, caption=screen.text, reply_markup=screen.kb)
            await self._remember(key, media, msg)
        user = await self.db.user(uid)
        if user:
            await self.db.set_user(uid, screen_id=msg.message_id)
            if user.screen_id and user.screen_id != msg.message_id:
                await self.delete(bot, uid, user.screen_id)
        return msg

    async def edit(self, cb: CallbackQuery, screen: Screen) -> None:
        """Обновить экран, на котором нажали кнопку; если нельзя — прислать заново."""
        msg = cb.message
        if not isinstance(msg, Message) or (screen.photo is None and not msg.text):
            await self.send(cb.bot, cb.from_user.id, screen)
            if msg:
                await self.delete(cb.bot, cb.from_user.id, msg.message_id)
            return
        for fresh in (False, True):
            media = key = None
            try:
                if screen.photo is None:
                    await msg.edit_text(screen.text, reply_markup=screen.kb)
                else:
                    media, key = await self._media(cb.bot, screen.photo, fresh)
                    res = await msg.edit_media(InputMediaPhoto(media=media, caption=screen.text), reply_markup=screen.kb)
                    await self._remember(key, media, res)
                return
            except TelegramBadRequest as e:
                if "not modified" in e.message:
                    return
                if not isinstance(media, str):
                    log.info("Не удалось изменить сообщение (%s), отправляю новое", e.message)
                    break
        await self.send(cb.bot, cb.from_user.id, screen)
        await self.delete(cb.bot, cb.from_user.id, msg.message_id)

    @staticmethod
    async def delete(bot: Bot, uid: int, message_id: int) -> None:
        try:
            await bot.delete_message(uid, message_id)
        except TelegramAPIError:
            pass        # старше 48 часов или уже удалено
