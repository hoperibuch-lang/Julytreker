"""Запуск: python -m bot"""
import asyncio
import logging
import sys
from collections import defaultdict
from contextlib import suppress

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError,
                                TelegramUnauthorizedError)
from aiogram.types import BotCommand, ErrorEvent
from aiogram.utils.token import TokenValidationError

from . import reminders
from .config import Config, ConfigError, load_config
from .content import Content, ContentError
from .db import Storage
from .handlers import admin, user
from .ui import App

log = logging.getLogger("bot")
ERROR = "Что-то пошло не так. Попробуй ещё раз или нажми «Главное меню»."


class OneByOne:
    """Доступ и очередь: действия одного человека выполняются по порядку, двойные нажатия не мешают друг другу."""

    def __init__(self, config: Config):
        self.config = config
        self.locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def __call__(self, handler, event, data):
        who = data.get("event_from_user")
        if who is None:
            return None
        c = self.config
        if c.allowed and who.id not in c.allowed | c.admins:
            with suppress(TelegramAPIError):
                if event.callback_query:
                    await event.callback_query.answer("Это личный бот.")
                elif event.message and event.message.chat.type == "private":
                    await event.message.answer(f"Это личный бот. Твой Telegram ID: <code>{who.id}</code>")
            return None
        async with self.locks[who.id]:
            return await handler(event, data)


async def answer_callback(handler, event, data):
    """Обработчик может вернуть строку — она появится всплывающей подсказкой."""
    toast = await handler(event, data)
    with suppress(TelegramBadRequest):      # нажатие слишком старое
        await event.answer(toast if isinstance(toast, str) else None)
    return None


async def on_error(event: ErrorEvent):
    if isinstance(event.exception, TelegramForbiddenError):
        return True      # пользователь заблокировал бота
    log.error("Ошибка при обработке обновления", exc_info=event.exception)
    with suppress(TelegramAPIError):
        if event.update.callback_query:
            await event.update.callback_query.answer(ERROR, show_alert=True)
        elif event.update.message:
            await event.update.message.answer(ERROR)
    return True


def build_dispatcher(app: App) -> Dispatcher:
    dp = Dispatcher(app=app)
    # роутеры — объекты модулей; для повторной сборки (в тестах) отцепляем их от прежнего диспетчера
    for r in (admin.router, user.router, user.fallback):
        r._parent_router = None
        dp.include_router(r)
    dp.message.filter(F.chat.type == "private")
    dp.update.outer_middleware(OneByOne(app.config))
    dp.callback_query.middleware(answer_callback)
    dp.errors.register(on_error)
    return dp


async def run() -> None:
    config = load_config()
    app = App(config, Storage(config.database_url), Content(config.content_dir))
    await app.db.create()
    bot = Bot(config.token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher(app)
    task = None
    try:
        me = await bot.get_me()
        await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in (
            ("today", "Тренировка сегодня"), ("week", "Моя неделя"), ("calendar", "Календарь"), ("progress", "Мой прогресс"),
            ("info", "Полезная информация"), ("settings", "Напоминания и настройки"), ("menu", "Главное меню"))])
        log.info("Бот @%s запущен, часовой пояс %s", me.username, config.tz)
        task = asyncio.create_task(reminders.loop(bot, app))
        await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
    finally:
        if task:
            task.cancel()
        await bot.session.close()
        await app.db.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    try:
        asyncio.run(run())
    except (ConfigError, ContentError) as e:
        sys.exit(f"Бот не запущен. {e}")
    except (TelegramUnauthorizedError, TokenValidationError):
        sys.exit("Бот не запущен. Telegram не принял токен: проверь BOT_TOKEN в файле .env.")
    except TelegramNetworkError as e:
        sys.exit(f"Нет связи с Telegram. Проверь, что с этого компьютера доступен api.telegram.org. ({e.message})")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
