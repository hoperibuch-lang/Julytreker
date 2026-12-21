"""Напоминания: раз в 20 секунд проверяем, кому пора."""
import asyncio
import logging
from datetime import datetime
from html import escape

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError

from .program import PLANNED
from .ui import App, DayCB, Screen, btn

log = logging.getLogger(__name__)
LATE_MINUTES = 180      # если сервер был выключен дольше, вчерашним напоминанием не беспокоим


async def tick(bot: Bot, app: App) -> int:
    now, sent = app.now(), 0
    today = now.date()
    for user in await app.db.reminder_users(today, now.strftime("%H:%M")):
        try:
            # отметка ставится до отправки: лучше пропустить одно напоминание, чем прислать два
            await app.db.set_user(user.id, reminded_on=today)
            due = datetime.strptime(user.reminder_time, "%H:%M")
            if now.hour * 60 + now.minute - due.hour * 60 - due.minute > LATE_MINUTES:
                continue
            p = await app.program(user.id)
            if p.upcoming or p.finished:
                continue
            day = p.day(today)
            if not day.is_workout or day.status != PLANNED:
                continue
            text = f"<b>{escape(day.title)}</b>\n{escape(day.duration)}. Занятие на сегодня, когда будет удобно."
            await app.send(bot, user.id, Screen(text, [[btn("Открыть тренировку", DayCB(act="open", day=today.toordinal()), "primary")]]))
            sent += 1
        except TelegramForbiddenError:
            await app.db.set_user(user.id, reminder_on=False)      # бота заблокировали
        except TelegramAPIError as e:
            log.warning("Напоминание %s не отправлено: %s", user.id, e)
    return sent


async def loop(bot: Bot, app: App) -> None:
    while True:
        try:
            await tick(bot, app)
        except Exception:
            log.exception("Ошибка в напоминаниях")
        await asyncio.sleep(20)
