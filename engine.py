"""Tiny sprite-based animation engine for 1080x1920 reels (PIL -> ffmpeg pipe)."""
import math, subprocess, functools
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1080, 1920, 30
F_BOLD = "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"
F_BLACK = "/usr/share/fonts/opentype/inter/InterDisplay-ExtraBold.otf"
F_SEMI = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"
F_REG = "/usr/share/fonts/opentype/inter/Inter-Medium.otf"

BG1 = (12, 20, 33)
BG2 = (20, 34, 52)
INK = (245, 243, 234)
MUTED = (160, 172, 186)
GOLD = (242, 196, 109)
TEAL = (94, 224, 181)
RED = (240, 112, 112)
PANEL = (24, 38, 58)
LINE = (52, 72, 98)


@functools.lru_cache(None)
def font(path, size):
    return ImageFont.truetype(path, size)


def ease_out(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def ease_back(x, k=1.7):
    """Overshoot: moves a little past the target, then settles (anticipation/follow-through)."""
    x = max(0.0, min(1.0, x)) - 1
    return 1 + (k + 1) * x ** 3 + k * x ** 2


def glow_sprite(sprite, color, radius=26, strength=0.85):
    """Soft light behind a sprite so the eye goes there first."""
    from PIL import ImageFilter
    pad = radius * 3
    base = Image.new("RGBA", (sprite.width + 2 * pad, sprite.height + 2 * pad), (0, 0, 0, 0))
    a = sprite.getchannel("A")
    solid = Image.new("RGBA", sprite.size, color + (255,))
    solid.putalpha(a.point(lambda v: int(v * strength)))
    base.alpha_composite(solid, (pad, pad))
    base = base.filter(ImageFilter.GaussianBlur(radius))
    base.putalpha(base.getchannel("A").point(lambda v: min(255, int(v * 2.6))))
    base.alpha_composite(sprite, (pad, pad))
    return base


def ease_in_out(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def background():
    y = np.linspace(0, 1, H)[:, None]
    x = np.linspace(0, 1, W)[None, :]
    g = np.zeros((H, W, 3), np.float32)
    for c in range(3):
        g[..., c] = BG1[c] + (BG2[c] - BG1[c]) * (0.6 * y + 0.4 * (1 - x) * y)
    # soft glow top-right
    d = np.sqrt((x - 0.85) ** 2 * 0.6 + (y - 0.18) ** 2)
    glow = np.clip(1 - d / 0.55, 0, 1) ** 2 * 22
    g[..., 0] += glow * 0.6
    g[..., 1] += glow * 0.8
    g[..., 2] += glow * 1.0
    img = Image.fromarray(np.clip(g, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(img)
    for gx in range(0, W, 90):
        d.line([(gx, 0), (gx, H)], fill=(22, 34, 52), width=1)
    for gy in range(0, H, 90):
        d.line([(0, gy), (W, gy)], fill=(22, 34, 52), width=1)
    return img


def text_sprite(text, path, size, color, max_w=900, align="center", spacing=1.12, stroke=0):
    f = font(path, size)
    lines = []
    for para in text.split("\n"):
        words, cur = para.split(" "), ""
        for w in words:
            t = (cur + " " + w).strip()
            if f.getlength(t) <= max_w or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    lh = int(size * spacing)
    widths = [f.getlength(l) for l in lines]
    sw = int(max(widths)) + 8 + stroke * 2
    sh = lh * len(lines) + int(size * 0.3)
    im = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, l in enumerate(lines):
        x = (sw - widths[i]) / 2 if align == "center" else stroke
        d.text((x, i * lh), l, font=f, fill=color + (255,), stroke_width=stroke, stroke_fill=color + (255,))
    return im


def rich_line(parts, size, max_w=980):
    """parts: list of (text, path, color). Single line, centered sprite."""
    ws = [font(p, size).getlength(t) for t, p, c in parts]
    sw, sh = int(sum(ws)) + 8, int(size * 1.35)
    im = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = 4
    for (t, p, c), w in zip(parts, ws):
        d.text((x, 0), t, font=font(p, size), fill=c + (255,))
        x += w
    return im


def panel_sprite(w, h, fill=PANEL, outline=LINE, radius=28, width=3, ss=2):
    im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=radius * ss,
                        fill=fill + (235,), outline=outline + (255,) if outline else None, width=width * ss)
    return im.resize((w, h), Image.LANCZOS)


def paste(frame, sprite, cx, cy, alpha=1.0, scale=1.0, anchor="center"):
    if alpha <= 0.003:
        return
    s = sprite
    if abs(scale - 1) > 0.002:
        s = s.resize((max(1, int(s.width * scale)), max(1, int(s.height * scale))), Image.BILINEAR)
    if alpha < 0.997:
        a = s.getchannel("A").point(lambda v: int(v * alpha))
        s = s.copy()
        s.putalpha(a)
    if anchor == "center":
        x, y = int(cx - s.width / 2), int(cy - s.height / 2)
    else:  # top-left
        x, y = int(cx), int(cy)
    frame.alpha_composite(s, (x, y))


def appear(t, t0, t1=None, fade=0.35, rise=40):
    """Return (alpha, dy) for an element visible from t0 to t1."""
    if t < t0:
        return 0.0, rise
    a = ease_out((t - t0) / fade)
    dy = (1 - a) * rise
    if t1 is not None and t > t1 - fade:
        b = ease_in_out((t1 - t) / fade)
        a = min(a, b)
    return max(0.0, a), dy


class Header:
    def __init__(self, tag):
        self.box = panel_sprite(64, 64, fill=(18, 30, 46), outline=TEAL, radius=14, width=3)
        self.wi = text_sprite("WI", F_BLACK, 26, TEAL)
        self.name = text_sprite("WEALTH INTELLIGENCE", F_BOLD, 30, INK, max_w=800, align="left")
        self.tag = text_sprite(tag, F_SEMI, 20, MUTED, max_w=800, align="left")

    def draw(self, fr, progress):
        paste(fr, self.box, 70, 150, anchor="tl")
        paste(fr, self.wi, 102, 180)
        paste(fr, self.name, 152, 152, anchor="tl")
        paste(fr, self.tag, 153, 192, anchor="tl")
        d = ImageDraw.Draw(fr)
        d.rounded_rectangle([70, 250, W - 70, 258], radius=4, fill=(36, 52, 74))
        x1 = 70 + (W - 140) * max(0.0, min(1.0, progress))
        if x1 > 74:
            d.rounded_rectangle([70, 250, x1, 258], radius=4, fill=TEAL)


def render(path, duration, draw_fn, start=0.0, end=None):
    """draw_fn(frame RGBA, t) ; pipes to ffmpeg."""
    n = int(round(duration * FPS))
    bg = background().convert("RGBA")
    tmp = path.replace(".mp4", ".part.mp4")
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                          "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", tmp], stdin=subprocess.PIPE)
    rng = range(n) if end is None else range(int(start * FPS), int(end * FPS))
    for i in rng:
        t = i / FPS
        fr = bg.copy()
        draw_fn(fr, t)
        p.stdin.write(fr.convert("RGB").tobytes())
    p.stdin.close()
    assert p.wait() == 0
    import os
    os.replace(tmp, path)


def still(path, t, draw_fn):
    fr = background().convert("RGBA")
    draw_fn(fr, t)
    fr.convert("RGB").save(path, quality=88)


def ring(fr, cx, cy, r, frac, color, width=14, bgc=(40, 58, 82)):
    ss = 2
    s = Image.new("RGBA", ((2 * r + 40) * ss, (2 * r + 40) * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(s)
    box = [20 * ss, 20 * ss, (20 + 2 * r) * ss, (20 + 2 * r) * ss]
    d.ellipse(box, outline=bgc + (255,), width=width * ss)
    if frac > 0:
        d.arc(box, -90, -90 + 360 * frac, fill=color + (255,), width=width * ss)
    s = s.resize((2 * r + 40, 2 * r + 40), Image.LANCZOS)
    fr.alpha_composite(s, (cx - r - 20, cy - r - 20))
