import asyncio
import json
import sqlite3
import zipfile
from datetime import date

import pytest
from aiogram.types import PhotoSize

from bot import reminders
from bot.backup import make_backup
from bot.content import Content, ContentError
from bot.ui import B_CAL, B_HOME, B_INFO, B_PROG, B_SET, B_TODAY, B_WEEK

from .conftest import ADMIN, UID

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def no_errors(caplog):
    yield
    assert not [r for r in caplog.records if r.levelname == "ERROR"], caplog.text


async def stats(e, uid=UID):
    return (await e.app.program(uid)).stats()


async def test_start_and_every_section(env):
    c = env.client()
    await c.say("/start")
    assert any("персональный фитнес-трекер" in (m.text or "") for m in env.tg.chat.values())
    assert "Открыть тренировку" in c.labels()
    for b in (B_WEEK, B_TODAY, B_CAL, B_PROG, B_INFO, B_SET):
        await c.say(b)
        assert "Главное меню" in c.labels(), b
        assert sum(1 for m in env.tg.chat.values() if m.reply_markup) == 1, "старый экран должен убираться"
    await c.tap("Главное меню")
    assert c.screen.photo


async def test_full_workout_and_mark(env):
    c = env.client()
    await c.say("/start")
    await c.tap("Открыть тренировку")
    await c.tap("Начать")
    seen = [c.body]
    while "Следующее упражнение →" in c.labels():
        await c.tap("Следующее")
        seen.append(c.body)
    assert len(set(seen)) == 6 and all("Техника" in s and "Важно" in s for s in seen)
    await c.tap("✓ Отметить")
    assert env.tg.toast.startswith("Отлично")
    assert "Изменить статус" in c.labels()
    assert (await stats(env)).strength == 1


async def test_resume(env):
    c = env.client()
    await c.say("/start")
    await c.tap("Открыть")
    await c.tap("Начать")
    await c.tap("Следующее")
    await c.tap("Следующее")
    await env.restart()
    c = env.client()
    await c.say(B_TODAY)
    await c.tap("Продолжить с упражнения 3")
    assert "3 из 6" in c.body


async def test_repeated_and_parallel_taps(env):
    c = env.client()
    await c.say("/start")
    await c.say(B_WEEK)
    data = next(b.callback_data for b in c.buttons() if b.text == "Ср · Отметить")
    await asyncio.gather(*(c.data(data, c.screen) for _ in range(8)))
    assert (await stats(env)).done == 1
    assert env.tg.toast == "Уже отмечено"


async def test_marks_survive_restart_and_media_cached(env):
    c = env.client()
    await c.say("/start")
    await c.say(B_TODAY)
    await c.tap("✓ Отметить")
    await c.tap("1")
    n = env.tg.uploads
    await env.restart()
    c = env.client()
    assert (await stats(env)).done == 1
    await c.say(B_TODAY)
    await c.tap("1")
    assert env.tg.uploads == n + 1      # загружен только экран тренировки, фото взято по file_id


async def test_broken_file_id_reuploads(env):
    c = env.client()
    await c.say("/start")
    await c.say(B_TODAY)
    await c.tap("1")
    env.tg.bad_files.add(c.screen.photo[-1].file_id)
    await c.tap("Следующее")
    await c.tap("← Предыдущее")
    assert "1 из 6" in c.body


async def test_missed_later_and_change_status(env):
    c = env.client()
    await c.say("/start")
    env.goto(2026, 12, 29)
    s = await stats(env)
    assert (s.done, s.missed) == (0, 4)      # ср, пт, сб и понедельник; дни до старта не считаются
    p = await env.app.program(UID)
    assert p.week == 2 and not p.run.start > date(2026, 12, 21)
    await c.say(B_CAL)
    await c.tap("← Неделя 1")
    await c.tap("–25")
    assert "пропущено" in c.body
    await c.tap("✓ Отметить")
    assert "выполнено" in c.body
    await c.tap("Снять")
    assert "пропущено" in c.body
    await c.tap("← Календарь")
    await c.tap("24")
    assert "Отдых" in c.body


async def test_future_week_cannot_be_marked(env):
    c = env.client()
    await c.say("/start")
    await c.say(B_CAL)
    await c.tap("Неделя 2")
    await c.tap("28")
    assert not any("Отметить" in x for x in c.labels())
    await c.data(f"d:done:{date(2026, 12, 28).toordinal()}:c:info")
    assert "начнётся" in env.tg.toast and (await stats(env)).done == 0


async def test_all_calendar_dates_open(env):
    c = env.client()
    await c.say("/start")
    await c.say(B_CAL)
    for n in range(1, 13):
        days = [b.callback_data for b in c.buttons()][:7]
        for d in days:
            await c.data(d)
            await c.tap("← Календарь")
            assert f"Неделя {n}<" in c.body
        if n < 12:
            await c.tap(f"Неделя {n + 1}")


async def test_all_exercises_have_own_picture(env):
    c = env.app.content
    ex = [e for w in c.workouts for e in w["exercises"]]
    assert len(ex) == 26
    assert len({c.image(e).read_bytes() for e in ex}) == 26


async def test_next_monday_and_restart_keep_history(env):
    c = env.client()
    await c.say("/start")
    await c.tap("Начать со следующего")
    assert (await env.app.program(UID)).start == date(2026, 12, 28)
    assert "28 декабря" in c.body
    env.goto(2026, 12, 28)
    await c.say(B_HOME)
    await c.tap("✓ Отметить")
    await c.say(B_SET)
    await c.tap("Начать программу заново")
    await c.tap("С этой недели")
    assert (await stats(env)).done == 0
    await c.say(B_PROG)
    assert "За все программы: 1 занятие" in c.body
    await c.tap("История")
    assert "Ягодицы" in c.body


async def test_finish(env):
    c = env.client()
    await c.say("/start")
    env.goto(2027, 3, 15)
    await c.say(B_HOME)
    assert "позади" in c.body and "Начать заново" in c.labels()
    for b in (B_WEEK, B_TODAY, B_CAL, B_PROG):
        await c.say(b)


async def test_measurements(env):
    c = env.client()
    await c.say("/start")
    await c.say(B_PROG)
    await c.tap("Замеры")
    await c.tap("Вес")
    await c.say("много")
    await c.say("999")
    assert await env.app.db.measurements(UID) == {}
    await c.say("62,5 кг")
    await c.tap("Записать")
    await c.say("62.3")      # в тот же день значение заменяется
    env.goto(2027, 1, 5)
    await c.tap("Записать")
    await c.say("62")
    assert [v for _, v in (await env.app.db.measurements(UID))["weight"]] == [62.3, 62.0]
    await c.tap("Удалить")
    await c.tap("Удалить")
    assert await env.app.db.measurements(UID) == {}


async def test_reminders(env):
    c = env.client()
    await c.say("/start")
    await c.say(B_SET)
    await c.tap("Включить")
    await c.tap("Изменить время")
    await c.say("25:00")
    await c.say("18:30")
    assert "в 18:30" in c.body
    env.goto(2026, 12, 23, 18, 29)
    assert await reminders.tick(env.bot, env.app) == 0
    env.goto(2026, 12, 23, 18, 30)
    assert await reminders.tick(env.bot, env.app) == 1
    assert await reminders.tick(env.bot, env.app) == 0      # второй раз не приходит
    await c.tap("Открыть")      # текст превращается в экран тренировки
    assert c.screen.photo
    env.goto(2026, 12, 24, 18, 30)
    assert await reminders.tick(env.bot, env.app) == 0      # отдых
    env.goto(2026, 12, 25, 10)
    await c.say(B_TODAY)
    await c.tap("✓")
    env.goto(2026, 12, 25, 18, 30)
    assert await reminders.tick(env.bot, env.app) == 0      # уже выполнено
    env.goto(2026, 12, 26, 9)
    await c.say(B_SET)
    await c.tap("Изменить")
    await c.tap("08:00")
    assert await reminders.tick(env.bot, env.app) == 0      # время уже прошло
    await c.tap("Выключить")
    env.goto(2026, 12, 28, 8, 1)
    assert await reminders.tick(env.bot, env.app) == 0


async def test_admin_edits(env):
    a = env.client(ADMIN)
    await a.say("/admin")
    await a.tap("Тренировки")
    await a.tap("Ягодицы")
    await a.tap("1.")
    await a.tap("Название")
    await a.say("Мостик <новый> & лучший")
    assert "&lt;новый&gt;" in a.body
    await a.tap("Подходы")
    await a.say("три")
    await a.say("4")
    await a.tap("Повторения")
    await a.say("20 повторений")
    assert "4 подхода × 20 повторений" in a.body
    await a.tap("Заменить фото")
    await a.say("не фото")
    await a.say(photo=[PhotoSize(file_id="new", file_unique_id="new", width=9, height=9)])
    e = Content(env.app.content.dir).workouts[0]["exercises"][0]      # записано в файл
    assert e["image"].startswith("glute_bridge_band_") and e["sets"] == 4

    await a.say("/admin")
    await a.tap("Расписание")
    await a.tap("Четверг")
    await a.tap("Мягкая")
    env.goto(2026, 12, 24)
    p = await env.app.program(ADMIN)
    assert p.day(date(2026, 12, 24)).workout_id == "stretching"

    await a.say("/admin")
    await a.tap("Информационные")
    await a.tap("Добавить")
    await a.say("Вода")
    await a.say("Пей по жажде.")
    assert len(env.app.content.articles) == 11
    await a.tap("Удалить")
    await a.tap("Удалить")
    assert len(env.app.content.articles) == 10
    await a.tap("← Редактор")
    await a.tap("Перечитать")
    await a.tap("Скачать")


async def test_admin_closed_for_others(env):
    c = env.client()
    await c.say("/start")
    await c.say("/admin")
    assert any(str(UID) in (m.text or "") for m in env.tg.chat.values())
    await c.data("a:ss:0:-1:")
    assert "администратор" in env.tg.toast and env.app.content.schedule[0]["workout"]


async def test_done_history_not_rewritten_by_schedule_change(env):
    c = env.client()
    await c.say("/start")
    await c.say(B_TODAY)
    await c.tap("✓")
    env.app.content.update("schedule", lambda d: d["days"].__setitem__(2, {"workout": None, "title": "Отдых"}))
    p = await env.app.program(UID)
    assert p.day(date(2026, 12, 23)).title == "Спина, руки, плечи, пресс" and p.stats().done == 1


async def test_articles(env):
    c = env.client()
    await c.say("/start")
    await c.say(B_INFO)
    await c.tap("Как правильно выполнять")
    n = 1
    while "Следующая карточка →" in c.labels():
        await c.tap("Следующая")
        n += 1
    assert n == 10


async def test_strange_input(env):
    c = env.client()
    await c.say("привет")
    await c.say("/start")
    for d in ("zzz", "d:done:1:h:open", "e:1:0:h", "c:99", "i:nope", "m:view:weight", "m:view:nope", "h:-5", "s:at:9999", "a:w:99:0:"):
        await c.data(d)
        assert c.screen


async def test_bad_json_keeps_old_content(env):
    path = env.app.content.dir / "schedule.json"
    data = json.loads(path.read_text("utf-8"))
    data["days"].pop()
    path.write_text(json.dumps(data), "utf-8")
    with pytest.raises(ContentError):
        env.app.content.reload()
    assert len(env.app.content.schedule) == 7


async def test_backup(env, tmp_path):
    c = env.client()
    await c.say("/start")
    await c.say(B_TODAY)
    await c.tap("✓")
    z = make_backup(tmp_path / "b", env.app.config.database_url, env.app.content.dir)
    with zipfile.ZipFile(z) as f:
        f.extractall(tmp_path / "r")
    db = sqlite3.connect(tmp_path / "r/data/fitness.db")
    assert db.execute("select count(*) from workout_logs").fetchone()[0] == 1
    assert (tmp_path / "r/content/images/plank.jpg").is_file()
