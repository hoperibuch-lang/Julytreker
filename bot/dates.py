"""Русские даты и склонения."""
from datetime import date

DAYS = ("Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье")
DAYS_SHORT = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня",
          "июля", "августа", "сентября", "октября", "ноября", "декабря")
MONTHS_SHORT = ("янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек")


def day_month(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]}"


def day_month_short(d: date) -> str:
    return f"{d.day} {MONTHS_SHORT[d.month - 1]}"


def period(a: date, b: date) -> str:
    return f"{a.day}–{day_month(b)}" if a.month == b.month else f"{day_month(a)} – {day_month(b)}"


def plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many
