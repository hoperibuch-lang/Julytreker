"""Содержимое экранов: текст, картинка, кнопки."""
import asyncio
from datetime import date
from html import escape

from . import render
from .dates import DAYS_SHORT, day_month, period, plural
from .program import DONE, MISSED, PLANNED, STATUS, Day, Program, monday
from .ui import HOME_BTN, App, CalCB, DayCB, ExCB, HistCB, InfoCB, MeasCB, Nav, Screen, SetCB, btn

# ключ: (название, единица, минимум, максимум, как измерять)
METRICS = {
    "weight": ("Вес", "кг", 25, 350, "Лучше утром, до завтрака."),
    "waist": ("Талия", "см", 30, 250, "Самое узкое место, на спокойном выдохе."),
    "belly": ("Живот", "см", 30, 250, "На уровне пупка, живот расслаблен."),
    "hips": ("Бёдра", "см", 40, 250, "Самое широкое место ягодиц, ноги вместе."),
    "thigh": ("Бедро", "см", 20, 150, "Самая широкая часть одной ноги, всегда одной и той же."),
}
HISTORY_PAGE = 15


async def draw(fn, *args) -> bytes:
    return await asyncio.to_thread(fn, *args)


def back(src: str, p: Program, day: Day):
    if src == "w":
        return btn("← Моя неделя", Nav(to="week"))
    if src == "c":
        return btn("← Календарь", CalCB(week=day.week))
    return None


def mark_btn(day: Day, src: str, view: str):
    return btn("✓ Отметить выполненной", DayCB(act="done", day=day.date.toordinal(), src=src, view=view), "success")


async def home(app: App, p: Program) -> Screen:
    rows, text = [], ""
    if p.finished:
        text = escape(app.content.text("finished"))
        rows.append([btn("Начать заново", SetCB(act="restart"), "primary")])
    elif p.upcoming:
        text = f"Программа начнётся {day_month(p.start)}. Пока можно посмотреть упражнения."
        rows.append([btn("Посмотреть первую тренировку", DayCB(act="open", day=p.next_workout().date.toordinal()))]
                    if p.next_workout() else [])
    else:
        day = p.day(p.today)
        if day.is_workout:
            rows.append([btn("Открыть тренировку", DayCB(act="open", day=day.date.toordinal()), "primary")])
            if day.status != DONE:
                rows.append([mark_btn(day, "h", "home")])
            else:
                text = "Занятие на сегодня выполнено."
        else:
            text = escape(app.content.text("rest"))
            if n := p.next_workout():
                text += f"\n\nДальше: {n.weekday.lower()}, {escape(n.title)}."
        if not p.logs and p.week == 1 and p.today.weekday() > 0:
            text += "\n\nПрограмма идёт по неделям с понедельника. Можно начать сейчас или со следующей недели."
            rows.append([btn("Начать со следующего понедельника", SetCB(act="start", val="next"))])
    rows.append([btn("Моя неделя", Nav(to="week"))])
    return Screen(text.strip(), [r for r in rows if r], await draw(render.home, p))


async def week(app: App, p: Program) -> Screen:
    rows = []
    for x in p.week_days(p.week):
        if not x.is_workout:
            continue
        o, name = x.date.toordinal(), DAYS_SHORT[x.date.weekday()]
        row = [btn(f"{name} · Открыть", DayCB(act="open", day=o, src="w"))]
        if x.status == DONE:
            row.append(btn(f"{name} · Выполнено ✓", DayCB(act="info", day=o, src="w"), "success"))
        elif p.can_mark(x.date):
            row.append(btn(f"{name} · Отметить", DayCB(act="done", day=o, src="w", view="week")))
        rows.append(row)
    rows.append([HOME_BTN])
    return Screen("", rows, await draw(render.week, p))


def resume_index(user, day: Day, total: int) -> int:
    if user and user.last_day == day.date and day.status != DONE and 0 < user.last_exercise < total:
        return user.last_exercise
    return 0


async def workout(app: App, p: Program, d: date, src: str, user=None) -> Screen:
    day = p.day(d)
    w = app.content.workout(day.workout_id)
    if not w:       # отдых или тренировку удалили из контента
        return await day_info(app, p, d, src)
    ex, o = w["exercises"], d.toordinal()
    i = resume_index(user, day, len(ex))
    rows = [[btn(f"Продолжить с упражнения {i + 1}" if i else "Начать", ExCB(day=o, i=i, src=src), "primary")]]
    nums = [btn(str(n + 1), ExCB(day=o, i=n, src=src)) for n in range(len(ex))]
    per = 5 if len(nums) > 6 else 6
    rows += [nums[k:k + per] for k in range(0, len(nums), per)]
    if day.status == DONE:
        rows.append([btn("Изменить статус", DayCB(act="info", day=o, src=src))])
    elif p.can_mark(d):
        rows.append([mark_btn(day, src, "open")])
    rows.append([b for b in (back(src, p, day), HOME_BTN) if b])
    images = [app.content.image(e) for e in ex]
    return Screen(escape(w.get("note") or ""), rows, await draw(render.workout, w, day, images))


async def exercise(app: App, p: Program, d: date, i: int, src: str) -> Screen:
    day = p.day(d)
    w = app.content.workout(day.workout_id)
    if not w:
        return await day_info(app, p, d, src)
    i = min(max(i, 0), len(w["exercises"]) - 1)
    e, n, o = w["exercises"][i], len(w["exercises"]), d.toordinal()
    text = exercise_text(e, f"{i + 1} из {n}")
    rows = []
    if i + 1 < n:
        rows.append([btn("Следующее упражнение →", ExCB(day=o, i=i + 1, src=src), "primary")])
    elif day.status != DONE and p.can_mark(d):
        rows.append([mark_btn(day, src, "open")])
    if i:
        rows.append([btn("← Предыдущее", ExCB(day=o, i=i - 1, src=src))])
    rows.append([btn("Назад к тренировке", DayCB(act="open", day=o, src=src)), HOME_BTN])
    return Screen(text, rows, app.content.image(e))


def exercise_text(e: dict, place: str = "") -> str:
    parts = [f"<b>{escape(e['name'])}</b>", escape(render.volume(e)) + (f"  ·  {place}" if place else ""),
             "", f"<b>Техника</b>\n{escape(e['technique'])}"]
    if e.get("tips"):
        parts += ["", f"<b>Важно</b>\n{escape(e['tips'])}"]
    return "\n".join(parts)


async def day_info(app: App, p: Program, d: date, src: str) -> Screen:
    day, o = p.day(d), d.toordinal()
    text = f"<b>{day.weekday}, {day_month(d)}</b>\nНеделя {day.week} из {p.weeks}\n\n{escape(day.title)}"
    if not day.is_workout:
        rows = [[b for b in (back(src, p, day), HOME_BTN) if b]]
        return Screen(text, rows)
    text += f"\n{escape(day.duration)}\n\nСтатус: <b>{STATUS[day.status].lower()}</b>"
    rows = []
    if app.content.workout(day.workout_id):
        rows.append([btn("Открыть тренировку", DayCB(act="open", day=o, src=src), "primary")])
    if p.can_mark(d):
        if day.status != DONE:
            rows.append([mark_btn(day, src, "info")])
        if day.status in (DONE, PLANNED):
            rows.append([btn("Отметить пропущенной", DayCB(act="missed", day=o, src=src, view="info"))])
        if day.status == DONE or (day.status == MISSED and d >= p.today):
            rows.append([btn("Снять отметку", DayCB(act="clear", day=o, src=src, view="info"))])
        if day.status == MISSED:
            text += "\n\nНичего страшного: программа продолжается, прогресс сохранён."
    elif day.status == PLANNED:
        text += "\n\nОтметить можно будет, когда начнётся эта неделя."
    rows.append([b for b in (back(src, p, day), HOME_BTN) if b])
    return Screen(text, rows)


async def calendar(app: App, p: Program, n: int) -> Screen:
    n = min(max(n, 1), p.weeks)
    days = p.week_days(n)
    marks = {DONE: "✓", MISSED: "–"}
    rows = [[btn(f"{marks.get(x.status, '')}{x.date.day}", DayCB(act="info", day=x.date.toordinal(), src="c"),
                 "success" if x.status == DONE else None) for x in days]]
    nav = []
    if n > 1:
        nav.append(btn(f"← Неделя {n - 1}", CalCB(week=n - 1)))
    if n < p.weeks:
        nav.append(btn(f"Неделя {n + 1} →", CalCB(week=n + 1)))
    rows += [nav, [HOME_BTN]] if nav else [[HOME_BTN]]
    text = f"<b>Неделя {n}</b>, {period(days[0].date, days[-1].date)}\nНажми на дату, чтобы открыть занятие."
    return Screen(text, rows, await draw(render.calendar, p, n))


async def progress(app: App, p: Program, all_time: int) -> Screen:
    done = p.stats().done
    text = f"За все программы: {all_time} {plural(all_time, 'занятие', 'занятия', 'занятий')}." if all_time > done else ""
    rows = [[btn("История занятий", HistCB(page=0)), btn("Замеры тела", Nav(to="measures"))], [HOME_BTN]]
    return Screen(text, rows, await draw(render.progress, p))


async def history(app: App, uid: int, page: int) -> Screen:
    logs, total = await app.db.history(uid, page * HISTORY_PAGE, HISTORY_PAGE)
    lines, week = ["<b>История занятий</b>"], None
    for x in logs:
        if monday(x.day) != week:
            week = monday(x.day)
            lines.append(f"\n<b>{period(week, date.fromordinal(week.toordinal() + 6))} {week.year}</b>")
        lines.append(f"{DAYS_SHORT[x.day.weekday()]}, {x.day.day} · {escape(x.title)}")
    if not logs:
        lines.append("\nЗдесь появятся выполненные занятия.")
    nav = []
    if page:
        nav.append(btn("← Новее", HistCB(page=page - 1)))
    if (page + 1) * HISTORY_PAGE < total:
        nav.append(btn("Раньше →", HistCB(page=page + 1)))
    return Screen("\n".join(lines), [r for r in (nav, [btn("← Мой прогресс", Nav(to="progress")), HOME_BTN]) if r])


async def measures(app: App, uid: int) -> Screen:
    data = await app.db.measurements(uid)
    b = [btn(m[0], MeasCB(act="view" if data.get(k) else "add", metric=k)) for k, m in METRICS.items()]
    rows = [b[:3], b[3:], [btn("← Мой прогресс", Nav(to="progress")), HOME_BTN]]
    return Screen("Выбери, что записать или посмотреть.", rows, await draw(render.measures, data, METRICS))


async def measure(app: App, uid: int, metric: str) -> Screen:
    pts = (await app.db.measurements(uid)).get(metric)
    if not pts:
        return await measures(app, uid)
    name, unit, *_ = METRICS[metric]
    rows = [[btn("Записать новое значение", MeasCB(act="add", metric=metric), "primary")],
            [btn("Удалить последнюю запись", MeasCB(act="drop", metric=metric))],
            [btn("← Замеры", Nav(to="measures")), HOME_BTN]]
    return Screen("", rows, await draw(render.measure_chart, name, unit, pts))


def measure_ask(metric: str) -> Screen:
    name, unit, *_, how = METRICS[metric]
    return Screen(f"<b>{name}</b>\nОтправь число ({unit}), например {'62,5' if metric == 'weight' else '70'}.\n\n{how}",
                  [[btn("Отмена", Nav(to="measures"))]])


def articles(app: App) -> Screen:
    rows = [[btn(a["title"], InfoCB(id=a["id"]))] for a in app.content.articles]
    return Screen("<b>Полезная информация</b>\nКоротко о технике, отдыхе и питании.", rows + [[HOME_BTN]])


def article(app: App, aid: str) -> Screen | None:
    items = app.content.articles
    i = next((n for n, a in enumerate(items) if a["id"] == aid), None)
    if i is None:
        return None
    rows = []
    if i + 1 < len(items):
        rows.append([btn("Следующая карточка →", InfoCB(id=items[i + 1]["id"]))])
    rows.append([btn("← Все темы", Nav(to="info")), HOME_BTN])
    return Screen(f"<b>{escape(items[i]['title'])}</b>\n\n{escape(items[i]['text'])}", rows)


def settings(user, p: Program, tz: str) -> Screen:
    state = f"включены, в {user.reminder_time}" if user.reminder_on else "выключены"
    text = (f"<b>Настройки</b>\n\nНапоминания: <b>{state}</b>\nПриходят только в дни занятий, если занятие ещё не отмечено. "
            f"Часовой пояс: {escape(tz)}.\n\nПрограмма: {day_month(p.start)} – {day_month(p.end)}")
    rows = [[btn("Выключить напоминания", SetCB(act="rem", val="off"))] if user.reminder_on
            else [btn("Включить напоминания", SetCB(act="rem", val="on"), "primary")],
            [btn("Изменить время", SetCB(act="time"))], [btn("Начать программу заново", SetCB(act="restart"))], [HOME_BTN]]
    return Screen(text, rows)


def reminder_times() -> Screen:
    # двоеточие в callback_data — разделитель, поэтому время без него
    t = [btn(f"{x[:2]}:{x[2:]}", SetCB(act="at", val=x)) for x in ("0700", "0800", "0900", "1200", "1700", "1800", "1900", "2000", "2100")]
    return Screen("<b>Время напоминания</b>\nВыбери или отправь своё, например 18:30.",
                  [t[:3], t[3:6], t[6:], [btn("← Настройки", Nav(to="settings"))]])


def restart(p: Program) -> Screen:
    rows = [[btn("С этой недели", SetCB(act="new", val="this"))], [btn("Со следующего понедельника", SetCB(act="new", val="next"))],
            [btn("Отмена", Nav(to="settings"))]]
    return Screen("<b>Начать программу заново?</b>\n\nОтсчёт пойдёт с первой недели. Прошлые занятия и замеры останутся в истории.", rows)
