"""Картинки-экраны: главная, неделя, тренировка, календарь, прогресс, замеры."""
import io
import threading
from datetime import date
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .config import ROOT
from .dates import DAYS_SHORT, MONTHS_SHORT, day_month, day_month_short, period, plural
from .program import BEFORE, DONE, MISSED, PLANNED, REST, STATUS, Day, Program

FONT = str(ROOT / "assets" / "fonts" / "Manrope.ttf")
W, PAD = 1080, 48
BG, CARD, LINE = "#F1F4EF", "#FFFFFF", "#E3E8E1"
TEXT, MUTED = "#2B3A36", "#66746F"
GREEN, GREEN_BG, GREEN_TX = "#7FB493", "#E3F0E7", "#2F6B49"
BEIGE_BG, BEIGE_TX = "#F4EFE4", "#756A52"
ORANGE, ORANGE_BG, ORANGE_TX = "#EFA15E", "#FCEBDA", "#9A5312"
GREY, GREY_BG, GREY_TX = "#C9D0D3", "#E9ECED", "#66727A"
BLUE = "#7E9DB0"
COLORS = {DONE: (GREEN_BG, GREEN_TX), PLANNED: (BEIGE_BG, BEIGE_TX), MISSED: (ORANGE_BG, ORANGE_TX),
          REST: (GREY_BG, GREY_TX), BEFORE: (GREY_BG, GREY_TX)}
_lock = threading.Lock()      # шрифты FreeType нельзя использовать из двух потоков сразу


@lru_cache(64)
def font(size: int, weight: int = 500):
    f = ImageFont.truetype(FONT, size)
    f.set_variation_by_axes([weight])
    return f


class Canvas:
    """Фигуры рисуются в двойном размере (гладкие края), текст — поверх в обычном."""

    def __init__(self, h: int):
        self.h = h
        self.big = Image.new("RGB", (W * 2, h * 2), BG)
        self.d = ImageDraw.Draw(self.big)
        self.later = []

    def rect(self, x, y, w, h, fill, r=28, outline=None, width=0):
        self.d.rounded_rectangle((x * 2, y * 2, (x + w) * 2 - 1, (y + h) * 2 - 1), min(r, w / 2, h / 2) * 2,
                                 fill=fill, outline=outline, width=width * 2)

    def circle(self, x, y, r, fill, outline=None, width=0):
        self.d.ellipse(((x - r) * 2, (y - r) * 2, (x + r) * 2, (y + r) * 2), fill=fill, outline=outline, width=width * 2)

    def line(self, pts, fill, width):
        self.d.line([(x * 2, y * 2) for x, y in pts], fill=fill, width=width * 2, joint="curve")
        for x, y in (pts[0], pts[-1]):
            self.circle(x, y, width / 2, fill)

    def check(self, x, y, s, fill=CARD, width=5):
        self.line([(x - s * .45, y + s * .02), (x - s * .12, y + s * .34), (x + s * .48, y - s * .34)], fill, width)

    def text(self, x, y, s, size=32, weight=500, fill=TEXT, anchor="lm", max_w=None, min_size=22):
        while max_w and font(size, weight).getlength(s) > max_w:
            if size > min_size:
                size -= 1
            else:
                s = s.rstrip("…")[:-1].rstrip() + "…"
        self.later.append(lambda d: d.text((x, y), s, font=font(size, weight), fill=fill, anchor=anchor))

    def image(self, im, x, y):
        self.later.append(lambda d: d._image.paste(im, (x, y), im.getchannel("A")))

    def pill(self, right, cy, status):
        bg, tx = COLORS[status]
        label = STATUS[status]
        w = round(font(27, 700).getlength(label)) + 44 + (34 if status == DONE else 0)
        self.rect(right - w, cy - 27, w, 54, bg, 27)
        if status == DONE:
            self.circle(right - w + 34, cy, 15, GREEN)
            self.check(right - w + 34, cy, 15, width=3)
        self.text(right - 22, cy, label, 27, 700, tx, "rm")
        return w

    def png(self) -> bytes:
        im = self.big.resize((W, self.h), Image.Resampling.BOX)
        d = ImageDraw.Draw(im)
        for f in self.later:
            f(d)
        out = io.BytesIO()
        im.save(out, "JPEG", quality=92, subsampling=0)
        return out.getvalue()


def locked(fn):
    def wrap(*a, **k):
        with _lock:
            return fn(*a, **k)
    return wrap


def lines(s: str, size: int, weight: int, width: int, limit: int = 2) -> list[str]:
    out, cur = [], ""
    for word in s.split():
        t = f"{cur} {word}".strip()
        if cur and font(size, weight).getlength(t) > width:
            out.append(cur)
            cur = word
        else:
            cur = t
    out.append(cur)
    if len(out) > limit:
        out = out[:limit]
        out[-1] += "…"
    return out


def week_label(p: Program) -> str:
    if p.upcoming:
        return f"Старт {day_month(p.start)}"
    if p.finished:
        return "Программа завершена"
    return f"Неделя {p.week} из {p.weeks}"


@locked
def home(p: Program) -> bytes:
    day = p.day(p.today) if p.contains(p.today) else None
    if p.finished:
        head, title, sub, status = "12 недель позади" if p.weeks == 12 else "Готово", "Программа завершена", "", None
    elif p.upcoming:
        first = p.next_workout()
        head, title, sub, status = "Скоро начинаем", first.title if first else "", f"{first.weekday}, {day_month(first.date)}" if first else "", None
    else:
        head = "Тренировка сегодня" if day.is_workout else "Сегодня"
        title, sub, status = day.title, day.duration, day.status
    rows = lines(title, 62, 800, W - 2 * PAD - 96)
    ch = (230 if sub else 150) + 74 * len(rows)
    c = Canvas(190 + ch + 250)
    c.text(PAD, 74, f"{p.day(p.today).weekday}, {day_month(p.today)}", 46, 800)
    c.text(PAD, 130, week_label(p), 32, 500, MUTED)
    y = 178
    c.rect(PAD, y, W - 2 * PAD, ch, GREEN_BG if status == DONE else CARD, 40)
    c.text(PAD + 48, y + 62, head, 30, 700, GREEN_TX)
    for i, s in enumerate(rows):
        c.text(PAD + 48, y + 128 + 74 * i, s, 62, 800, max_w=W - 2 * PAD - 96, min_size=40)
    by = y + ch - 66
    if sub:
        c.text(PAD + 48, by, sub, 34, 600, MUTED)
    if status and day.is_workout:
        c.pill(W - PAD - 48, by, status)
    # неделя одной строкой
    y += ch + 34
    n = p.week
    step = (W - 2 * PAD) / 7
    for i, x in enumerate(p.week_days(n)):
        cx = PAD + step * (i + .5)
        today = x.date == p.today
        c.text(cx, y + 18, DAYS_SHORT[i], 28, 800 if today else 500, TEXT if today else MUTED, "mm")
        dot(c, cx, y + 78, 34, x, today)
    s = p.stats()
    c.text(W / 2, y + 156, f"{'Эта неделя' if not (p.upcoming or p.finished) else f'Неделя {n}'}: {s.week_done} из {s.week_total}", 28, 600, MUTED, "mm")
    return c.png()


def dot(c: Canvas, x, y, r, day: Day, today=False):
    if today:
        c.circle(x, y, r + 8, None, TEXT, 3)
    if day.status == DONE:
        c.circle(x, y, r, GREEN)
        c.check(x, y, r, width=6)
    elif day.status == MISSED:
        c.circle(x, y, r, ORANGE_BG, ORANGE, 4)
    elif day.status == PLANNED:
        c.circle(x, y, r, CARD, "#D8CFBB", 4)
    else:
        c.circle(x, y, r * .3, GREY)


@locked
def week(p: Program) -> bytes:
    days = p.week_days(p.week)
    rh = 142
    c = Canvas(180 + rh * 7 + 36)
    c.text(PAD, 70, "Моя неделя", 52, 800)
    c.text(PAD, 128, f"{week_label(p)} · {period(days[0].date, days[-1].date)}", 31, 500, MUTED)
    s = p.stats()
    c.text(W - PAD, 70, f"{s.week_done} из {s.week_total}", 44, 800, GREEN_TX, "rm")
    c.text(W - PAD, 128, "выполнено", 28, 500, MUTED, "rm")
    for i, x in enumerate(days):
        y = 176 + i * rh
        today = x.date == p.today
        fill = GREEN_BG if x.status == DONE else CARD if x.is_workout else BG
        c.rect(PAD, y, W - 2 * PAD, rh - 14, fill, 28, TEXT if today else None if x.is_workout else LINE, 3 if today else 2)
        cy = y + (rh - 14) / 2
        c.text(PAD + 60, cy - 18, DAYS_SHORT[i], 36, 800, TEXT if x.is_workout else MUTED, "mm")
        c.text(PAD + 60, cy + 24, str(x.date.day), 27, 500, MUTED, "mm")
        right = W - PAD - 28
        if x.is_workout:
            pw = c.pill(right, cy, x.status)
            room = right - pw - 24 - (PAD + 124)
            t = lines(x.title, 33, 700, room)
            top = cy - 20 * len(t)
            for k, s_ in enumerate(t):
                c.text(PAD + 124, top + 40 * k, s_, 33, 700, max_w=room)
            c.text(PAD + 124, top + 40 * len(t), x.duration, 27, 500, MUTED)
        else:
            c.text(PAD + 124, cy, x.title, 32, 500, MUTED)
    return c.png()


@lru_cache(128)
def thumb(path: str, mtime: int, w: int, h: int):
    with Image.open(path) as im:
        im = ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), (w * 2, h * 2))
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), 36, fill=255)
    im.putalpha(mask)
    return im.resize((w, h), Image.Resampling.LANCZOS)


def volume(ex: dict, short=False) -> str:
    if not ex.get("sets"):
        return ex["reps"]
    n = ex["sets"]
    return f"{n} × {ex['reps']}" if short else f"{n} {plural(n, 'подход', 'подхода', 'подходов')} × {ex['reps']}"


@locked
def workout(w: dict, day: Day, images: list[Path | None]) -> bytes:
    rh = 156
    rows = lines(day.title, 50, 800, W - 2 * PAD)
    top = 40 + 62 * len(rows) + 72
    c = Canvas(top + rh * len(w["exercises"]) + 40)
    for i, s in enumerate(rows):
        c.text(PAD, 70 + 62 * i, s, 50, 800, max_w=W - 2 * PAD)
    y = 70 + 62 * len(rows)
    c.text(PAD, y, f"{day.weekday}, {day_month(day.date)} · {day.duration}", 30, 500, MUTED)
    c.pill(W - PAD, y, day.status)
    top += 8
    for i, (ex, img) in enumerate(zip(w["exercises"], images)):
        y = top + i * rh
        c.rect(PAD, y, W - 2 * PAD, rh - 14, CARD, 28)
        cy = y + (rh - 14) / 2
        if img:
            c.image(thumb(str(img), img.stat().st_mtime_ns, 165, 124), PAD + 10, y + 9)
        x = PAD + 200
        c.circle(x + 24, cy, 24, GREEN_BG)
        c.text(x + 24, cy, str(i + 1), 26, 800, GREEN_TX, "mm")
        room = W - PAD - 28 - (x + 68)
        t = lines(ex["name"], 32, 700, room)
        y0 = cy - 20 * len(t)
        for k, s in enumerate(t):
            c.text(x + 68, y0 + 40 * k, s, 32, 700, max_w=room)
        c.text(x + 68, y0 + 40 * len(t), volume(ex, True), 27, 500, MUTED, max_w=room)
    return c.png()


@locked
def calendar(p: Program, selected: int) -> bytes:
    rh, left = 88, 120
    c = Canvas(262 + rh * p.weeks + 100)
    s = p.stats()
    c.text(PAD, 70, "Календарь", 52, 800)
    c.text(PAD, 128, f"{day_month(p.start)} – {day_month(p.end)}", 31, 500, MUTED)
    if s.regularity is not None:
        c.text(W - PAD, 70, f"{s.regularity}%", 44, 800, GREEN_TX, "rm")
        c.text(W - PAD, 128, "регулярность", 28, 500, MUTED, "rm")
    cw = (W - left - PAD) / 7
    for i, name in enumerate(DAYS_SHORT):
        c.text(left + cw * (i + .5), 196, name, 27, 600, MUTED, "mm")
    fills = {DONE: (GREEN, "#17402A"), PLANNED: (BEIGE_BG, BEIGE_TX), MISSED: (ORANGE, "#4A2606"),
             REST: (GREY_BG, GREY_TX), BEFORE: (BG, "#8A969B")}
    for n in range(1, p.weeks + 1):
        y = 226 + (n - 1) * rh
        if n == selected:
            c.rect(PAD - 24, y - 2, W - 2 * PAD + 48, rh, CARD, 24)
        c.text(PAD + 30, y + rh / 2 - 2, str(n), 28, 800 if n == p.week else 500, TEXT if n == p.week else MUTED, "mm")
        for i, x in enumerate(p.week_days(n)):
            bg, tx = fills[x.status]
            cx = left + cw * i + 7
            c.rect(cx, y + 6, cw - 14, rh - 16, bg, 18, TEXT if x.date == p.today else None, 4)
            label = str(x.date.day)
            if x.date.day == 1 or (n == 1 and i == 0):
                label = f"{x.date.day} {MONTHS_SHORT[x.date.month - 1]}"
            c.text(cx + (cw - 14) / 2, y + rh / 2 - 2, label, 29, 700, tx, "mm")
    y = 226 + rh * p.weeks + 56
    x = PAD
    for st, col in ((DONE, GREEN), (PLANNED, "#E4DAC3"), (MISSED, ORANGE), (REST, GREY)):
        c.circle(x + 13, y, 13, col)
        c.text(x + 38, y, STATUS[st], 28, 500, MUTED)
        x += 38 + font(28, 500).getlength(STATUS[st]) + 40
    return c.png()


@locked
def progress(p: Program) -> bytes:
    s = p.stats()
    c = Canvas(1130)
    c.text(PAD, 70, "Мой прогресс", 52, 800)
    c.text(PAD, 128, week_label(p), 31, 500, MUTED)
    gap = 24
    tw = (W - 2 * PAD - gap) / 2
    tiles = [("Всего выполнено", str(s.done)), ("Эта неделя" if not p.finished else "Последняя неделя", f"{s.week_done} из {s.week_total}"),
             ("Силовые", str(s.strength)), ("Растяжка", str(s.stretch))]
    for i, (label, val) in enumerate(tiles):
        x, y = PAD + (tw + gap) * (i % 2), 178 + (i // 2) * 204
        c.rect(x, y, tw, 180, CARD if i else GREEN_BG, 32)
        c.text(x + 36, y + 50, label, 30, 500, MUTED if i else GREEN_TX)
        c.text(x + 36, y + 118, val, 64, 800, TEXT)
    y = 178 + 408
    c.rect(PAD, y, W - 2 * PAD, 500, CARD, 32)
    c.text(PAD + 36, y + 52, "Занятия по неделям", 32, 700)
    if s.regularity is not None:
        c.text(W - PAD - 36, y + 52, f"регулярность {s.regularity}%", 28, 500, MUTED, "rm")
    top, base = y + 130, y + 430
    mx = max(max(t for _, t in s.by_week), 1)
    step = (W - 2 * PAD - 72) / p.weeks
    bw = min(step * .62, 48)
    for n, (done, total) in enumerate(s.by_week, 1):
        cx = PAD + 36 + step * (n - .5)
        full = (base - top) * total / mx
        if total:
            c.rect(cx - bw / 2, base - full, bw, full, "#EEF1EC", 12)
        if done:
            h = (base - top) * done / mx
            c.rect(cx - bw / 2, base - h, bw, h, GREEN, 12)
            c.text(cx, base - h - 22, str(done), 26, 700, GREEN_TX, "mm")
        cur = n == p.week and not p.finished
        c.text(cx, base + 34, str(n), 27, 800 if cur else 500, TEXT if cur else MUTED, "mm")
    return c.png()


def num(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def signed(v: float) -> str:
    return "без изменений" if abs(v) < .05 else ("+" if v > 0 else "−") + num(abs(v))


def _plot(c: Canvas, x, y, w, h, pts: list[tuple[date, float]], width, r, pad_share=.15):
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    span = max(hi - lo, 2.0)      # мелкие колебания не должны выглядеть резкими
    mid = (hi + lo) / 2
    lo, hi = mid - span * (.5 + pad_share), mid + span * (.5 + pad_share)
    d0, dd = pts[0][0], max((pts[-1][0] - pts[0][0]).days, 1)
    xy = [(x + w * ((d - d0).days / dd if len(pts) > 1 else .5), y + h * (1 - (v - lo) / (hi - lo))) for d, v in pts]
    if len(xy) > 1:
        c.line(xy, BLUE, width)
    return xy, lo, hi


@locked
def measures(data: dict, metrics: dict) -> bytes:
    rh = 164
    c = Canvas(180 + rh * len(metrics) + 30)
    c.text(PAD, 70, "Замеры тела", 52, 800)
    c.text(PAD, 128, "Записывай, когда удобно", 31, 500, MUTED)
    for i, (key, (name, unit, *_)) in enumerate(metrics.items()):
        y = 176 + i * rh
        c.rect(PAD, y, W - 2 * PAD, rh - 16, CARD, 28)
        c.text(PAD + 36, y + 46, name, 31, 600, MUTED)
        pts = data.get(key)
        if not pts:
            c.text(PAD + 36, y + 100, "Пока нет записей", 30, 500, MUTED)
            continue
        c.text(PAD + 36, y + 102, f"{num(pts[-1][1])} {unit}", 44, 800)
        if len(pts) > 1:
            c.text(PAD + 330, y + 46, f"с {day_month_short(pts[0][0])}", 26, 500, MUTED)
            c.text(PAD + 330, y + 102, signed(pts[-1][1] - pts[0][1]), 30, 600)
            xy, *_ = _plot(c, W - PAD - 340, y + 26, 290, rh - 70, pts, 5, 0)
            c.circle(*xy[-1], 10, BLUE)
    return c.png()


@locked
def measure_chart(name: str, unit: str, pts: list[tuple[date, float]]) -> bytes:
    c = Canvas(900)
    c.text(PAD, 70, name, 52, 800)
    c.text(W - PAD, 70, f"{num(pts[-1][1])} {unit}", 48, 800, TEXT, "rm")
    c.text(PAD, 128, day_month(pts[-1][0]), 31, 500, MUTED)
    if len(pts) > 1:
        c.text(W - PAD, 128, f"{signed(pts[-1][1] - pts[0][1])} с {day_month(pts[0][0])}", 31, 500, MUTED, "rm")
    c.rect(PAD, 178, W - 2 * PAD, 674, CARD, 32)
    x, y, w, h = PAD + 130, 230, W - 2 * PAD - 190, 510
    shown = pts[-40:]
    lo0, hi0 = min(v for _, v in shown), max(v for _, v in shown)
    for v in {lo0, hi0, (lo0 + hi0) / 2} if hi0 - lo0 >= 1 else {hi0}:
        span = max(hi0 - lo0, 2.0) * 1.3
        gy = y + h * (1 - (v - ((hi0 + lo0) / 2 - span / 2)) / span)
        c.line([(x - 10, gy), (x + w + 10, gy)], LINE, 2)
        c.text(x - 28, gy, num(v), 28, 500, MUTED, "rm")
    xy, *_ = _plot(c, x, y, w, h, shown, 7, 0)
    for px, py in xy:
        c.circle(px, py, 11 if len(xy) < 20 else 7, CARD, BLUE, 5)
    if len(shown) > 1:
        c.text(x, y + h + 62, day_month_short(shown[0][0]), 28, 500, MUTED, "lm")
        c.text(x + w, y + h + 62, day_month_short(shown[-1][0]), 28, 500, MUTED, "rm")
    else:
        c.text(x + w / 2, y + h + 62, "График появится после второй записи", 28, 500, MUTED, "mm")
    return c.png()
