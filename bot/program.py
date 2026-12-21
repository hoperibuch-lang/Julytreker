"""Логика программы: недели, дни, статусы, статистика. Без Telegram и базы."""
from dataclasses import dataclass
from datetime import date, timedelta

from .content import Content
from .dates import DAYS

DONE, PLANNED, MISSED, REST, BEFORE = "done", "planned", "missed", "rest", "before"
STATUS = {DONE: "Выполнено", PLANNED: "Запланировано", MISSED: "Пропущено", REST: "Отдых", BEFORE: "До старта"}


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


@dataclass(frozen=True)
class Day:
    date: date
    week: int
    title: str
    duration: str
    workout_id: str | None
    kind: str | None
    emoji: str
    status: str

    @property
    def is_workout(self) -> bool:
        return self.workout_id is not None

    @property
    def weekday(self) -> str:
        return DAYS[self.date.weekday()]


@dataclass(frozen=True)
class Stats:
    done: int
    strength: int
    stretch: int
    missed: int
    week_done: int
    week_total: int
    by_week: list[tuple[int, int]]      # (выполнено, всего) по неделям

    @property
    def regularity(self) -> int | None:
        past = self.done + self.missed
        return round(100 * self.done / past) if past else None


class Program:
    def __init__(self, run, logs, content: Content, today: date):
        self.run, self.content, self.today = run, content, today
        self.logs = {x.day: x for x in logs}
        self.start: date = run.start
        self.weeks = content.weeks
        self.end = self.start + timedelta(days=self.weeks * 7 - 1)

    @property
    def upcoming(self) -> bool:
        return self.today < self.start

    @property
    def finished(self) -> bool:
        return self.today > self.end

    @property
    def week(self) -> int:
        """Текущая неделя. Считается по календарю: пропуски её не сдвигают."""
        return min(max((self.today - self.start).days // 7 + 1, 1), self.weeks)

    def contains(self, d: date) -> bool:
        return self.start <= d <= self.end

    def day(self, d: date) -> Day:
        plan = self.content.schedule[d.weekday()]
        w = self.content.workout(plan["workout"])
        log = self.logs.get(d)
        week = (d - self.start).days // 7 + 1
        if log:
            now = self.content.workout(log.workout_id)
            return Day(d, week, log.title, log.duration, log.workout_id, log.kind,
                       (now or {}).get("emoji", ""), log.status)
        if not w:
            return Day(d, week, plan["title"], "", None, None, "🌿", REST)
        status = BEFORE if d < self.run.joined else MISSED if d < self.today else PLANNED
        return Day(d, week, plan["title"], plan.get("duration") or w["duration"], w["id"], w["kind"],
                   w.get("emoji", ""), status)

    def week_days(self, n: int) -> list[Day]:
        first = self.start + timedelta(days=7 * (n - 1))
        return [self.day(first + timedelta(days=i)) for i in range(7)]

    def can_mark(self, d: date) -> bool:
        """Отмечать можно прошлое и текущую неделю: занятие разрешено сделать раньше."""
        return (self.contains(d) and not self.upcoming and self.day(d).is_workout
                and d <= max(self.today, monday(self.today) + timedelta(days=6)))

    def next_workout(self) -> Day | None:
        d = max(self.today + timedelta(days=1), self.start)
        while d <= self.end:
            if (x := self.day(d)).is_workout:
                return x
            d += timedelta(days=1)
        return None

    def stats(self) -> Stats:
        weeks = [[x for x in self.week_days(n) if x.is_workout] for n in range(1, self.weeks + 1)]
        days = [x for w in weeks for x in w]
        done = [x for x in days if x.status == DONE]
        by_week = [(sum(x.status == DONE for x in w), sum(x.status != BEFORE for x in w)) for w in weeks]
        cur = by_week[self.week - 1]
        return Stats(len(done), sum(x.kind == "strength" for x in done), sum(x.kind == "stretch" for x in done),
                     sum(x.status == MISSED for x in days), *cur, by_week)
