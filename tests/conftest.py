import asyncio
import shutil
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import pytest_asyncio

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import (AnswerCallbackQuery, DeleteMessage, EditMessageMedia, EditMessageText, SendDocument, SendMessage,
                             SendPhoto)
from aiogram.types import CallbackQuery, Chat, FSInputFile, Message, PhotoSize, Update, User

from bot.__main__ import build_dispatcher
from bot.config import ROOT, Config
from bot.content import Content
from bot.db import Storage
from bot.ui import App

TZ = ZoneInfo("Europe/Minsk")
UID, ADMIN = 100, 1


class FakeTelegram(BaseSession):
    """Ведёт себя как сервер Telegram: хранит сообщения и соблюдает его ограничения."""

    def __init__(self):
        super().__init__()
        self.calls, self.chat, self.next_id, self.uploads = [], {}, 1000, 0
        self.toast = None
        self.bad_files = set()

    async def close(self): ...

    async def stream_content(self, *a, **k):
        yield (ROOT / "content/images/plank.jpg").read_bytes()

    def _media(self, method, media):
        if isinstance(media, str):
            if media in self.bad_files:
                raise TelegramBadRequest(method, "wrong file identifier")
            return media
        assert Path(media.path).is_file() if isinstance(media, FSInputFile) else media.data[:2] == b"\xff\xd8"
        self.uploads += 1
        return f"file{self.uploads}"

    def _check(self, kb, text, limit):
        assert len(text or "") <= limit
        for row in getattr(kb, "inline_keyboard", None) or []:
            assert 0 < len(row) <= 8
            for b in row:
                assert b.text and len(b.callback_data.encode()) <= 64

    def _msg(self, bot, chat, mid, text=None, file=None, kb=None, caption=None):
        m = Message(message_id=mid, date=datetime.now(TZ), chat=Chat(id=chat, type="private"), text=text, caption=caption,
                    photo=[PhotoSize(file_id=file, file_unique_id=file, width=1, height=1)] if file else None,
                    reply_markup=kb if hasattr(kb, "inline_keyboard") else None).as_(bot)
        self.chat[mid] = m
        return m

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, SendMessage):
            assert method.text
            self._check(method.reply_markup, method.text, 4096)
            self.next_id += 1
            return self._msg(bot, method.chat_id, self.next_id, method.text, kb=method.reply_markup)
        if isinstance(method, SendPhoto):
            self._check(method.reply_markup, method.caption, 1024)
            f = self._media(method, method.photo)
            self.next_id += 1
            return self._msg(bot, method.chat_id, self.next_id, file=f, kb=method.reply_markup, caption=method.caption)
        if isinstance(method, SendDocument):
            self.next_id += 1
            return self._msg(bot, method.chat_id, self.next_id, "doc")
        if isinstance(method, EditMessageText):
            old = self.chat[method.message_id]
            assert old.text, "нельзя превратить фото в текст"
            self._check(method.reply_markup, method.text, 4096)
            if old.text == method.text and old.reply_markup == method.reply_markup:
                raise TelegramBadRequest(method, "message is not modified")
            return self._msg(bot, method.chat_id, method.message_id, method.text, kb=method.reply_markup)
        if isinstance(method, EditMessageMedia):
            self._check(method.reply_markup, method.media.caption, 1024)
            f = self._media(method, method.media.media)
            return self._msg(bot, method.chat_id, method.message_id, file=f, kb=method.reply_markup, caption=method.media.caption)
        if isinstance(method, DeleteMessage):
            self.chat.pop(method.message_id, None)
            return True
        if isinstance(method, AnswerCallbackQuery):
            self.toast = method.text
            return True
        if type(method).__name__ == "GetFile":
            from aiogram.types import File
            return File(file_id="x", file_unique_id="x", file_path="photos/x.jpg")
        raise AssertionError(f"неожиданный запрос {method!r}")


class Client:
    """Пользователь: пишет сообщения и нажимает кнопки."""

    def __init__(self, bot, dp, tg, uid):
        self.bot, self.dp, self.tg, self.uid, self.n = bot, dp, tg, uid, uid * 10000

    def _user(self):
        return User(id=self.uid, is_bot=False, first_name="Аня")

    @property
    def screen(self) -> Message:
        return self.tg.chat[max(k for k, m in self.tg.chat.items() if m.chat.id == self.uid and m.reply_markup)]

    @property
    def body(self) -> str:
        return self.screen.text or self.screen.caption or ""

    def buttons(self):
        return [b for r in self.screen.reply_markup.inline_keyboard for b in r]

    def labels(self):
        return [b.text for b in self.buttons()]

    async def feed(self, **kw):
        self.n += 1
        await self.dp.feed_update(self.bot, Update(update_id=self.n, **kw))

    async def say(self, text=None, **kw):
        self.n += 1
        await self.feed(message=Message(message_id=self.n % 1000, date=datetime.now(TZ), chat=Chat(id=self.uid, type="private"),
                                        from_user=self._user(), text=text, **kw))

    async def data(self, data, message=None):
        self.tg.toast = None
        await self.feed(callback_query=CallbackQuery(id="1", from_user=self._user(), chat_instance="1", data=data,
                                                     message=message or self.screen))

    async def tap(self, label):
        b = next((b for b in self.buttons() if b.text.startswith(label)), None)
        assert b, f"нет кнопки «{label}» среди {self.labels()}"
        await self.data(b.callback_data)


@pytest_asyncio.fixture
async def env(tmp_path):
    shutil.copytree(ROOT / "content", tmp_path / "content")
    tz = TZ
    cfg = Config("1:x", frozenset({ADMIN}), frozenset(), tz, f"sqlite+aiosqlite:///{tmp_path}/t.db", tmp_path / "content")

    class Env:
        clock = datetime(2026, 12, 23, 10, 0, tzinfo=tz)     # среда

        async def restart(self):
            """Новый процесс поверх той же базы."""
            if getattr(self, "app", None):
                await self.app.db.close()
            self.app = App(cfg, Storage(cfg.database_url), Content(cfg.content_dir))
            self.app.now = lambda: self.clock
            await self.app.db.create()
            self.tg = getattr(self, "tg", None) or FakeTelegram()
            self.bot = Bot("1:x", session=self.tg, default=DefaultBotProperties(parse_mode="HTML"))
            self.dp = build_dispatcher(self.app)

        def client(self, uid=UID):
            return Client(self.bot, self.dp, self.tg, uid)

        def goto(self, y, m, d, h=10, mi=0):
            self.clock = datetime(y, m, d, h, mi, tzinfo=tz)

    e = Env()
    await e.restart()
    yield e
    await e.app.db.close()
