#!/usr/bin/env python3
"""bigbox: put any app in a 90s big-box software package and spin it in 3D.

    bigbox.py box.json out.mp4 out.gif out.png      render the box described by box.json
    bigbox.py box.json --flat front.png              also save the flat cover art
    bigbox.py https://apps.apple.com/us/app/name/id123456789 out.mp4
                                                    fetch the icon, screenshots and text of an App Store
                                                    app into a folder with a box.json, then render it

box.json (only "name" and "icon" are required; paths are relative to the json):
    {"name": "POM", "tagline": "Habits with a fluffy friend", "publisher": "ENTYPER", "year": 2026,
     "icon": "icon.png", "logo": "logo.png", "sticker": "18\\nLANGUAGES", "age": "4+",
     "blurb": "...", "features": ["...", "..."], "screenshots": ["a.png", "b.png", "c.png"],
     "requirements": "iPhone with iOS 17 or later", "palette": ["#ff78c4", "#4aa3ff", "#ffd23f"]}

Output extension picks the format: .mp4 (needs ffmpeg), .gif, .png (one still).
"""
from __future__ import annotations

import argparse
import colorsys
import hashlib
import io
import json
import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request

try:
    import numpy as np
    from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont
except ModuleNotFoundError as err:
    raise SystemExit(f"bigbox needs Pillow and NumPy ({err.name} is missing). Install them with:\n"
                     "    python3 -m pip install pillow numpy\n"
                     "If pip refuses (externally managed environment), use a virtual environment first:\n"
                     "    python3 -m venv .venv && source .venv/bin/activate")

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "..", "fonts")
FW, FH, FD = 1200, 1500, 300           # front width, height, and box depth, in texture pixels
INK = (24, 18, 40)


def font(kind, size):
    name = {"title": "Anton-Regular.ttf", "heavy": "ArchivoBlack-Regular.ttf", "body": "DMSans.ttf"}[kind]
    f = ImageFont.truetype(os.path.join(FONTS, name), size)
    if kind == "body":
        try:
            f.set_variation_by_axes([700])
        except Exception:
            pass
    return f


def hexc(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def shade(c, k):
    return mix(c, (0, 0, 0), -k) if k < 0 else mix(c, (255, 255, 255), k)


def lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


# --------------------------------------------------------------------------- palette

def palette_from(icon):
    """Background, title and accent colours picked from the icon: the most vivid ones, far apart in hue."""
    small = icon.convert("RGBA").resize((64, 64), Image.BOX)
    arr = np.asarray(small)
    px = arr[arr[..., 3] > 200][:, :3]
    fallback = [(255, 210, 70), (74, 125, 255), (255, 120, 190)]
    if len(px) == 0:
        return fallback
    q = Image.fromarray(px[None, :, :].astype(np.uint8), "RGB").quantize(12, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[:36]
    cands = []
    for n, idx in q.getcolors():
        c = tuple(pal[idx * 3:idx * 3 + 3])
        h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
        if s < 0.35 or v < 0.35:                     # greys, near-blacks and washed-out tones make a dull box
            continue
        cands.append((s ** 1.5 * (0.5 + v) * (n / len(px)) ** 0.3, h, c))
    cands.sort(reverse=True)

    def vivid(c, dh=0.0):
        h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
        return tuple(int(x * 255) for x in colorsys.hsv_to_rgb((h + dh) % 1, max(s, 0.62), max(v, 0.88)))

    def far(h, picked):
        return all(min(abs(h - colorsys.rgb_to_hsv(*(x / 255 for x in p))[0]), 1 - abs(h - colorsys.rgb_to_hsv(*(x / 255 for x in p))[0])) > 0.10 for p in picked)
    if not cands:
        return fallback
    picked = [cands[0][2]]
    for _, h, c in cands[1:]:
        if far(h, picked):
            picked.append(c)
        if len(picked) == 3:
            break
    if len(picked) == 1:
        return [vivid(picked[0], 0.5), picked[0], vivid(picked[0], 0.33)]
    # the icon's main colour goes on the ribbon and lettering; the background takes the second one so the icon stands out
    accent = vivid(picked[2]) if len(picked) > 2 else vivid(picked[1], 0.33)
    return [vivid(picked[0]), picked[1], accent]


# --------------------------------------------------------------------------- drawing helpers

def gradient(size, top, bottom):
    w, h = size
    t = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array(top)[None, None] * (1 - t) + np.array(bottom)[None, None] * t).astype(np.uint8)
    return Image.fromarray(np.repeat(arr, w, axis=1))


def sunburst(im, centre, colour, alpha=60, rays=18):
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    R = max(im.size) * 1.6
    for i in range(rays):
        a0, a1 = (i + 0.0) / rays * math.tau, (i + 0.5) / rays * math.tau
        d.polygon([centre, (centre[0] + math.cos(a0) * R, centre[1] + math.sin(a0) * R),
                   (centre[0] + math.cos(a1) * R, centre[1] + math.sin(a1) * R)], fill=(*colour, alpha))
    im.alpha_composite(layer)


def halftone(im, colour, y0, y1, step=22, alpha=90):
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for j, y in enumerate(range(y0, y1, step)):
        r = step * 0.52 * (y - y0) / max(1, y1 - y0)
        for x in range(-step, im.width + step, step):
            cx = x + (step // 2 if j % 2 else 0)
            d.ellipse([cx - r, y - r, cx + r, y + r], fill=(*colour, alpha))
    im.alpha_composite(layer)


def fit_font(kind, text, max_w, max_size, min_size=18):
    size = max_size
    while size > min_size:
        f = font(kind, size)
        if f.getlength(text) <= max_w:
            return f
        size -= 2
    return font(kind, min_size)


def chunky(im, xy, text, f, fill, outline, depth=10, depth_col=None, anchor="mm", stroke=8):
    """Display lettering: thick outline with a solid extrusion down and to the right."""
    d = ImageDraw.Draw(im)
    depth_col = depth_col or outline
    for k in range(depth, 0, -1):
        d.text((xy[0] + k, xy[1] + k), text, font=f, fill=depth_col, anchor=anchor, stroke_width=stroke, stroke_fill=depth_col)
    d.text(xy, text, font=f, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=outline)


def drop_shadow(layer, offset=(10, 14), blur=14, alpha=120):
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    a = layer.getchannel("A").point(lambda v: v * alpha // 255)
    sh.paste((10, 6, 24, 255), (0, 0), a)
    sh = ImageChops.offset(sh, *offset).filter(ImageFilter.GaussianBlur(blur))
    sh.alpha_composite(layer)
    return sh


def rounded(im, radius):
    im = im.convert("RGBA")
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius, fill=255)
    im.putalpha(ImageChops.multiply(im.getchannel("A"), m))
    return im


def framed(im, border, colour=(255, 255, 255), radius=0):
    out = Image.new("RGBA", (im.width + 2 * border, im.height + 2 * border), (0, 0, 0, 0))
    ImageDraw.Draw(out).rounded_rectangle([0, 0, out.width - 1, out.height - 1], radius + border, fill=(*colour, 255))
    out.alpha_composite(im, (border, border))
    return out


def paste_rot(base, layer, centre, angle, shadow=True):
    if shadow:
        pad = 60
        big = Image.new("RGBA", (layer.width + 2 * pad, layer.height + 2 * pad), (0, 0, 0, 0))
        big.alpha_composite(layer, (pad, pad))
        layer = drop_shadow(big)
    rot = layer.rotate(angle, Image.BICUBIC, expand=True)
    base.alpha_composite(rot, (int(centre[0] - rot.width / 2), int(centre[1] - rot.height / 2)))


def burst_sticker(text, colour, ink, radius=150, spikes=16):
    S = radius * 2 + 40
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    c = S / 2
    pts = []
    for i in range(spikes * 2):
        r = radius if i % 2 == 0 else radius * 0.82
        a = i / (spikes * 2) * math.tau
        pts.append((c + math.cos(a) * r, c + math.sin(a) * r))
    d.polygon(pts, fill=(*colour, 255), outline=(*ink, 255), width=6)
    lines = text.upper().split("\n")
    sizes = [fit_font("title", ln, radius * 1.25, 120 if len(lines) > 1 and i == 0 else 64) for i, ln in enumerate(lines)]
    total = sum(f.size for f in sizes) * 0.98
    y = c - total / 2
    for ln, f in zip(lines, sizes):
        d.text((c, y + f.size / 2), ln, font=f, fill=ink, anchor="mm")
        y += f.size * 0.98
    return layer


def wrap(text, f, width):
    out, line = [], ""
    for word in text.split():
        t = (line + " " + word).strip()
        if f.getlength(t) <= width:
            line = t
        else:
            out.append(line)
            line = word
    if line:
        out.append(line)
    return out


def wear(im, seed, amount=1.0):
    """Shelf wear: scuffed edges, a few dings, paper grain. What makes it read as a real box."""
    rng = random.Random(seed)
    w, h = im.size
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(int(260 * amount)):
        side = rng.choice("lrtb")
        t = rng.random()
        depth = abs(rng.gauss(0, 5))
        ln = rng.uniform(4, 36)
        if side in "lr":
            x = depth if side == "l" else w - 1 - depth
            y = t * h
            d.line([(x, y), (x + rng.uniform(-2, 2), y + ln)], fill=(255, 250, 240, rng.randint(60, 190)), width=rng.choice((1, 2, 3)))
        else:
            y = depth if side == "t" else h - 1 - depth
            x = t * w
            d.line([(x, y), (x + ln, y + rng.uniform(-2, 2))], fill=(255, 250, 240, rng.randint(60, 190)), width=rng.choice((1, 2, 3)))
    for cx, cy in ((0, 0), (w, 0), (0, h), (w, h)):
        for _ in range(int(14 * amount)):
            r = rng.uniform(2, 9)
            x, y = cx + rng.uniform(-22, 22), cy + rng.uniform(-22, 22)
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 250, 240, rng.randint(90, 210)))
    im.alpha_composite(layer.filter(ImageFilter.GaussianBlur(0.6)))
    noise = np.random.default_rng(seed).normal(0, 5, (h, w, 1))
    arr = np.asarray(im).astype(np.float32)
    arr[..., :3] = np.clip(arr[..., :3] + noise, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def barcode(seed, size=(230, 110)):
    rng = random.Random(seed)
    im = Image.new("RGBA", size, (255, 255, 255, 255))
    d = ImageDraw.Draw(im)
    x = 12
    while x < size[0] - 12:
        w = rng.choice((2, 2, 3, 4, 6))
        d.rectangle([x, 10, x + w - 1, size[1] - 30], fill=(0, 0, 0, 255))
        x += w + rng.choice((2, 3, 4))
    digits = "".join(str(rng.randint(0, 9)) for _ in range(12))
    d.text((size[0] / 2, size[1] - 16), " ".join(digits), font=font("body", 15), fill=(0, 0, 0, 255), anchor="mm")
    return im


# --------------------------------------------------------------------------- the six faces

def build_faces(spec, base):
    def load(p):
        return Image.open(p if os.path.isabs(p) else os.path.join(base, p)).convert("RGBA")
    name = spec["name"]
    icon = load(spec["icon"])
    pal = [hexc(c) for c in spec["palette"]] if spec.get("palette") else palette_from(icon)
    P, S2, A = pal[0], pal[1], pal[2]
    deep = mix(mix(P, INK, 0.72), S2, 0.12)
    light_ink = (255, 252, 244)
    seed = int(hashlib.md5(name.encode()).hexdigest()[:8], 16)
    publisher = spec.get("publisher", "").upper()
    year = spec.get("year", "")

    # ---------------- front
    f = gradient((FW, FH), shade(S2, 0.08), mix(S2, deep, 0.78)).convert("RGBA")
    sunburst(f, (FW // 2, 860), shade(S2, 0.55), alpha=46)
    halftone(f, deep, 1040, FH + 40, alpha=110)
    d = ImageDraw.Draw(f)
    d.rectangle([0, 0, FW, 92], fill=(*INK, 255))
    d.rectangle([0, 92, FW, 100], fill=(*A, 255))
    if publisher:
        d.text((40, 46), publisher, font=font("heavy", 38), fill=light_ink, anchor="lm")
    d.text((FW - 40, 46), "THE APP  •  BOXED EDITION", font=font("heavy", 26), fill=A, anchor="rm")
    # hero art: the icon as a fat tilted sticker
    art = load(spec["art"]) if spec.get("art") else None
    if art is None:
        ic = rounded(icon.resize((560, 560), Image.LANCZOS), 124)
        ic = framed(ic, 18, light_ink, 124)
        paste_rot(f, ic, (FW // 2 - 20, 900), 6)
    else:
        k = min(760 / art.width, 720 / art.height)
        paste_rot(f, art.resize((int(art.width * k), int(art.height * k)), Image.LANCZOS), (FW // 2, 900), 0)
    # title
    if spec.get("logo"):
        lg = load(spec["logo"])
        k = min(1040 / lg.width, 330 / lg.height)
        lg = lg.resize((int(lg.width * k), int(lg.height * k)), Image.LANCZOS)
        paste_rot(f, lg, (FW // 2, 310), 0)
    else:
        tf = fit_font("title", name.upper(), 1040, 330, 90)
        chunky(f, (FW // 2, 300), name.upper(), tf, fill=light_ink, outline=INK, depth=14, depth_col=mix(P, INK, 0.35), stroke=10)
    if spec.get("sticker"):
        paste_rot(f, burst_sticker(spec["sticker"], A, INK), (FW - 215, 610), -14)
    # tagline ribbon and feature strip
    d = ImageDraw.Draw(f)
    if spec.get("tagline"):
        tf = fit_font("heavy", spec["tagline"].upper(), 980, 54)
        tw = tf.getlength(spec["tagline"].upper())
        rb = Image.new("RGBA", (int(tw) + 120, 96), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rb)
        rd.polygon([(0, 0), (rb.width, 0), (rb.width - 34, 48), (rb.width, 96), (0, 96), (34, 48)], fill=(*P, 255), outline=(*INK, 255), width=5)
        rd.text((rb.width / 2, 46), spec["tagline"].upper(), font=tf, fill=INK if lum(P) > 140 else light_ink, anchor="mm")
        paste_rot(f, rb, (FW // 2, 1262), 2)
    d = ImageDraw.Draw(f)
    d.rectangle([0, FH - 128, FW, FH], fill=(*INK, 255))
    d.rectangle([0, FH - 136, FW, FH - 128], fill=(*A, 255))
    feats = [x for x in spec.get("features", [])][:3]
    x0 = 40
    if spec.get("age"):
        d.rounded_rectangle([40, FH - 108, 150, FH - 22], 10, fill=light_ink)
        d.text((95, FH - 76), spec["age"], font=font("title", 50), fill=INK, anchor="mm")
        d.text((95, FH - 38), "AGES", font=font("heavy", 15), fill=INK, anchor="mm")
        x0 = 190
    if feats:
        short = [x.split(":")[0].split(",")[0].strip().upper() for x in feats]
        txt = "   •   ".join(short)
        d.text((x0 + (FW - 40 - x0) / 2, FH - 64), txt, font=fit_font("heavy", txt, FW - 40 - x0, 34), fill=light_ink, anchor="mm")
    front = wear(f, seed)

    # ---------------- back
    b = gradient((FW, FH), mix(S2, deep, 0.55), deep).convert("RGBA")
    halftone(b, shade(S2, 0.2), -40, 420, alpha=40)
    d = ImageDraw.Draw(b)
    head = (spec.get("tagline") or name).upper()
    hf = fit_font("title", head, FW - 120, 120, 50)
    chunky(b, (60, 110), head, hf, fill=A, outline=INK, depth=8, stroke=6, anchor="lm")
    y = 200
    if spec.get("blurb"):
        bf = font("body", 33)
        for ln in wrap(spec["blurb"], bf, FW - 120)[:6]:
            d.text((60, y), ln, font=bf, fill=light_ink)
            y += 46
    shots = [load(p) for p in spec.get("screenshots", [])][:3]
    if shots:
        n = len(shots)
        sw = min(330, (FW - 120) // n - 30)
        for i, sh in enumerate(shots):
            k = sw / sh.width
            card = framed(rounded(sh.resize((sw, int(sh.height * k)), Image.LANCZOS), 26), 10, light_ink, 26)
            if card.height > 640:
                card = card.crop((0, 0, card.width, 640))
            cx = FW / 2 + (i - (n - 1) / 2) * (sw + 44)
            paste_rot(b, card, (cx, 800 + (16 if i % 2 else -10)), (-5, 3, -3)[i % 3] * (1 if n > 1 else 0))
    d = ImageDraw.Draw(b)
    y = 1165
    ff = font("body", 30)
    for ft in spec.get("features", [])[:4]:
        d.polygon([(74, y + 8), (86, y + 20), (74, y + 32), (62, y + 20)], fill=A)
        d.text((108, y), wrap(ft, ff, 640)[0], font=ff, fill=light_ink)
        y += 46
    d.rounded_rectangle([FW - 440, 1168, FW - 60, 1340], 12, outline=light_ink, width=3)
    d.text((FW - 420, 1182), "SYSTEM REQUIREMENTS", font=font("heavy", 22), fill=A)
    rq = spec.get("requirements", "A phone. That is all.")
    for i, ln in enumerate(wrap(rq, font("body", 24), 340)[:3]):
        d.text((FW - 420, 1220 + i * 32), ln, font=font("body", 24), fill=light_ink)
    b.alpha_composite(barcode(seed), (FW - 290, FH - 138))
    small = f"© {year} {publisher}. Packaging for fun. No box was manufactured.".strip()
    d.text((60, FH - 52), small, font=font("body", 20), fill=mix(light_ink, deep, 0.35))
    if publisher:
        d.text((60, FH - 100), publisher, font=font("heavy", 34), fill=light_ink)
    back = wear(b, seed + 1)

    # ---------------- spine (used for both sides), top and bottom
    def spine(flip):
        s = gradient((FD, FH), shade(S2, 0.04), mix(S2, deep, 0.8)).convert("RGBA")
        sd = ImageDraw.Draw(s)
        sd.rectangle([0, 0, FD, 92], fill=(*INK, 255))
        sd.rectangle([0, 92, FD, 100], fill=(*A, 255))
        ic = framed(rounded(icon.resize((180, 180), Image.LANCZOS), 40), 8, light_ink, 40)
        s.alpha_composite(ic, ((FD - ic.width) // 2, 140))
        tf = fit_font("title", name.upper(), 900, 190, 60)
        txt = Image.new("RGBA", (980, FD), (0, 0, 0, 0))
        chunky(txt, (490, FD // 2 - 6), name.upper(), tf, fill=light_ink, outline=INK, depth=8, depth_col=mix(P, INK, 0.35), stroke=7)
        txt = txt.rotate(-90 if not flip else 90, expand=True)
        s.alpha_composite(txt, (0, 370))
        sd = ImageDraw.Draw(s)
        sd.rectangle([0, FH - 128, FD, FH], fill=(*INK, 255))
        if publisher:
            pf = fit_font("heavy", publisher, FD - 40, 34)
            sd.text((FD // 2, FH - 64), publisher, font=pf, fill=light_ink, anchor="mm")
        return wear(s, seed + (2 if flip else 3), 0.6)

    def cap(k):
        t = Image.new("RGBA", (FW, FD), (*mix(S2, deep, 0.5 + 0.3 * k), 255))
        td = ImageDraw.Draw(t)
        tf = fit_font("title", name.upper(), FW - 400, 150, 50)
        td.text((FW // 2, FD // 2), name.upper(), font=tf, fill=(*mix(light_ink, deep, 0.15), 255), anchor="mm")
        return wear(t, seed + 4 + k, 0.6)

    return {"front": front, "back": back, "left": spine(False), "right": spine(True), "top": cap(0), "bottom": cap(1), "palette": pal}


# --------------------------------------------------------------------------- 3D

def homography(dst, src):
    """Coefficients for PIL: maps output points (dst quad) back to texture points (src quad)."""
    A, B = [], []
    for (x, y), (u, v) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); B.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); B.append(v)
    return np.linalg.solve(np.array(A, dtype=np.float64), np.array(B, dtype=np.float64)).tolist()


def hull(points):
    pts = sorted(set((round(x, 3), round(y, 3)) for x, y in points))
    if len(pts) < 3:
        return pts

    def half(seq):
        out = []
        for p in seq:
            while len(out) >= 2 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(p)
        return out
    lo, up = half(pts), half(reversed(pts))
    return lo[:-1] + up[:-1]


BG = {"studio": ((126, 98, 176), (34, 22, 62)), "paper": ((250, 248, 251), (226, 220, 232)), "sunset": ((250, 170, 120), (70, 30, 80))}


def backdrop(size, theme):
    w, h = size
    inner, outer = BG[theme]
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.sqrt(((xx - w / 2) / (w * 0.62)) ** 2 + ((yy - h * 0.46) / (h * 0.62)) ** 2)
    t = np.clip(d, 0, 1)[..., None] ** 1.4
    arr = np.array(inner)[None, None] * (1 - t) + np.array(outer)[None, None] * t

    return Image.fromarray(arr.astype(np.uint8)).convert("RGBA")


def _camera(yaw, pitch, W, H, bob=0.0):
    """The turntable and the lens: world() spins the box, view() tilts the camera, proj() lands on the canvas."""
    a, e = math.radians(yaw), math.radians(pitch)
    ca, sa, ce, se = math.cos(a), math.sin(a), math.cos(e), math.sin(e)
    dist, focal = 4.2, 2.5 * W

    def world(p):
        x, y, z = p
        x, z = x * ca + z * sa, -x * sa + z * ca
        return x, y + bob, z

    def view(p):
        x, y, z = p
        y, z = y * ce - z * se, y * se + z * ce
        return x, y, z

    def proj(p):
        x, y, z = view(p)
        k = focal / (dist - z)
        return W / 2 + x * k, H * 0.5 - y * k
    return world, view, proj


def corners_2d(yaw, size, pitch=17.0):
    """Where the eight corners of the box land in a frame of the given size."""
    world, _, proj = _camera(yaw, pitch, size, size)
    X, Y, Z = FW / FH / 2, 0.5, FD / FH / 2
    return [proj(world((sx * X, sy * Y, sz * Z))) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]


def render(faces, yaw, size=640, theme="studio", pitch=17.0, ss=2, bob=0.0):
    """One frame of the box turned by yaw degrees (0 shows the front)."""
    W = H = size * ss
    w, h, dp = FW / FH, 1.0, FD / FH
    X, Y, Z = w / 2, h / 2, dp / 2
    quads = {   # corners in texture order: top-left, top-right, bottom-right, bottom-left
        "front": [(-X, Y, Z), (X, Y, Z), (X, -Y, Z), (-X, -Y, Z)],
        "back": [(X, Y, -Z), (-X, Y, -Z), (-X, -Y, -Z), (X, -Y, -Z)],
        "right": [(X, Y, Z), (X, Y, -Z), (X, -Y, -Z), (X, -Y, Z)],
        "left": [(-X, Y, -Z), (-X, Y, Z), (-X, -Y, Z), (-X, -Y, -Z)],
        "top": [(-X, Y, -Z), (X, Y, -Z), (X, Y, Z), (-X, Y, Z)],
        "bottom": [(-X, -Y, Z), (X, -Y, Z), (X, -Y, -Z), (-X, -Y, -Z)],
    }
    world, view, proj_raw = _camera(yaw, pitch, W, H, bob)
    dist = 4.2

    out = backdrop((W, H), theme)
    # soft shadow: the box's outline pushed along the light onto the floor
    L = (0.95, -1.0, -0.55)
    floor_y = -Y
    sh_pts = []
    for q in ("top", "bottom"):
        for p in quads[q]:
            x, y, z = world(p)
            t = (y - floor_y) / -L[1]
            sh_pts.append((x + L[0] * t, floor_y, z + L[2] * t))
    pool = Image.new("L", (W, H), 0)
    ring = [proj_raw((math.cos(t / 48 * math.tau) * 1.25, floor_y, math.sin(t / 48 * math.tau) * 1.25)) for t in range(48)]
    ImageDraw.Draw(pool).polygon(ring, fill=255)
    pool = pool.filter(ImageFilter.GaussianBlur(W / 22)).point(lambda v: v * 70 // 255)
    out.paste((255, 244, 250, 255) if theme != "paper" else (255, 255, 255, 255), (0, 0), pool)
    poly = hull([proj_raw(p) for p in sh_pts])
    sh = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sh).polygon(poly, fill=255)
    dark = 0.62 if theme != "paper" else 0.30
    soft = sh.filter(ImageFilter.GaussianBlur(W / 34)).point(lambda v: int(v * dark))
    contact = Image.new("L", (W, H), 0)
    ImageDraw.Draw(contact).polygon(hull([proj_raw(world(p)) for p in quads["bottom"]]), fill=255)
    contact = contact.filter(ImageFilter.GaussianBlur(W / 110)).point(lambda v: int(v * dark * 0.9))
    out.paste((8, 4, 18, 255), (0, 0), ImageChops.lighter(soft, contact))

    light = (-0.45, 0.55, 0.70)
    ln = math.sqrt(sum(c * c for c in light))
    light = tuple(c / ln for c in light)
    order = []
    for name, q in quads.items():
        pts = [world(p) for p in q]
        vp = [view(p) for p in pts]
        cx, cy, cz = (sum(p[i] for p in vp) / 4 for i in range(3))
        u = [vp[1][i] - vp[0][i] for i in range(3)]
        v = [vp[3][i] - vp[0][i] for i in range(3)]
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        nl = math.sqrt(sum(c * c for c in n)) or 1
        n = tuple(-c / nl for c in n)
        facing = n[0] * (0 - cx) + n[1] * (0 - cy) + n[2] * (dist - cz)
        if facing <= 0.02:
            continue
        order.append((cz, name, [proj_raw(p) for p in pts], n))
    for cz, name, quad, n in sorted(order):
        tex = faces[name]
        k = 0.70 + 0.44 * max(0.0, n[0] * light[0] + n[1] * light[1] + n[2] * light[2])
        t = ImageEnhance.Brightness(tex.convert("RGB")).enhance(min(k, 1.12))
        if name in ("front", "back"):               # shrink-wrap glare: a soft band that slides across as the box turns
            gx = (n[0] * 2.4 + 0.5) * tex.width
            g = Image.new("L", tex.size, 0)
            gd = ImageDraw.Draw(g)
            gd.polygon([(gx - 150, 0), (gx + 110, 0), (gx - 190, tex.height), (gx - 450, tex.height)], fill=120)
            gd.polygon([(gx + 170, 0), (gx + 220, 0), (gx - 80, tex.height), (gx - 130, tex.height)], fill=90)
            g = g.filter(ImageFilter.GaussianBlur(26))
            t = Image.composite(Image.new("RGB", tex.size, (255, 255, 255)), t, g.point(lambda v: v * 2 // 5))
        # pre-shrink the texture close to its on-screen size so the warp does not shimmer
        ext = max(max(p[0] for p in quad) - min(p[0] for p in quad), max(p[1] for p in quad) - min(p[1] for p in quad))
        sc = min(1.0, max(0.15, 1.6 * ext / max(tex.size)))
        if sc < 1:
            t = t.resize((max(2, int(tex.width * sc)), max(2, int(tex.height * sc))), Image.LANCZOS)
        src = [(0, 0), (t.width, 0), (t.width, t.height), (0, t.height)]
        warped = t.transform((W, H), Image.PERSPECTIVE, homography(quad, src), Image.BICUBIC)
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).polygon(quad, fill=255)
        out.paste(warped, (0, 0), mask)
        ImageDraw.Draw(out).line(quad + quad[:1], fill=(255, 250, 240, 255) if k > 0.8 else (40, 30, 60, 255), width=max(1, ss))
    return out.resize((size, size), Image.LANCZOS).convert("RGB")


def spin(faces, frames=96, size=640, theme="studio", start=-28.0):
    out = []
    for i in range(frames):
        t = i / frames
        out.append(render(faces, start + 360 * t, size, theme, bob=0.012 * math.sin(t * math.tau * 2)))
    return out


def save_gif(frames, path, fps):
    step = max(1, len(frames) // 12)
    sample = Image.new("RGB", (frames[0].width * len(frames[::step]), frames[0].height))
    for i, f in enumerate(frames[::step]):
        sample.paste(f, (i * f.width, 0))
    pal = sample.quantize(255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    ims = [f.quantize(palette=pal, dither=Image.Dither.FLOYDSTEINBERG) for f in frames]
    ims[0].save(path, save_all=True, append_images=ims[1:], duration=round(1000 / fps), loop=0, disposal=1)


def save_mp4(frames, path, fps, loops=2):
    ff = shutil.which("ffmpeg")
    if not ff:
        raise SystemExit("ffmpeg not found: write a .gif instead")
    with tempfile.TemporaryDirectory() as tmp:
        n = 0
        for _ in range(loops):
            for f in frames:
                f.save(os.path.join(tmp, f"{n:05d}.png"))
                n += 1
        subprocess.run([ff, "-y", "-loglevel", "error", "-framerate", str(fps), "-i", os.path.join(tmp, "%05d.png"),
                        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-pix_fmt", "yuv420p", "-crf", "17", path], check=True)

# --------------------------------------------------------------------------- from an App Store link

LOOKUP = "https://itunes.apple.com/lookup"


def parse_app_ref(ref):
    """An App Store URL or a bare numeric id -> (id, country)."""
    m = re.search(r"id(\d{5,})", ref) or re.fullmatch(r"(\d{5,})", ref.strip())
    if not m:
        raise SystemExit("that does not look like an App Store link: expected .../id123456789 or a numeric id")
    c = re.search(r"apps\.apple\.com/([a-z]{2})/", ref)
    return m.group(1), (c.group(1) if c else "us")


def _sentence_cut(text, limit):
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for mark in (". ", "! ", "? "):
        i = cut.rfind(mark)
        if i > limit * 0.4:
            return cut[:i + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:") + "."


def spec_from_app(r):
    """Turn one iTunes lookup result into a box spec. Only facts from the listing, nothing invented."""
    full = re.sub(r"[\u2122\u00ae\u00a9\u2120]", "", r.get("trackName") or "App").strip()   # no trademark signs in display type
    name, tagline = full, ""
    for sep in (" - ", " – ", " — ", ": ", " | "):
        if sep in full:
            name, tagline = (x.strip() for x in full.split(sep, 1))
            break
    desc = (r.get("description") or "").replace("\r", "")
    paras = [x.strip() for x in desc.split("\n") if x.strip()]
    if not tagline:
        first = re.split(r"(?<=[.!?])\s", paras[0])[0] if paras else ""
        tagline = first.rstrip(".!") if 0 < len(first) <= 44 else (r.get("primaryGenreName") or "")
    feats = []
    for ln in paras:
        t = re.sub(r"^[^A-Za-z0-9]+", "", ln).strip()          # drop bullets, dashes, emoji
        if 6 <= len(t) <= 38 and not t.endswith((".", ":", "!", "?")) and t.lower() != tagline.lower() and t not in feats:
            feats.append(t)
    if len(feats) < 3:
        feats += [g for g in r.get("genres", []) if g not in feats]
    langs = len(r.get("languageCodesISO2A") or [])
    year = (r.get("releaseDate") or "")[:4]
    if langs >= 5:
        sticker = f"{langs}\nLANGUAGES"
    elif r.get("price") in (0, 0.0, "0", "0.00") or str(r.get("formattedPrice", "")).lower() == "free":
        sticker = "FREE\nDOWNLOAD"
    else:
        sticker = f"{year}\nRELEASE" if year else ""
    body = [x for x in paras if len(x) > 60] or paras
    req = "iPhone"
    if r.get("minimumOsVersion"):
        req += f" with iOS {r['minimumOsVersion']} or later"
    try:
        req += f". {max(1, round(int(r['fileSizeBytes']) / 1e6))} MB of free space."
    except (KeyError, TypeError, ValueError):
        req += "."
    spec = {"name": name[:28], "tagline": tagline[:44], "publisher": (r.get("sellerName") or r.get("artistName") or "")[:26],
            "icon": "icon.png", "blurb": _sentence_cut(body[0], 230) if body else "", "features": feats[:4], "requirements": req}
    if year:
        spec["year"] = int(year)
    if sticker:
        spec["sticker"] = sticker
    if r.get("trackContentRating"):
        spec["age"] = r["trackContentRating"]
    if r.get("trackViewUrl"):
        spec["source"] = r["trackViewUrl"].split("?")[0]
    return spec


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "bigbox/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _sized(url, size):
    """App Store image URLs end in a size like /512x512bb.jpg: ask for the size we want instead."""
    return re.sub(r"/\d+x\d+[a-z]*\.(jpg|jpeg|png|webp)$", f"/{size}", url)


def fetch_app(ref, out_dir, get=_get):
    """Download an app's public listing (icon, up to three screenshots, text) and write out_dir/box.json."""
    app_id, country = parse_app_ref(ref)
    try:
        data = json.loads(get(f"{LOOKUP}?{urllib.parse.urlencode({'id': app_id, 'country': country})}"))
    except OSError as err:
        raise SystemExit(f"could not reach the App Store ({err}). Check the connection, or write box.json by hand.")
    if not data.get("results"):
        raise SystemExit(f"the App Store has no app with id {app_id} in the '{country}' store")
    r = data["results"][0]
    os.makedirs(out_dir, exist_ok=True)

    def grab(url, big, name):
        for u in (_sized(url, big), url):
            try:
                im = Image.open(io.BytesIO(get(u)))
                im.convert("RGBA").save(os.path.join(out_dir, name))
                return True
            except Exception:
                continue
        return False
    art = r.get("artworkUrl512") or r.get("artworkUrl100")
    if not art or not grab(art, "1024x1024bb.png", "icon.png"):
        raise SystemExit("could not download the app icon")
    spec = spec_from_app(r)
    shots = []
    for i, u in enumerate((r.get("screenshotUrls") or r.get("ipadScreenshotUrls") or [])[:3]):
        if grab(u, "600x1300bb.jpg", f"shot{i + 1}.png"):
            shots.append(f"shot{i + 1}.png")
    if shots:
        spec["screenshots"] = shots
    path = os.path.join(out_dir, "box.json")
    with open(path, "w") as f:
        json.dump(spec, f, indent=2, ensure_ascii=False)
    return path


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "app"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Put an app in a 90s big box and spin it.")
    ap.add_argument("spec", help="box.json, or an App Store link or numeric app id")
    ap.add_argument("--dir", help="where to put the fetched app's files (default: ./box-<id>)")
    ap.add_argument("out", nargs="*", help=".mp4 .gif .png, any mix (default: box.png and box.mp4 next to the box.json)")
    ap.add_argument("--flat", help="save the flat front cover here")
    ap.add_argument("--flat-back", help="save the flat back cover here")
    ap.add_argument("--theme", choices=list(BG), default="studio")
    ap.add_argument("--size", type=int, default=640)
    ap.add_argument("--seconds", type=float, default=6.0)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--yaw", type=float, default=-28.0, help="angle of the still, and where the loop starts")
    a = ap.parse_args(argv)
    if not os.path.exists(a.spec) and (a.spec.startswith("http") or re.fullmatch(r"(id)?\d{5,}", a.spec.strip())):
        out_dir = a.dir or f"box-{parse_app_ref(a.spec)[0]}"
        a.spec = fetch_app(a.spec, out_dir)
        print("fetched the listing into", out_dir, "- edit", a.spec, "to change the copy")
    if not os.path.exists(a.spec):
        raise SystemExit(f"no such file: {a.spec}. Pass a box.json or an App Store link.")
    with open(a.spec) as f:
        spec = json.load(f)
    faces = build_faces(spec, os.path.dirname(os.path.abspath(a.spec)))
    if a.flat:
        faces["front"].convert("RGB").save(a.flat); print("wrote", a.flat)
    if a.flat_back:
        faces["back"].convert("RGB").save(a.flat_back); print("wrote", a.flat_back)
    outs = list(a.out)
    if not outs and not (a.flat or a.flat_back):
        # nothing asked for: give a still and a video next to the box.json
        base = os.path.join(os.path.dirname(os.path.abspath(a.spec)), "box")
        video = ".mp4" if shutil.which("ffmpeg") else ".gif"
        if video == ".gif":
            print("ffmpeg not found, making a GIF instead of an MP4")
        outs = [base + ".png", base + video]
    loop = None
    for out in outs:
        ext = os.path.splitext(out)[1].lower()
        if ext == ".png":
            render(faces, a.yaw, a.size, a.theme, ss=3).save(out)
        elif ext in (".gif", ".mp4"):
            if loop is None:
                loop = spin(faces, max(2, round(a.seconds * a.fps)), a.size, a.theme, a.yaw)
            save_gif(loop, out, a.fps) if ext == ".gif" else save_mp4(loop, out, a.fps)
        else:
            raise SystemExit(f"unknown output type {ext!r}: use .mp4, .gif or .png")
        print("wrote", out)


if __name__ == "__main__":
    main()
