"""Рисует иллюстрации упражнений (для работы бота не нужен).

Запуск: pip install cairocffi && python scripts/draw_exercises.py [id ...]
Единицы: рост фигуры = 1, пол = 0, ось Y вверх.
"""
import math
import sys
from pathlib import Path

import cairocffi as cairo
from PIL import Image

OUT = Path(__file__).resolve().parent.parent / "content" / "images"
W, H = 1280, 960

BG, PANEL, FLOOR = "#EEF2EC", "#FFFFFF", "#DCE4DA"
SKIN, SKIN_F = "#E9BC9C", "#D3A182"
TOP, TOP_F = "#86AE96", "#6F9780"
LEG, LEG_F = "#48645F", "#364E4A"
SHOE, SHOE_F = "#C8B596", "#AE9B7D"
HAIR, BAND, PROP, PROP_D, ACC = "#5A4337", "#DD8468", "#D9D2C3", "#BFB6A3", "#5E9377"

TORSO, NECK, HEAD_R = 0.285, 0.118, 0.062
UA, FA, TH, SH = 0.155, 0.14, 0.235, 0.235
ANK = 0.04


def rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


def P(a, deg, d):
    r = math.radians(deg)
    return (a[0] + d * math.cos(r), a[1] + d * math.sin(r))


def ang(a, b):
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


def mix(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def ik(a, t, l1, l2, bend):
    """Возвращает сустав и конец. bend=+1/-1 — в какую сторону сгиб."""
    d = math.dist(a, t)
    base = ang(a, t)
    if d >= l1 + l2 - 1e-6:
        return P(a, base, l1), P(a, base, l1 + l2)
    d = max(d, abs(l1 - l2) + 1e-6)
    c = (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d)
    j = P(a, base + bend * math.degrees(math.acos(max(-1, min(1, c)))), l1)
    return j, P(a, base, d)


class Panel:
    """Одна поза: область холста + система координат фигуры."""

    def __init__(self, ctx, box, scale, ox, ground, num=None, flip=False):
        self.c, self.box, self.s = ctx, box, scale
        x, y, w, h = box
        ctx.reset_clip()
        self.ox, self.gy, self.flip = x + w * ox, y + h * ground, flip
        self.rrect(x, y, w, h, 36, PANEL)
        ctx.save()
        self.path_rrect(x, y, w, h, 36)
        ctx.clip()
        ctx.set_source_rgb(*rgb(FLOOR))
        ctx.rectangle(x, self.gy, w, y + h - self.gy)
        self.floor_ok = True
        ctx.fill()
        ctx.restore()
        if num:
            self.badge(num)

    def __getattribute__(self, name):
        # всё, что рисует панель, обрезается по её границам
        if name in ("chain", "line", "rect", "arrow"):
            c, box = object.__getattribute__(self, "c"), object.__getattribute__(self, "box")
            c.reset_clip()
            object.__getattribute__(self, "path_rrect")(*box, 36)
            c.clip()
        return object.__getattribute__(self, name)

    def path_rrect(self, x, y, w, h, r):
        c = self.c
        c.new_sub_path()
        c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
        c.close_path()

    def rrect(self, x, y, w, h, r, col):
        self.path_rrect(x, y, w, h, r)
        self.c.set_source_rgb(*rgb(col))
        self.c.fill()

    def badge(self, n):
        x, y = self.box[0] + 58, self.box[1] + 58
        c = self.c
        c.set_source_rgb(*rgb("#E3EEE6"))
        c.arc(x, y, 30, 0, 7)
        c.fill()
        c.select_font_face("Inter", 0, 1)
        c.set_font_size(32)
        c.set_source_rgb(*rgb(ACC))
        e = c.text_extents(str(n))
        c.move_to(x - e[2] / 2 - e[0], y + 11)
        c.show_text(str(n))

    def px(self, p):
        return (self.ox + (-p[0] if self.flip else p[0]) * self.s, self.gy - p[1] * self.s)

    # --- примитивы
    def chain(self, pts, col):
        """Плавная форма через окружности: [(точка, радиус), ...]."""
        c = self.c
        c.set_source_rgb(*rgb(col))
        q = [(self.px(p), r * self.s) for p, r in pts]
        for (p, r) in q:
            c.new_path()
            c.arc(*p, r, 0, 7)
            c.fill()
        for (a, ra), (b, rb) in zip(q, q[1:]):
            d = math.dist(a, b)
            if d <= abs(ra - rb):
                continue
            th = math.atan2(b[1] - a[1], b[0] - a[0])
            al = math.acos((ra - rb) / d)
            c.new_path()
            c.move_to(a[0] + ra * math.cos(th + al), a[1] + ra * math.sin(th + al))
            c.line_to(b[0] + rb * math.cos(th + al), b[1] + rb * math.sin(th + al))
            c.line_to(b[0] + rb * math.cos(th - al), b[1] + rb * math.sin(th - al))
            c.line_to(a[0] + ra * math.cos(th - al), a[1] + ra * math.sin(th - al))
            c.close_path()
            c.fill()

    def line(self, pts, col, w, dash=None):
        c = self.c
        c.set_source_rgb(*rgb(col))
        c.set_line_width(w * self.s)
        c.set_line_cap(1)
        c.set_line_join(1)
        c.set_dash([v * self.s for v in dash] if dash else [])
        c.move_to(*self.px(pts[0]))
        for p in pts[1:]:
            c.line_to(*self.px(p))
        c.stroke()
        c.set_dash([])

    def rect(self, x, y, w, h, col, r=0.012):
        a, b = self.px((x, y + h)), self.px((x + w, y))
        self.rrect(min(a[0], b[0]), a[1], abs(b[0] - a[0]), b[1] - a[1], r * self.s, col)

    def arrow(self, pts, w=0.013):
        """Стрелка движения по кривой Безье (2–3 точки)."""
        if len(pts) == 2:
            pts = [pts[0], mix(pts[0], pts[1], .5), pts[1]]
        a, b, d = pts
        cur = [mix(mix(a, b, t / 24), mix(b, d, t / 24), t / 24) for t in range(25)]
        self.line(cur[:23], ACC, w)
        t = ang(cur[20], cur[24])
        tip = cur[24]
        self.c.set_source_rgb(*rgb(ACC))
        self.c.move_to(*self.px(P(tip, t, .012)))
        self.c.line_to(*self.px(P(tip, t + 145, .045)))
        self.c.line_to(*self.px(P(tip, t - 145, .045)))
        self.c.close_path()
        self.c.fill()

    # --- части тела
    def arm(self, s, e, h, far=False, palm=None):
        col, sl = (SKIN_F, TOP_F) if far else (SKIN, TOP)
        self.chain([(s, .032), (mix(s, e, .5), .029), (e, .023)], col)
        self.chain([(s, .036), (mix(s, e, .32), .034)], sl)
        self.chain([(e, .023), (mix(e, h, .3), .025), (h, .016)], col)
        t = palm if palm is not None else ang(e, h)
        self.chain([(h, .016), (P(h, t, .022), .019), (P(h, t, .045), .012)], col)

    def leg(self, hip, k, a, foot, far=False, down=None):
        """foot — угол носка; down — сторона подошвы (+1/-1 от направления носка)."""
        col, sh = (LEG_F, SHOE_F) if far else (LEG, SHOE)
        if foot is not None:
            dn = foot + (down if down else -1) * 90
            heel = P(P(a, foot + 180, .016), dn, .014)
            ball = P(P(a, foot, .07), dn, .021)
            toe = P(P(a, foot, .098), dn, .025)
            self.chain([(a, .021), (heel, .025), (ball, .018), (toe, .014)], sh)
            self.chain([(a, .021), (ball, .018)], sh)
        self.chain([(hip, .066), (mix(hip, k, .45), .054), (k, .038)], col)
        self.chain([(k, .038), (mix(k, a, .32), .040), (mix(k, a, .75), .026), (a, .021)], col)

    def torso(self, hip, sh, bow=0.0):
        """bow — выгиб спины перпендикулярно оси (0 — ровная)."""
        n = ang(hip, sh) + 90
        def at(t, extra=0):
            return P(mix(hip, sh, t), n, bow * 4 * t * (1 - t) + extra)
        self.chain([(at(0), .068), (at(.2), .062)], LEG)
        self.chain([(at(.24), .060), (at(.42), .053), (at(.62), .057), (at(.84), .060), (at(.98), .043)], TOP)

    def head(self, sh, a, look=None, front=False, bun=True):
        """a — направление шеи; look — куда смотрит лицо."""
        hc = P(sh, a, NECK)
        self.chain([(P(sh, a, .015), .030), (P(sh, a, .07), .026)], SKIN)
        look = a - 90 if look is None else look
        back = look + 180
        if front:
            self.chain([(P(hc, 90, .075), .030)], HAIR)
            self.chain([(P(hc, 90, .012), HEAD_R + .004)], HAIR)
            self.chain([(P(hc, 270, .008), .051), (P(hc, 270, .026), .043)], SKIN)
            return
        up = a
        if bun:
            self.chain([(P(P(hc, back, .062), up, .035), .029)], HAIR)
        self.chain([(P(P(hc, back, .008), up, .008), HEAD_R)], HAIR)
        f = P(P(hc, look, .017), up, -.010)
        self.chain([(f, .047), (P(P(hc, look, .022), up, -.036), .030)], SKIN)
        self.chain([(P(f, look, .046), .009)], SKIN)
        self.chain([(P(P(hc, back, .012), up, -.014), .011)], SKIN_F)

    def loop(self, k_from, k_to, t=.78, w=.030, half=.047):
        """Мини-резинка поперёк бедра."""
        c, d = mix(k_from, k_to, t), ang(k_from, k_to)
        self.line([P(c, d + 90, half - w / 2 + .006), P(c, d - 90, half - w / 2 + .006)], BAND, w)

    def band(self, *pts, w=.013):
        self.line(list(pts), BAND, w)

    def mat(self, x0, x1):
        self.rect(x0, -.018, x1 - x0, .02, "#B9CDBF", .008)


# ---------- раскладки
def canvas():
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    c = cairo.Context(s)
    c.set_source_rgb(*rgb(BG))
    c.paint()
    return s, c


M, G = 32, 24
def cols(c, scale=620, ox=(.5, .5), flip=(False, False), ground=.88):
    w = (W - 2 * M - G) / 2
    return [Panel(c, (M + i * (w + G), M, w, H - 2 * M), scale, ox[i], ground, i + 1, flip[i]) for i in (0, 1)]


def rows(c, scale=720, ox=(.5, .5), flip=(False, False), ground=.86):
    h = (H - 2 * M - G) / 2
    return [Panel(c, (M, M + i * (h + G), W - 2 * M, h), scale, ox[i], ground, i + 1, flip[i]) for i in (0, 1)]


def one(c, scale=1000, ox=.5, ground=.82, flip=False):
    return Panel(c, (M, M, W - 2 * M, H - 2 * M), scale, ox, ground, None, flip)


# ---------- типовые позы
def stand(p, hip=(0, .51), lean=90, feet=((.0, ANK), (.0, ANK)), hands=None, bends=(-1, -1),
          knee=(1, 1), foot=(0, 0), look=None, neck=None, before_arm=None, loop=False, mid=None):
    """Стоя, лицом вправо. feet/hands: (ближняя, дальняя)."""
    sh = P(hip, lean, TORSO)
    fk, fa = ik(hip, feet[1], TH, SH, knee[1])
    nk, na = ik(hip, feet[0], TH, SH, knee[0])
    fe, fh = ik(P(sh, lean, -.03), hands[1], UA, FA, bends[1])
    ne, nh = ik(P(sh, lean, -.03), hands[0], UA, FA, bends[0])
    p.arm(P(sh, lean, -.03), fe, fh, True)
    p.leg(hip, fk, fa, foot[1], True)
    if loop:
        p.loop(hip, fk)
    p.torso(hip, sh)
    p.head(sh, neck if neck is not None else lean, look)
    p.leg(hip, nk, na, foot[0])
    if loop:
        p.loop(hip, nk)
    if mid:
        mid()
    if before_arm:
        before_arm(nh, fh, na)
    p.arm(P(sh, lean, -.03), ne, nh)
    return dict(sh=sh, hip=hip, nk=nk, na=na, fk=fk, fa=fa, nh=nh, fh=fh, ne=ne)


def supine(p, hip, sx, ankle, loop=False, arrow=False, hand=None):
    """Мостик: голова слева, стопы справа."""
    p.mat(-.52, .52)
    y0 = .062
    a = math.degrees(math.asin(max(-1, min(1, (hip[1] - y0) / TORSO))))
    sh = P(hip, 180 + a, TORSO)
    fk, fa = ik(hip, (ankle + .015, ANK), TH, SH, 1)
    nk, na = ik(hip, (ankle, ANK), TH, SH, 1)
    p.leg(hip, fk, fa, 0, True)
    if loop:
        p.loop(hip, fk)
    p.torso(hip, sh)
    p.head(sh, 180 + min(a * .2, 6), 90)
    p.leg(hip, nk, na, 0)
    if loop:
        p.loop(hip, nk)
    s = P(sh, a, .03)
    e = (s[0] + .15, .035)
    p.arm((s[0], s[1] - .005), e, (e[0] + .14, .024), palm=0)
    return hip, nk


def quad(p, arm_far=None, leg_far=None, leg_near=None, bow=0, headang=-8, tilt=0, x=0):
    """На четвереньках, голова справа. Кисть под плечом, колено под тазом."""
    p.mat(-.55, .55)
    hip = (x - .14, .285)
    sh = P(hip, 8 + tilt, TORSO)
    s = P(sh, 184, .03)
    hand = (s[0] + .005, .022)
    if arm_far:
        p.arm(s, *arm_far(s), True)
    else:
        e, h = ik(s, (hand[0] + .03, .03), UA, FA, 1)
        p.arm(s, e, h, True, palm=0)
    if leg_far:
        k, a, f, d = leg_far(hip)
        p.leg(hip, k, a, f, True, d)
    else:
        k = (hip[0] + .025, .042)
        p.leg(hip, k, (k[0] - SH, .045), 200, True, 1)
    p.torso(hip, sh, bow)
    p.head(sh, headang, headang - 90)
    if leg_near:
        k, a, f, d = leg_near(hip)
        p.leg(hip, k, a, f, False, d)
    else:
        k = (hip[0], .042)
        p.leg(hip, k, (k[0] - SH, .045), 200, False, 1)
    e, h = ik(s, (hand[0], .026), UA, FA, 1)
    p.arm(s, e, h, palm=0)
    return hip, sh


def plank(p, sh, foot_x, hand=None, forearm=False):
    """Упор: голова справа, носки слева."""
    p.mat(-.62, .55)
    ank = (foot_x, .118)
    a = ang(ank, sh)
    hip = P(sh, a + 180, TORSO)
    k = mix(hip, ank, TH / (TH + SH))
    s = P(sh, a + 180, .03)
    def arm(far, dx):
        if forearm:
            e = (s[0] + .005 + dx, .030)
            p.arm(s, e, (e[0] + FA, .024), far, palm=0)
        else:
            e, h = ik(s, (hand + dx, .026), UA, FA, -1)
            p.arm(s, e, h, far, palm=0)
    arm(True, .03)
    p.leg(hip, (k[0] + .01, k[1]), (ank[0] + .02, ank[1]), -72, True, -1)
    p.torso(hip, sh)
    p.head(sh, a - 4, a - 94)
    p.leg(hip, k, ank, -72, False, -1)
    arm(False, 0)


def front(p, hip_y=.51, elbows=None, hands=None, x=0, legs=True, after_torso=None, palms=(None, None)):
    """Фронтальная фигура."""
    sy = hip_y + TORSO - .01
    if legs:
        for sg in (-1, 1):
            h, k, a = (x + sg * .045, hip_y), (x + sg * .062, hip_y - TH), (x + sg * .068, ANK + .01)
            p.chain([((a[0] + sg * .004, .032), .026), ((a[0] + sg * .020, .022), .022)], SHOE)
            p.chain([(h, .058), (mix(h, k, .45), .050), (k, .036)], LEG)
            p.chain([(k, .036), (mix(k, a, .32), .038), (a, .021)], LEG)
    p.chain([((x - .038, hip_y + .015), .062), ((x + .038, hip_y + .015), .062)], LEG)
    p.chain([((x, hip_y + .07), .066), ((x, hip_y + .12), .062)], LEG)
    for sg in (-1, 1):
        p.chain([((x + sg * .022, hip_y + .10), .048), ((x + sg * .030, sy - .10), .050), ((x + sg * .062, sy - .03), .036)], TOP)
    p.chain([((x - .06, sy - .03), .036), ((x + .06, sy - .03), .036)], TOP)
    p.chain([((x, hip_y + .12), .05), ((x, sy - .06), .05)], TOP)
    p.chain([((x - .022, hip_y + .10), .048), ((x + .022, hip_y + .10), .048)], TOP)
    p.head((x, sy), 90, front=True)
    if after_torso:
        after_torso()
    for i, sg in enumerate((-1, 1)):
        p.arm((x + sg * .078, sy - .03), elbows[i], hands[i], palm=palms[i])
    return sy


# ---------- упражнения
def glute_bridge_band(c):
    a, b = rows(c, 780)
    supine(a, (-.05, .072), 0, .17, loop=True)
    supine(b, (-.02, .235), 0, .17, loop=True)
    b.arrow([(-.02, .33), (-.02, .43)])


def glute_bridge_pause(c):
    a, b = rows(c, 780, flip=(True, True))
    supine(a, (-.05, .072), 0, .17)
    supine(b, (-.02, .235), 0, .17)
    # пауза в верхней точке
    x, y = b.px((-.02, .40))
    c.set_source_rgb(*rgb(ACC))
    c.set_line_width(7)
    c.new_path(); c.arc(x, y, 34, 0, 7); c.stroke()
    for dx in (-10, 10):
        c.move_to(x + dx, y - 13); c.line_to(x + dx, y + 13); c.stroke()


def squat_band(c):
    a, b = cols(c, 760, ox=(.45, .5))
    stand(a, hands=((.10, .60), (.12, .60)), loop=True, feet=((0, ANK), (.03, ANK)))
    stand(b, hip=(-.17, .285), lean=62, neck=72, hands=((.25, .50), (.27, .51)), bends=(-1, -1),
          feet=((-.02, ANK), (.01, ANK)), loop=True)
    b.arrow([(-.31, .56), (-.31, .38)])


def reverse_lunge(c):
    a, b = cols(c, 760, ox=(.45, .52))
    stand(a, hands=((.03, .51), (.05, .52)), feet=((0, ANK), (.03, ANK)))
    stand(b, hip=(-.02, .325), lean=87, hands=((.07, .37), (.09, .38)),
          feet=((.19, ANK), (-.265, .115)), foot=(0, -58), knee=(1, 1))
    b.arrow([(.10, .115), (-.02, .20), (-.14, .13)] if False else [(-.15, .60), (-.15, .47)])


def donkey_kick(c):
    a, b = rows(c, 620)
    quad(a)
    def up(h):
        k = P(h, 184, TH)
        return k, P(k, 92, SH), 178, -1
    quad(b, leg_near=up)
    b.arrow([(-.53, .28), (-.57, .38), (-.53, .49)])


def dead_bug(c):
    a, b = rows(c, 760)
    def fig(p, ext):
        p.mat(-.55, .60)
        hip, sh = (.02, .072), (.02 - TORSO, .066)
        s = (sh[0] + .03, .07)
        # дальняя рука и ближняя нога двигаются
        if ext:
            p.arm(s, P(s, 163, UA), P(P(s, 163, UA), 165, FA), True)
        else:
            p.arm(s, P(s, 88, UA), P(P(s, 88, UA), 88, FA), True)
        k = P(hip, 84, TH)
        p.leg(hip, k, P(k, -2, SH), 70, True, -1)
        p.torso(hip, sh)
        p.head(sh, 180, 90)
        if ext:
            k = P(hip, 14, TH)
            p.leg(hip, k, P(k, 10, SH), 75, False, -1)
        else:
            k = P(hip, 90, TH)
            p.leg(hip, k, P(k, 0, SH), 72, False, -1)
        e = P(s, 92, UA)
        p.arm(s, e, P(e, 90, FA))
    fig(a, False)
    fig(b, True)
    b.arrow([(.36, .36), (.45, .32), (.47, .23)])
    b.arrow([(-.36, .34), (-.46, .32), (-.50, .24)])


def anchor(p, x, y):
    p.rect(x, 0, .03, 1.02, PROP)
    p.rect(x - .02, y - .025, .03, .05, PROP_D, .006)


def row_belly(c):
    a, b = cols(c, 720, ox=(.36, .36))
    for p, pull in ((a, 0), (b, 1)):
        anchor(p, .47, .56)
        hands = ((.075, .575), (.095, .58)) if pull else ((.27, .60), (.285, .605))
        stand(p, hip=(-.03, .478), lean=88, hands=hands, bends=(-1, -1), feet=((-.05, ANK), (.03, ANK)),
              before_arm=lambda n, f, _: (p.band((.46, .56), P(f, 0, .02)), p.band((.46, .56), P(n, 0, .02))))
    b.arrow([(.36, .70), (.20, .70)])


def pull_apart(c):
    a, b = cols(c, 720)
    y = .70
    for p, wide in ((a, 0), (b, 1)):
        if wide:
            hx, ex = .345, (.215, .735)
            el, ha = [(-ex[0], ex[1]), ex], [(-hx, y + .02), (hx, y + .02)]
            pal = (180, 0)
        else:
            el, ha = [(-.150, .635), (.150, .635)], [(-.075, .655), (.075, .655)]
            pal = (20, 160)
        front(p, elbows=el, hands=ha, palms=pal)
        x, by = (hx + .02, y + .012) if wide else (.05, .655)
        p.band((-x, by), (x, by), w=.016)
    b.arrow([(-.17, .84), (-.33, .84)])
    b.arrow([(.17, .84), (.33, .84)])


def biceps_curl(c):
    a, b = cols(c, 760, ox=(.46, .46))
    def ban(p):
        return lambda n, f, an: (p.band(P(f, 0, .01), (.05, .012)), p.band(P(n, 0, .01), (.03, .012)))
    stand(a, hands=((.055, .49), (.075, .495)), feet=((0, ANK), (.03, ANK)), before_arm=ban(a))
    stand(b, hands=((.145, .735), (.165, .735)), feet=((0, ANK), (.03, ANK)), before_arm=ban(b))
    b.arrow([(.25, .52), (.32, .62), (.27, .73)])


def triceps(c):
    a, b = cols(c, 720, ox=(.40, .40))
    for p, down in ((a, 0), (b, 1)):
        p.rect(.36, 0, .03, 1.1, PROP)
        p.rect(.22, 1.02, .17, .025, PROP)
        p.rect(.215, .985, .03, .05, PROP_D, .006)
        hands = ((.095, .50), (.115, .505)) if down else ((.165, .69), (.18, .695))
        stand(p, hip=(-.02, .50), lean=86, hands=hands, bends=(-1, -1), feet=((-.02, ANK), (.02, ANK)),
              before_arm=lambda n, f, _: (p.band((.23, .99), P(f, 0, .02)), p.band((.23, .99), P(n, 0, .02))))
    b.arrow([(.24, .72), (.27, .62), (.22, .53)])


def bird_dog(c):
    a, b = rows(c, 720)
    quad(a, x=-.02)
    def arm(s):
        e = P(s, 8, UA)
        return e, P(e, 6, FA)
    def leg(h):
        k = P(h, 176, TH)
        return k, P(k, 178, SH), 260, 1
    quad(b, arm_far=arm, leg_near=leg, x=-.02)
    b.arrow([(-.42, .42), (-.55, .42)])
    b.arrow([(.36, .44), (.49, .44)])


def side_plank(c):
    a, b = rows(c, 640, ground=.88)
    def fig(p, knee):
        p.mat(-.62, .55)
        sh = (.27, .205)
        s0 = (.27, .19)
        el = (.275, .028)
        if knee:
            hip = P(sh, 197, TORSO)
            k = (hip[0] - .22, .045)
            p.leg(hip, (k[0] + .01, k[1] + .035), (k[0] - .19, .085), 190, True, 1)
        else:
            ank = (-.51, .045)
            hip = P(sh, ang(sh, ank), TORSO)
            k = mix(hip, ank, .5)
            p.leg(hip, (k[0], k[1] + .03), (ank[0], ank[1] + .035), 100, True, 1)
        # опорная рука под корпусом
        p.chain([(s0, .032), (mix(s0, el, .5), .029), (el, .024)], SKIN_F)
        p.chain([(el, .024), ((el[0] + .07, .026), .022), ((el[0] + .115, .024), .016)], SKIN_F)
        p.torso(hip, sh)
        p.head(sh, 14, -76)
        if knee:
            p.leg(hip, k, (k[0] - .21, .042), 190, False, 1)
        else:
            p.leg(hip, k, ank, 100, False, 1)
        t = P(sh, 195, .03)
        e = P(t, 92, UA)
        p.arm(t, e, P(e, 92, FA))
    fig(a, True)
    fig(b, False)


def rdl(c):
    a, b = cols(c, 760, ox=(.46, .5))
    def ban(p, x):
        return lambda n, f, an: (p.band(P(f, 270, .01), (x + .05, .012)), p.band(P(n, 270, .01), (x + .03, .012)))
    stand(a, hands=((.075, .49), (.09, .495)), feet=((0, ANK), (.03, ANK)), before_arm=ban(a, 0))
    stand(b, hip=(-.14, .47), lean=22, neck=18, hands=((.10, .27), (.12, .275)), feet=((0, ANK), (.03, ANK)),
          before_arm=ban(b, 0))
    b.arrow([(-.22, .63), (-.34, .55)])


def bulgarian(c):
    a, b = cols(c, 740, ox=(.60, .60))
    for p, dn in ((a, 0), (b, 1)):
        p.rect(-.45, .20, .20, .045, PROP)
        p.rect(-.43, 0, .03, .21, PROP_D, 0)
        p.rect(-.31, 0, .03, .21, PROP_D, 0)
        hip = (-.045, .345) if dn else (-.01, .485)
        stand(p, hip=hip, lean=82, hands=((hip[0] + .10, hip[1] + .05), (hip[0] + .12, hip[1] + .055)),
              feet=((.09, ANK), (-.325, .285)), foot=(0, 192), knee=(1, 1), bends=(-1, -1))
    b.arrow([(-.21, .66), (-.21, .52)])


def pushup(c):
    a, b = rows(c, 720)
    plank(a, (.23, .345), -.53, hand=.215)
    plank(b, (.255, .145), -.53, hand=.205)
    b.arrow([(.02, .40), (.02, .29)])


def row_chest(c):
    a, b = cols(c, 860, ox=(.46, .46), ground=.72)
    for p, pull in ((a, 0), (b, 1)):
        p.mat(-.29, .33)
        hip = (-.20, .072)
        sh = P(hip, 88, TORSO)
        s = P(sh, 268, .03)
        foot = (.245, .062)
        k, an = ik(hip, foot, TH, SH, 1)
        hx = (-.075, .285) if pull else (.10, .235)
        fe, fh = ik(s, (hx[0] + .015, hx[1] + .005), UA, FA, -1)
        ne, nh = ik(s, hx, UA, FA, -1)
        p.arm(s, fe, fh, True)
        p.leg(hip, (k[0], k[1] + .01), (an[0] + .01, an[1] + .005), 82, True, -1)
        p.torso(hip, sh)
        p.head(sh, 88)
        p.leg(hip, k, an, 82, False, -1)
        p.band(P(nh, 0, .02), (an[0] + .05, .10))
        p.arm(s, ne, nh)
    b.arrow([(.16, .40), (.0, .40)])


def plank_ex(c):
    p = one(c, 1000, ox=.53, ground=.72)
    plank(p, (.27, .205), -.52, forearm=True)
    p.line([(-.50, .20), (.20, .315)], ACC, .007, dash=(.02, .02))


# ---------- растяжка
def cat_cow(c):
    a, b = rows(c, 690)
    quad(a, bow=.055, headang=-48)
    quad(b, bow=-.035, headang=38)
    a.arrow([(0, .445), (0, .515)])
    b.arrow([(0, .48), (0, .40)])


def child_pose(c):
    p = one(c, 1200, ox=.48, ground=.68)
    p.mat(-.44, .46)
    hip = (-.22, .155)
    sh = (.045, .088)
    k = (-.02, .045)
    s = P(sh, 166, .02)
    p.arm(s, (.20, .055), (.34, .028), True, palm=0)
    p.leg(hip, (k[0] + .02, .05), (-.265, .045), 185, True, 1)
    p.torso(hip, sh, .03)
    p.head(sh, -10, -95)
    p.leg(hip, k, (-.28, .038), 185, False, 1)
    p.arm(s, (.18, .045), (.32, .024), palm=0)


def down_dog(c):
    p = one(c, 1000, ox=.50, ground=.80)
    p.mat(-.45, .52)
    hip = (-.05, .455)
    hand = (.32, .03)
    sh = P(hip, ang(hip, hand) - 1, TORSO)
    s = P(sh, ang(sh, hip), .02)
    e, h = ik(s, hand, UA, FA, 1)
    k, an = ik(hip, (-.27, .06), TH, SH, 1)
    p.arm(s, (e[0] + .015, e[1]), (h[0] + .02, h[1]), True, palm=0)
    p.leg(hip, (k[0] + .02, k[1]), (an[0] + .02, an[1]), -14, True)
    p.torso(hip, sh)
    p.head(sh, ang(hip, sh) - 6, ang(hip, sh) - 96)
    p.leg(hip, k, an, -14)
    p.arm(s, e, h, palm=0)
    p.arrow([(-.12, .60), (-.19, .70)])


def hip_flexor(c):
    p = one(c, 960, ox=.47, ground=.86)
    p.mat(-.48, .42)
    hip = (.03, .30)
    kb = (-.115, .045)
    kb = P(hip, ang(hip, kb), TH + .055)
    sh = P(hip, 90, TORSO)
    s = P(sh, 270, .03)
    fk, fa = ik(hip, (.235, ANK), TH, SH, 1)
    fe, fh = ik(s, (fk[0] + .0, fk[1] + .05), UA, FA, -1)
    p.arm(s, fe, fh, True)
    p.leg(hip, fk, fa, 0, True)
    p.torso(hip, sh)
    p.head(sh, 90)
    p.leg(hip, kb, (kb[0] - SH, .045), 190, False, 1)
    e, h = ik(s, (fk[0] - .02, fk[1] + .055), UA, FA, -1)
    p.arm(s, e, h)
    p.arrow([(-.20, .36), (-.07, .36)])


def hamstring(c):
    p = one(c, 960, ox=.44, ground=.86)
    p.mat(-.40, .50)
    hip = (-.12, .40)
    lean = 38
    sh = P(hip, lean, TORSO)
    s = P(sh, lean + 180, .03)
    bk, ba = ik(hip, (-.09, ANK), TH, SH, 1)
    nk, na = ik(hip, (.195, .045), TH, SH, 1)
    fe, fh = ik(s, (bk[0] + .03, bk[1] + .06), UA, FA, -1)
    p.arm(s, fe, fh, True)
    p.leg(hip, bk, ba, 0, True)
    p.torso(hip, sh)
    p.head(sh, lean + 2)
    p.leg(hip, nk, na, 62, False, -1)
    e, h = ik(s, P(mix(hip, nk, .80), 55, .05), UA, FA, -1)
    p.arm(s, e, h)
    p.arrow([(-.22, .52), (-.33, .49)])


def thoracic(c):
    """Вид сверху: лёжа на боку."""
    w = (W - 2 * M - G) / 2
    for i in (0, 1):
        box = (M + i * (w + G), M, w, H - 2 * M)
        p = Panel(c, box, 690, .52, 1.2, None)
        p.gy = box[1] + box[3] * .84
        p.rect(-.27, -.04, .58, 1.02, "#DCE8DF", .03)
        p.badge(i + 1)
        x = -.09
        hip, sh = (x, .36), (x, .36 + TORSO)
        s = (x + .01, sh[1] - .035)
        p.arm(s, (s[0] + UA, s[1] + .006), (s[0] + UA + FA, s[1] + .006), True, palm=0)
        k = (hip[0] + TH - .02, hip[1] + .02)
        p.leg(hip, (k[0] + .015, k[1] + .02), (k[0], k[1] - SH + .02), -20, True)
        p.torso(hip, sh)
        p.leg(hip, k, (k[0] - .02, k[1] - SH), -20)
        if i == 0:
            p.head(sh, 90)
            p.arm(s, (s[0] + UA, s[1] - .02), (s[0] + UA + FA, s[1] - .02), palm=0)
        else:
            p.head(sh, 90, front=True)
            p.arm((x - .03, s[1]), (x - .03 - UA, s[1] + .02), (x - .03 - UA - FA + .02, s[1] + .035), palm=175)
            p.arrow([(.14, .80), (-.04, 1.02), (-.25, .84)])


def glute_stretch(c):
    """Лёжа: колено к груди."""
    p = one(c, 1130, ox=.50, ground=.72)
    p.mat(-.50, .50)
    hip, sh = (.02, .072), (.02 - TORSO, .066)
    s = (sh[0] + .03, .078)
    fk, fa = ik(hip, (.27, ANK), TH, SH, 1)
    k = P(hip, 122, TH)
    a = P(k, 8, SH)
    grip = P(mix(k, a, .22), 98, .036)
    fe, fh = ik(s, P(grip, 8, .03), UA, FA, -1)
    p.arm(s, fe, fh, True, palm=-40)
    p.leg(hip, fk, fa, 0, True)
    p.torso(hip, sh)
    p.head(sh, 180, 90)
    p.leg(hip, k, a, 70, False, -1)
    e, h = ik(s, grip, UA, FA, -1)
    p.arm(s, e, h, palm=-40)
    p.arrow([(.10, .44), (-.02, .50), (-.14, .44)])


def chest_stretch(c):
    p = one(c, 780, ox=.52, ground=.90)
    p.rect(-.335, 0, .06, 1.10, PROP, .008)
    y = .735
    front(p, elbows=[(-.232, y + .025), (.125, .62)], hands=[(-.247, y + .165), (.135, .49)], palms=(92, 268))
    p.arrow([(.20, .80), (.28, .74), (.30, .64)])


def breathing(c):
    p = one(c, 1000, ox=.5, ground=.80)
    for r, col in ((.47, "#F1F6F2"), (.38, "#E6EFE8"), (.29, "#DAE7DE")):
        p.chain([((0, .34), r)], col)
    x0, y0, w, h = p.box
    c.set_source_rgb(*rgb(FLOOR)); c.rectangle(x0, p.gy, w, y0 + h - p.gy - 36); c.fill()
    p.mat(-.42, .42)
    hy = .075
    for sg in (1, -1):
        hip, k, a = (sg * .05, hy), (sg * .235, .060), (-sg * .06, .036)
        far = sg == 1
        p.chain([(hip, .062), (mix(hip, k, .5), .055), (k, .042)], LEG_F if far else LEG)
        p.chain([(a, .022), ((a[0] - sg * .06, .026), .021)], SHOE_F if far else SHOE)
        p.chain([(k, .042), (mix(k, a, .4), .038), (a, .023)], LEG_F if far else LEG)
    front(p, hip_y=hy, legs=False, elbows=[(-.155, .20), (.115, .185)], hands=[(-.205, .095), (.015, .20)], palms=(200, 180))


ALL = dict(glute_bridge_band=glute_bridge_band, squat_band=squat_band, reverse_lunge=reverse_lunge,
           donkey_kick=donkey_kick, dead_bug=dead_bug, band_row_belly=row_belly, band_pull_apart=pull_apart,
           biceps_curl=biceps_curl, triceps_extension=triceps, bird_dog=bird_dog, side_plank=side_plank,
           romanian_deadlift=rdl, bulgarian_split_squat=bulgarian, glute_bridge_pause=glute_bridge_pause,
           push_up=pushup, band_row_chest=row_chest, plank=plank_ex, cat_cow=cat_cow, child_pose=child_pose,
           downward_dog=down_dog, hip_flexor_stretch=hip_flexor, hamstring_stretch=hamstring,
           thoracic_rotation=thoracic, glute_stretch=glute_stretch, chest_stretch=chest_stretch,
           calm_breathing=breathing)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[1:] or ALL:
        s, c = canvas()
        ALL[name](c)
        s.flush()
        img = Image.frombuffer("RGB", (W, H), bytes(s.get_data()), "raw", "BGRX", s.get_stride(), 1)
        img.save(OUT / f"{name}.jpg", quality=92)
    print("Готово:", len(sys.argv[1:] or ALL))


if __name__ == "__main__":
    main()
