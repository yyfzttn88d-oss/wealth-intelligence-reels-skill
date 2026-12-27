"""Animated pictures for hook/text/end scenes (added 27 Dec 2026).

A scene gets a picture with  "visual": {...}  - kinds:
  {"kind":"icons","items":["coin","coin","coin"],"labels":["H","H","?"],"move":"flip"}   1-5 icons; labels optional
       move: bob (default) | flip | shake | drop | fly | pulse
  {"kind":"versus","items":["bank","raised-hand"],"labels":["A","B"]}                    two big cards
  {"kind":"grid","total":100,"on":75}      N of total light up; people, or things with "icon":"red-apple"
  {"kind":"bars","items":[{"label":"Pay","value":3,"text":"+3%"},{"label":"Prices","value":5,"text":"+5%"}]}
  {"kind":"price","icon":"t-shirt","old":"$100","new":"$64"}                             old price struck out, new one pops
  {"kind":"line","values":[1,2,4,8,16],"start":"Day 1","end":"Day 5"}                    curve draws itself
Icon names = file names in icons/ (Microsoft Fluent Emoji, MIT licence, see icons/LICENSE.txt).
"""
import math, os, functools
from engine import *

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
KINDS = ("icons", "versus", "grid", "bars", "price", "line")


def check(v):
    """Stop with a clear message before any voice credits are spent."""
    if v.get("kind") not in KINDS:
        raise SystemExit(f"visual.kind must be one of {KINDS}, got {v.get('kind')!r}")
    names = list(v.get("items", [])) if v["kind"] in ("icons", "versus") else [v["icon"]] if v.get("icon") else []
    for n in names:
        if not os.path.exists(f"{DIR}/{n}.png"):
            raise SystemExit(f"Unknown icon {n!r}. Choose a file name from icons/ (ls icons).")
    if v["kind"] == "icons" and not 1 <= len(names) <= 5:
        raise SystemExit("icons: 1 to 5 items")
    if v["kind"] == "versus" and len(names) != 2:
        raise SystemExit("versus: exactly 2 items")
    if v["kind"] == "grid" and not 0 <= v["on"] <= v["total"] <= 100:
        raise SystemExit("grid: 0 <= on <= total <= 100")


@functools.lru_cache(400)
def icon(name, size):
    return Image.open(f"{DIR}/{name}.png").convert("RGBA").resize((size, size), Image.LANCZOS)


@functools.lru_cache(400)
def dimmed(name, size):
    s = icon(name, size).convert("LA").convert("RGBA")
    s.putalpha(icon(name, size).getchannel("A").point(lambda v: int(v * 0.28)))
    return s


@functools.lru_cache(400)
def label(txt, size, color, max_w=420):
    return text_sprite(txt, F_BLACK, size, color, max_w=max_w)


@functools.lru_cache(20)
def halo(size, color):
    q = size // 4
    im = Image.new("RGBA", (q, q), color + (0,))
    d = ImageDraw.Draw(im)
    d.ellipse([q * .22, q * .22, q * .78, q * .78], fill=color + (70,))
    return im.filter(ImageFilter.GaussianBlur(q * 0.11)).resize((size, size), Image.BILINEAR)


@functools.lru_cache(20)
def card(w, h, col):
    return panel_sprite(w, h, outline=col)


def pop(t, at, d=0.45):
    return ease_back((t - at) / d)


def draw(fr, t, t0, t1, v, top, h):
    """Draw visual v into the band top..top+h. t runs in seconds, the scene is t0..t1."""
    u = t - t0
    if u < 0:
        return
    out = ease_in_out((t1 - t) / 0.3) if t1 is not None and t > t1 - 0.3 else 1.0
    cy = top + h / 2
    globals()["_" + v["kind"]](fr, u, v, top, h, cy, out)


def _icons(fr, u, v, top, h, cy, out):
    items, labs = v["items"], v.get("labels") or []
    n, move = len(items), v.get("move", "bob")
    lab_h = 90 if labs else 0
    size = int(min(h - lab_h, 920 / n - 16, 400))
    step = min(size + 40, 940 / n)
    y0 = cy - lab_h / 2
    paste(fr, halo(int(min(1000, h * 1.9)) // 4 * 4, TEAL), 540, y0, out)
    for i, name in enumerate(items):
        a = u - i * 0.14
        if a <= 0:
            continue
        x, y, s = 540 + (i - (n - 1) / 2) * step, y0, max(0.05, pop(a, 0))
        spr = icon(name, size)
        ph = u * 3 + i * 0.9
        if move == "flip":
            k = abs(math.cos(max(0, u * 2.6 - i * 0.5)))
            spr = spr.resize((max(6, int(size * max(0.08, k))), size), Image.BILINEAR)
            y -= 18 * abs(math.sin(ph))
        elif move == "shake":
            spr = spr.rotate(7 * math.sin(u * 13 + i) * (0.5 + 0.5 * math.sin(u * 2.2)), Image.BILINEAR, expand=True)
        elif move == "drop":
            fall = min(1.0, a / 0.5)
            y -= (1 - fall * fall) * 420 - (28 * abs(math.sin(ph)) if a > 0.5 else 0) * 0.4
            s = 1.0
        elif move == "fly":
            x += 60 * math.sin(u * 1.5 + i); y += 26 * math.sin(u * 2.3 + i)
            spr = spr.rotate(6 * math.sin(u * 1.5 + i), Image.BILINEAR, expand=True)
        elif move == "pulse":
            s *= 1 + 0.06 * math.sin(u * 5 + i)
        else:
            y += 14 * math.sin(ph)
        paste(fr, spr, x, y, out, scale=s)
        if i < len(labs) and labs[i]:
            paste(fr, label(labs[i], 54 if n < 4 else 44, GOLD, int(step)), x, y0 + size / 2 + 56, out * min(1, a / 0.3))


def _versus(fr, u, v, top, h, cy, out):
    labs = v.get("labels") or ["A", "B"]
    for i, name in enumerate(v["items"]):
        a = u - i * 0.18
        if a <= 0:
            continue
        x = 290 + i * 500
        slide = (1 - pop(a, 0)) * (-260 if i == 0 else 260)
        col = TEAL if i == 0 else GOLD
        paste(fr, card(440, int(h), col), x + slide, cy, out)
        size = int(min(h - 150, 300))
        # the two sides take turns drawing the eye
        k = 1 + 0.07 * max(0, math.sin(u * 3 + i * math.pi))
        paste(fr, icon(name, size), x + slide, top + 30 + size / 2, out, scale=k)
        paste(fr, label(labs[i], 50, col, 400), x + slide, top + h - 58, out)


@functools.lru_cache(20)
def person(size, col, alpha):
    q = 4
    im = Image.new("RGBA", (size * q, size * q), (0, 0, 0, 0))
    d = ImageDraw.Draw(im); u = size * q / 100
    d.ellipse([32 * u, 6 * u, 68 * u, 42 * u], fill=col + (alpha,))
    d.rounded_rectangle([18 * u, 48 * u, 82 * u, 130 * u], radius=30 * u, fill=col + (alpha,))
    return im.resize((size, size), Image.LANCZOS)


def _grid(fr, u, v, top, h, cy, out):
    """People by default (gold = on); set "icon" for things."""
    total, on, name = v["total"], v["on"], v.get("icon")
    cols = v.get("cols") or (20 if total > 50 else 10 if total > 10 else min(total, 5))
    rows = math.ceil(total / cols)
    cell = min(940 / cols, h / rows)
    size = max(12, int(cell * 0.88))
    x0, y0 = 540 - cell * (cols - 1) / 2, cy - cell * (rows - 1) / 2
    lit = on * ease_out((u - 0.5) / 1.3)
    for k in range(total):
        r, c = divmod(k, cols)
        hot = k < lit - 0.001
        bump = 1 + 0.25 * max(0, 1 - (lit - k) / 4) if hot and lit < on - 0.01 else 1
        spr = (icon(name, size) if hot else dimmed(name, size)) if name else person(size, GOLD if hot else MUTED, 255 if hot else 80)
        paste(fr, spr, x0 + c * cell, y0 + r * cell, out, scale=bump)


def _bars(fr, u, v, top, h, cy, out):
    it = v["items"]; n = len(it)
    mx = max(abs(b["value"]) for b in it) or 1
    w = min(240, 860 / n - 40)
    room = h - 150
    d = ImageDraw.Draw(fr)
    base = top + h - 70
    for i, b in enumerate(it):
        g = max(0, pop(u, 0.15 + i * 0.35, 0.6))
        bh = max(8, room * abs(b["value"]) / mx * g)
        x = 540 + (i - (n - 1) / 2) * (w + 60)
        col = RED if b.get("bad") else (TEAL, GOLD, RED, INK)[i % 4]
        if g > 0:
            d.rounded_rectangle([x - w / 2, base - bh, x + w / 2, base], radius=18, fill=col + (int(255 * out),))
            paste(fr, label(b.get("text", str(b["value"])), 62, INK, 400), x, base - bh - 44, out * min(1, g))
        paste(fr, label(b["label"], 42, col, int(w + 60)), x, base + 44, out)


def _price(fr, u, v, top, h, cy, out):
    size = int(min(h * 0.95, 400))
    if v.get("icon"):
        paste(fr, halo(size * 2 // 4 * 4, GOLD), 300, cy, out)
        paste(fr, icon(v["icon"], size), 300, cy + 10 * math.sin(u * 3), out, scale=max(.05, pop(u, 0)))
        x = 760
    else:
        x = 540
    old = label(v["old"], 110, MUTED, 560)
    paste(fr, old, x, cy - 90, out)
    k = ease_out((u - 0.5) / 0.35)
    if k > 0:
        w = old.width + 30
        ImageDraw.Draw(fr).line([(x - w / 2, cy - 70), (x - w / 2 + w * k, cy - 112)], fill=RED + (int(255 * out),), width=13)
    if u > 0.9:
        paste(fr, label(v["new"], 160, GOLD, 600), x, cy + 80, out,
              scale=max(.05, pop(u, 0.9)) * (1 + 0.025 * math.sin(u * 4)))


def _line(fr, u, v, top, h, cy, out):
    vals = v["values"]; lo, hi = min(vals + [0]), max(vals)
    x0, x1, yb, yt = 120, 960, top + h - 70, top + 40
    pt = [(x0 + (x1 - x0) * i / (len(vals) - 1), yb - (yb - yt) * (a - lo) / ((hi - lo) or 1)) for i, a in enumerate(vals)]
    d = ImageDraw.Draw(fr)
    d.line([(x0, yb), (x1, yb)], fill=LINE + (int(255 * out),), width=4)
    k = ease_in_out((u - 0.1) / 1.5) * (len(pt) - 1)
    j = int(k)
    p = pt[: j + 1]
    if j < len(pt) - 1:
        f = k - j
        p = p + [(pt[j][0] + (pt[j + 1][0] - pt[j][0]) * f, pt[j][1] + (pt[j + 1][1] - pt[j][1]) * f)]
    col = RED if vals[-1] < vals[0] else TEAL
    if len(p) > 1:
        d.line(p, fill=col + (int(255 * out),), width=14, joint="curve")
    r = 20 + 5 * math.sin(u * 6)
    d.ellipse([p[-1][0] - r, p[-1][1] - r, p[-1][0] + r, p[-1][1] + r], fill=GOLD + (int(255 * out),))
    for txt, x in ((v.get("start"), x0 + 80), (v.get("end"), x1 - 80)):
        if txt:
            paste(fr, label(txt, 40, MUTED, 420), x, yb + 40, out)
