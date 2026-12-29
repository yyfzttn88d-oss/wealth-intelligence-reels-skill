"""Wealth Intelligence reel from a JSON script, voiced by one ElevenLabs take.

Usage:
  python3 reel_template.py script.json voice-text          # prints the text to send to ElevenLabs
  python3 reel_template.py script.json stills OUTDIR       # preview frames (no voice needed, estimated timing)
  python3 reel_template.py script.json render voice1.mp3[,voice2.mp3,...] out.mp4
A script with a quiz has 2+ takes: voice-text prints one block per take; generate each block as its
own voice file. Every quiz reveal starts a new take, so the answer can never be heard before the countdown.
"""
import sys, os, json, re, subprocess, wave, tempfile
import math
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import *
import music as M
import visuals as V

SR = 44100
LEAD, TAIL = 0.25, 0.45
QUIZ_WAIT = 3.0


# ---------- script ----------
def load(path):
    with open(path) as f:
        s = json.load(f)
    for i, sc in enumerate(s["scenes"]):
        # Tim, 29 Dec 2026: reels without symbols. Only plain charts (bars, line, price) stay.
        v = sc.get("visual")
        if v and v.get("kind") in ("icons", "versus", "grid"):
            print(f"Scene {i + 1}: symbols are switched off (Tim, 29 Dec 2026), picture left out.", file=sys.stderr)
            del sc["visual"]
        elif v:
            v.pop("icon", None)
            V.check(v)
        sc.pop("icons", None)
    segs = []  # (scene_index, part, text)
    for i, sc in enumerate(s["scenes"]):
        segs.append((i, "main", sc["say"].strip()))
        if sc["type"] == "quiz":
            segs.append((i, "reveal", sc["reveal_say"].strip()))
    return s, segs


def seg_texts(s, segs):
    """Per scene: (main text, reveal text or None)."""
    out = []
    for i, sc in enumerate(s["scenes"]):
        main = next(t for j, p, t in segs if j == i and p == "main")
        rev = next((t for j, p, t in segs if j == i and p == "reveal"), None)
        out.append((main, rev))
    return out


def takes(segs):
    """Split the segments into voice takes. Every quiz reveal starts a new take, so the answer
    can never slip into the question's clip and be heard before the countdown."""
    out = [[]]
    for seg in segs:
        if seg[1] == "reveal" and out[-1]:
            out.append([])
        out[-1].append(seg)
    return out


def voice_text(segs):
    tk = takes(segs)
    if len(tk) == 1:
        return "\n\n".join(t for _, _, t in segs)
    parts = []
    for n, part in enumerate(tk, 1):
        parts.append(f"=== TAKE {n} of {len(tk)} (generate separately, save as voice{n}.mp3) ===\n"
                     + "\n\n".join(t for _, _, t in part))
    return "\n\n".join(parts)


# ---------- audio alignment ----------
def read_audio(path):
    raw = subprocess.check_output(["ffmpeg", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"])
    return np.frombuffer(raw, "<i2").astype(np.float32) / 32768


def silences(x, thr_db=-38, min_len=0.22):
    hop = int(SR * 0.01)
    n = len(x) // hop
    rms = np.sqrt(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    quiet = 20 * np.log10(rms) < thr_db
    out, start = [], None
    for i, q in enumerate(quiet):
        if q and start is None:
            start = i
        if (not q or i == n - 1) and start is not None:
            if (i - start) * 0.01 >= min_len:
                out.append((start * 0.01, i * 0.01))
            start = None
    return out


def trim(x):
    """A take that is one segment: cut leading/trailing silence."""
    sil = silences(x)
    total = len(x) / SR
    a = sil[0][1] if sil and sil[0][0] < 0.05 else 0.0
    b = sil[-1][0] if sil and sil[-1][1] > total - 0.05 else total
    c = x[max(0, int((a - 0.03) * SR)): int((b + 0.06) * SR)].copy()
    f = min(len(c), int(0.03 * SR))
    c[:f] *= np.linspace(0, 1, f); c[-f:] *= np.linspace(1, 0, f)
    return c


def split_voice(x, segs):
    """Cut one take into one clip per segment: expected cut by text length, snapped to the nearest pause."""
    sil = silences(x)
    total = len(x) / SR
    s0 = sil[0][1] if sil and sil[0][0] < 0.05 else 0.0
    s1 = sil[-1][0] if sil and sil[-1][1] > total - 0.05 else total
    lens = np.array([len(t) + 12 for _, _, t in segs], float)
    inner = [(a, b) for a, b in sil if a > s0 + 0.2 and b < s1 - 0.2]
    K = len(segs)
    if len(inner) < K - 1:
        raise SystemExit("Could not align voice to scenes; regenerate the take with clearer pauses.")
    # global best set of K-1 pauses: each segment's length should match its share of the text;
    # longer pauses are slightly preferred as paragraph breaks
    exp = lens / lens.sum() * (s1 - s0)
    pts = [s0] + [(a + b) / 2 for a, b in inner] + [s1]
    plen = [0] + [b - a for a, b in inner] + [0]
    n = len(pts)
    INF = 1e18
    cost = np.full((K + 1, n), INF); prev = np.zeros((K + 1, n), int)
    cost[0][0] = 0
    for k in range(1, K + 1):
        for j in range(1, n):
            if k == K and j != n - 1: continue
            if k < K and j == n - 1: continue
            for i in range(j):
                if cost[k - 1][i] >= INF: continue
                d = pts[j] - pts[i]
                c = cost[k - 1][i] + ((d - exp[k - 1]) / exp[k - 1]) ** 2 - (0.15 * plen[j] if k < K else 0)
                if c < cost[k][j]:
                    cost[k][j] = c; prev[k][j] = i
    idx, j = [], n - 1
    for k in range(K, 0, -1):
        idx.append(j); j = prev[k][j]
    idx = sorted(idx)[:-1]
    cuts = [inner[j - 1] for j in idx]
    bounds = [s0] + [x for ab in cuts for x in ab] + [s1]
    clips = []
    for k in range(len(segs)):
        a, b = bounds[2 * k], bounds[2 * k + 1]
        c = x[max(0, int((a - 0.03) * SR)): int((b + 0.06) * SR)].copy()
        f = min(len(c), int(0.03 * SR))
        c[:f] *= np.linspace(0, 1, f); c[-f:] *= np.linspace(1, 0, f)
        clips.append(c)
    return clips


# ---------- timeline ----------
def timeline(s, segs, clip_lens):
    """Returns list of scenes with start/end and voice start times."""
    scenes, t, k = [], 0.0, 0
    for i, sc in enumerate(s["scenes"]):
        v = clip_lens[k]; k += 1
        item = dict(sc=sc, t0=t, v0=t + LEAD, vlen=v)
        if sc["type"] == "quiz":
            q_end = t + LEAD + v + 0.2
            item["count0"] = q_end
            item["reveal"] = q_end + QUIZ_WAIT
            item["r0"] = item["reveal"] + 0.35
            item["rlen"] = clip_lens[k]; k += 1
            t = item["r0"] + item["rlen"] + TAIL + 0.3
        else:
            t = t + LEAD + v + TAIL + (0.15 if sc["type"] == "end" else 0)
        item["t1"] = t
        scenes.append(item)
    return scenes, t



# ---------- captions (word by word) ----------
CAP_TYPES = ("hook", "text", "compare", "list")


def word_times(text, start, length):
    """Spread the words of one voice clip over its length (weighted by word length, pauses after punctuation)."""
    words = text.split()
    if not words:
        return []
    wts = [len(w.strip('.,!?;:"')) + 2 + (4 if w[-1] in ".?!" else 2 if w[-1] in ",;:" else 0) for w in words]
    span = max(0.3, length - 0.12)
    tot, t, out = sum(wts), start + 0.04, []
    for w, k in zip(words, wts):
        d = span * k / tot
        out.append((w, t, t + d))
        t += d
    return out


def chunks(wt, max_words=3, max_chars=20):
    out, cur = [], []
    for item in wt:
        cur.append(item)
        txt = " ".join(w for w, _, _ in cur)
        if len(cur) >= max_words or len(txt) >= max_chars or item[0][-1] in ".?!,;:":
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


def caption_sprite(words, active):
    size = 62
    f = font(F_BLACK, size)
    parts = [w.upper() for w, _, _ in words]
    ws = [f.getlength(p + " ") for p in parts]
    sw, sh = int(sum(ws)) + 60, int(size * 1.5)
    im = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, sw - 1, sh - 1], radius=24, fill=(6, 12, 22, 190))
    x = 30
    for i, (p, w) in enumerate(zip(parts, ws)):
        col = GOLD if i == active else INK
        d.text((x, sh / 2 - size * 0.62), p, font=f, fill=col + (255,), stroke_width=3, stroke_fill=(6, 12, 22, 255))
        x += w
    return im


def build_captions(scenes, segs_text):
    caps = []
    for it, (main_txt, rev_txt) in zip(scenes, segs_text):
        if it["sc"]["type"] not in CAP_TYPES:
            continue
        for ch in chunks(word_times(main_txt, it["v0"], it["vlen"])):
            caps.append((ch[0][1], ch[-1][2] + 0.05, ch))
    return caps


def draw_caption(fr, t, caps):
    for a, b, ch in caps:
        if a <= t < b:
            act = max(i for i, (_, s0, _) in enumerate(ch) if s0 <= t or i == 0)
            key = ("cap", id(ch), act)
            if key not in _S:
                _S[key] = caption_sprite(ch, act)
            pop = 1.0 + 0.06 * max(0.0, 1 - (t - a) / 0.12)
            paste(fr, _S[key], 540, 1420, 1.0, scale=pop)
            return

# ---------- drawing ----------
_S = {}
def sp(key, *a, **k):
    if key not in _S:
        _S[key] = text_sprite(*a, **k)
    return _S[key]


def stack(fr, t, t0, t1, items, y0, gap=34, stagger=0.22):
    """items: list of (key, sprite). Staggered entrances: quick fade, overshooting rise and scale (not one steady speed)."""
    y = y0
    for n, (key, spr) in enumerate(items):
        a, _ = appear(t, t0 + n * stagger, t1, fade=0.25)
        u = max(0.0, min(1.0, (t - (t0 + n * stagger)) / 0.45))
        b = ease_back(u)
        dy = (1 - b) * 46
        sc = 0.9 + 0.1 * b
        h = spr.height
        if key.endswith("b") and key + "_glow" in _S:
            # glowing focal element: draw the glow version, centred on the same spot
            g = _S[key + "_glow"]
            pulse = 1.0 + 0.015 * math.sin(max(0.0, t - t0) * 3.2)
            paste(fr, g, 540, y + h / 2 + dy, a, scale=sc * pulse)
        else:
            paste(fr, spr, 540, y + h / 2 + dy, a, scale=sc)
        y += h + gap
    return y


def draw_scene(fr, t, it, idx):
    sc, t0, t1 = it["sc"], it["t0"], it["t1"]
    ty = sc["type"]
    K = f"s{idx}_"
    items = []
    if ty in ("hook", "text"):
        if sc.get("kicker"):
            items.append((K + "k", sp(K + "k", sc["kicker"].upper(), F_BLACK, 40, TEAL, max_w=900)))
        if sc.get("title"):
            items.append((K + "t", sp(K + "t", sc["title"], F_BLACK, (84 if sc.get("visual") else 92) if ty == "hook" else 78, INK if ty == "hook" else GOLD, max_w=940)))
        if sc.get("big"):
            pnl_txt = sp(K + "b", sc["big"], F_BLACK, 124 if sc.get("visual") else 150, GOLD, max_w=900)
            if K + "b_glow" not in _S:
                _S[K + "b_glow"] = glow_sprite(pnl_txt, GOLD, radius=24, strength=0.6)
            items.append((K + "b", pnl_txt))
        if sc.get("body"):
            items.append((K + "y", sp(K + "y", sc["body"], F_BOLD, 52, INK, max_w=880)))
        if sc.get("note"):
            items.append((K + "n", sp(K + "n", sc["note"], F_SEMI, 32, MUTED, max_w=860)))
        total_h = sum(s.height for _, s in items) + 34 * (len(items) - 1)
        if sc.get("visual"):
            # picture on top, text below; the band ends above the captions (y 1370)
            vh = max(230, min(430, 1070 - total_h - 50))
            top = max(290, 840 - (vh + 50 + total_h) / 2)
            V.draw(fr, t, t0, t1, sc["visual"], top, vh)
            stack(fr, t, t0 + 0.05, t1, items, top + vh + 50)
        else:
            stack(fr, t, t0 + 0.05, t1, items, 960 - total_h / 2)
    elif ty == "compare":
        a, dy = appear(t, t0 + 0.05, t1)
        title = sp(K + "t", sc["title"], F_BLACK, 70, INK, max_w=940)
        paste(fr, title, 540, 470 + dy, a)
        for j, side in enumerate(sc["sides"][:2]):
            aa, dd = appear(t, t0 + 0.35 + j * 0.45, t1)
            cx = 290 + j * 500
            col = TEAL if j == 0 else GOLD
            if K + f"p{j}" not in _S:
                _S[K + f"p{j}"] = panel_sprite(440, 560, outline=col)
            paste(fr, _S[K + f"p{j}"], cx, 900 + dd, aa)
            paste(fr, sp(K + f"l{j}", side["label"].upper(), F_BLACK, 40, col, max_w=380), cx, 700 + dd, aa)
            paste(fr, sp(K + f"v{j}", side["value"], F_BLACK, 96, INK, max_w=400), cx, 880 + dd, aa)
            paste(fr, sp(K + f"d{j}", side.get("detail", ""), F_SEMI, 34, MUTED, max_w=380), cx, 1060 + dd, aa)
        if sc.get("body"):
            ab, db = appear(t, t0 + 1.4, t1)
            paste(fr, sp(K + "y", sc["body"], F_BOLD, 50, INK, max_w=900), 540, 1300 + db, ab)
    elif ty == "list":
        a, dy = appear(t, t0 + 0.05, t1)
        paste(fr, sp(K + "t", sc["title"].upper(), F_BLACK, 62, TEAL, max_w=940), 540, 470 + dy, a)
        n = len(sc["items"])
        step = min(1.1, max(0.5, (it["vlen"] - 0.6) / max(1, n)))
        for j, txt in enumerate(sc["items"]):
            aa, dd = appear(t, t0 + 0.5 + j * step, t1)
            y = 640 + j * 190
            if K + "pl" not in _S:
                _S[K + "pl"] = panel_sprite(900, 160)
            paste(fr, _S[K + "pl"], 540, y + 80 + dd, aa)
            paste(fr, sp(K + f"n{j}", str(j + 1), F_BLACK, 60, GOLD), 160, y + 80 + dd, aa)
            paste(fr, sp(K + f"i{j}", txt, F_BOLD, 42, INK, max_w=700, align="left"), 220, y + 80 + dd - sp(K + f"i{j}", txt, F_BOLD, 42, INK, max_w=700, align="left").height / 2, aa, anchor="tl")
    elif ty == "quiz":
        a, dy = appear(t, t0 + 0.05, t1)
        paste(fr, sp(K + "k", "QUICK QUIZ", F_BLACK, 44, TEAL), 540, 420 + dy, a)
        q = sp(K + "q", sc["question"], F_BOLD, 52, INK, max_w=900)
        paste(fr, q, 540, 520 + q.height / 2 + dy, a)
        oy = 560 + q.height + 40
        rev = t >= it["reveal"]
        for j, opt in enumerate(sc["options"]):
            aa, dd = appear(t, t0 + 0.4 + j * 0.25, t1)
            letter = "ABCD"[j]
            ok = letter == sc["answer"]
            col_out = (TEAL if ok else LINE) if rev else LINE
            key = K + f"o{j}" + ("r" if rev and ok else "")
            if key not in _S:
                _S[key] = panel_sprite(900, 130, outline=col_out, width=5 if (rev and ok) else 3)
            dim = 0.35 if (rev and not ok) else 1.0
            y = oy + j * 155 + 65
            paste(fr, _S[key], 540, y + dd, aa * dim)
            paste(fr, sp(K + f"ol{j}", letter, F_BLACK, 54, GOLD), 150, y + dd, aa * dim)
            has_ic = j < len(sc.get("icons", []))
            ot = sp(K + f"ot{j}", opt, F_BOLD, 44, INK, max_w=560 if has_ic else 680, align="left")
            if has_ic:
                k = 1 + (0.12 * abs(math.sin((t - it["reveal"]) * 5)) if rev and ok else 0)
                paste(fr, V.icon(sc["icons"][j], 104), 905, y + dd, aa * dim, scale=k)
            paste(fr, ot, 210, y + dd - ot.height / 2, aa * dim, anchor="tl")
        cy = oy + len(sc["options"]) * 155 + 140
        if it["count0"] <= t < it["reveal"]:
            u = (t - it["count0"]) / QUIZ_WAIT
            ring(fr, 540, int(cy), 70, 1 - u, GOLD)
            num = str(int(QUIZ_WAIT - (t - it["count0"])) + 1)
            paste(fr, text_sprite(num, F_BLACK, 70, INK), 540, cy)
        if rev:
            ar, dr = appear(t, it["reveal"] + 0.1, t1)
            paste(fr, sp(K + "e", sc["explain"], F_BOLD, 44, TEAL, max_w=880), 540, cy + dr, ar)
    elif ty == "end":
        items = []
        if sc.get("title"):
            items.append((K + "t", sp(K + "t", sc["title"], F_BLACK, 70, INK, max_w=940)))
        if sc.get("sub"):
            items.append((K + "s", sp(K + "s", sc["sub"], F_BLACK, 70, GOLD, max_w=940)))
        if sc.get("question"):
            items.append((K + "q", sp(K + "q", sc["question"], F_BOLD, 46, GOLD, max_w=800)))
        items.append((K + "f", sp(K + "f", "Follow @wealth__intelligence", F_BOLD, 50, INK)))
        if sc.get("promo"):
            items.append((K + "p", sp(K + "p", sc["promo"], F_SEMI, 40, TEAL, max_w=880)))
        total_h = sum(s.height for _, s in items) + 40 * (len(items) - 1)
        if sc.get("visual"):
            vh = max(220, min(340, 1070 - total_h - 50))
            top = max(290, 840 - (vh + 50 + total_h) / 2)
            V.draw(fr, t, t0, None, sc["visual"], top, vh)
            stack(fr, t, t0 + 0.05, None, items, top + vh + 50, gap=40)
        else:
            stack(fr, t, t0 + 0.05, None, items, 900 - total_h / 2, gap=40)


def make_draw(s, scenes, total, caps=None):
    hdr = Header(s.get("header", "WEALTH INTELLIGENCE").upper())
    foot = text_sprite(s.get("footer", "Financial education · Not financial advice"), F_SEMI, 26, MUTED)
    def draw(fr, t):
        hdr.draw(fr, t / total)
        paste(fr, foot, 540, 1500)
        layer = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        cur = None
        for idx, it in enumerate(scenes):
            if it["t0"] - 0.01 <= t < it["t1"] + 0.01 or (idx == len(scenes) - 1 and t >= it["t0"]):
                # the first scene is fully visible from the very first frame (thumbnail + instant hook)
                # (its entrance is moved before the start, so nothing jumps while it plays)
                draw_scene(layer, t, dict(it, t0=it["t0"] - 1.6) if idx == 0 else it, idx)
                cur = it
        if cur is not None:
            # slow push-in during each scene keeps the picture moving
            u = (t - cur["t0"]) / max(0.5, cur["t1"] - cur["t0"])
            z = 1.0 + 0.035 * ease_in_out(u)
            if z > 1.001:
                big = layer.resize((int(W * z), int(H * z)), Image.BILINEAR)
                ox, oy = (big.width - W) // 2, int((big.height - H) * 0.5)
                layer = big.crop((ox, oy, ox + W, oy + H))
        fr.alpha_composite(layer)
        if cur is not None and cur is not scenes[0]:
            f = t - cur["t0"]
            if 0 <= f < 0.14:
                fl = Image.new("RGBA", fr.size, TEAL + (int(46 * (1 - f / 0.14)),))
                fr.alpha_composite(fl)
        if caps:
            draw_caption(fr, t, caps)
    return draw


# ---------- main ----------
def main():
    s, segs = load(sys.argv[1])
    mode = sys.argv[2]
    if mode == "voice-text":
        print(voice_text(segs)); return
    if mode == "stills":
        out = sys.argv[3]; os.makedirs(out, exist_ok=True)
        lens = [max(1.2, len(t) / 15.0) for _, _, t in segs]  # ~15 chars/s estimate
        scenes, total = timeline(s, segs, lens)
        draw = make_draw(s, scenes, total, build_captions(scenes, seg_texts(s, segs)))
        for i, it in enumerate(scenes):
            tt = (0.0 if i == 0 else min(it["t1"] - 0.3, it["t0"] + 2.6)) if it["sc"]["type"] != "quiz" else it["reveal"] + 1.0
            still(f"{out}/scene{i+1}.jpg", tt, draw)
        print("stills", out, round(total, 1), "s (estimated)"); return
    voices, out = sys.argv[3].split(","), sys.argv[4]
    tk = takes(segs)
    if len(voices) != len(tk):
        raise SystemExit(f"This script needs {len(tk)} voice takes (one per part of voice-text), "
                         f"comma-separated: voice1.mp3,voice2.mp3. Got {len(voices)}. "
                         "A single take is refused for quizzes because the answer could be heard before the countdown.")
    clips = []
    for v, part in zip(voices, tk):
        x = read_audio(v)
        if len(part) == 1:
            clips.append(trim(x))
        else:
            clips += split_voice(x, part)
    scenes, total = timeline(s, segs, [len(c) / SR for c in clips])
    total = round(total + 0.2, 2)
    work = tempfile.mkdtemp()
    vid = os.path.join(work, "v.mp4")
    render(vid, total, make_draw(s, scenes, total, build_captions(scenes, seg_texts(s, segs))))
    N = int(total * SR); vo = np.zeros(N, np.float32)
    k = 0; ticks, chimes = [], []
    for it in scenes:
        i = int(it["v0"] * SR); c = clips[k]; k += 1
        vo[i:i + len(c)] += c[: max(0, N - i)]
        if it["sc"]["type"] == "quiz":
            ticks += [it["count0"] + j for j in range(int(QUIZ_WAIT))]
            chimes.append(it["reveal"])
            i = int(it["r0"] * SR); c = clips[k]; k += 1
            vo[i:i + len(c)] += c[: max(0, N - i)]
    mw = os.path.join(work, "m.wav")
    M.make(total, ticks=ticks, chimes=chimes, out=mw)
    with wave.open(mw) as w:
        mus = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32).reshape(-1, 2)[:, 0] / 32768
    mus = np.pad(mus, (0, max(0, N - len(mus))))[:N]
    rng = np.random.default_rng(7)
    def add(sig, at, gain):
        i = int(at * SR)
        if 0 <= i < N:
            mus[i:i + len(sig)] += sig[: N - i] * gain
    wl = int(0.32 * SR)
    noise = rng.normal(0, 1, wl).astype(np.float32)
    k = np.ones(40, np.float32) / 40
    noise = np.convolve(noise, k, "same") * 6          # soft, airy
    env = np.sin(np.linspace(0, np.pi, wl)) ** 2
    whoosh = (noise * env).astype(np.float32)
    for it in scenes[1:]:
        add(whoosh, max(0.0, it["t0"] - 0.12), 0.55)
    tp = np.arange(int(0.09 * SR)) / SR
    pop = (np.sin(2 * np.pi * 880 * tp) * np.exp(-tp * 45)).astype(np.float32)
    for it in scenes:
        if it["sc"]["type"] == "quiz":
            add(pop, it["reveal"], 0.5)
    env = np.convolve((np.abs(vo) > 0.01).astype(np.float32), np.ones(SR // 5) / (SR // 5), "same")
    mix = vo * 0.95 + mus * 0.30 * (1 - 0.55 * np.clip(env * 3, 0, 1))
    mix /= max(1, np.max(np.abs(mix)) / 0.97)
    aw = os.path.join(work, "a.wav")
    with wave.open(aw, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((mix * 32767).astype("<i2").tobytes())
    tmp = out.replace(".mp4", ".part.mp4")
    subprocess.check_call(["ffmpeg", "-loglevel", "error", "-y", "-i", vid, "-i", aw, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                           "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-shortest",
                           "-movflags", "+faststart", tmp])
    os.replace(tmp, out)
    print("done", out, total, "s")
    for i, it in enumerate(scenes):
        print(f"  scene {i+1} {it['sc']['type']:8s} {it['t0']:5.1f}-{it['t1']:5.1f}s")


if __name__ == "__main__":
    main()
