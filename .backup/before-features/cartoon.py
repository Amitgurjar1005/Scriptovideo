#!/usr/bin/env python3
"""
cartoon - turn a dialogue script into an animated cartoon MP4.

Script format:

    title: Ravi Gets a Ticket            (optional title card, read by the narrator)
    language: en-IN                      (voices are picked from this language; default en-US)
    narrator: en-IN-NeerjaNeural         (optional narrator voice)
    character: RAVI, man, shirt=blue, skin=tan
    character: PRIYA, woman, shirt=pink, voice=en-IN-NeerjaNeural

    scene: street                        (background; optional extra cast: scene: park, RAVI, PRIYA)
    NARRATOR: One sunny morning...       (or any line without "NAME:")
    RAVI: (happy) What a lovely day! (wave)
    PRIYA: (surprised) Look at that sign!

Character types : man, woman, boy, girl, grandpa, grandma, officer
Backgrounds     : park, street, parking, city, office, home, classroom, night
Expressions     : (happy) (sad) (angry) (surprised) (think) (laugh)
Actions         : (wave) (jump) (point)
Options         : shirt= pants= skin= hair= voice= pitch=+10Hz rate=-10%
"""
import argparse
import asyncio
import math
import os
import random
import re
import shutil
import unicodedata
import subprocess
import sys
import tempfile
import wave
import zlib

import numpy as np
from PIL import Image, ImageDraw

import script2video as s2v

SR = 24000                 # audio sample rate
FPS = 24
SS = 2                     # supersampling for smooth edges
SIZES = {"720p": (1280, 720), "1080p": (1920, 1080), "vertical": (1080, 1920)}
FLOOR = 0.94               # feet line, fraction of height

COLORS = {
    "red": (220, 60, 60), "blue": (59, 130, 246), "green": (34, 160, 90), "yellow": (245, 200, 40),
    "orange": (245, 140, 40), "purple": (140, 80, 200), "pink": (236, 110, 170), "teal": (20, 170, 170),
    "white": (245, 245, 245), "black": (45, 45, 50), "gray": (130, 135, 145), "grey": (130, 135, 145),
    "brown": (120, 80, 50), "navy": (35, 50, 95), "maroon": (128, 30, 50), "khaki": (190, 170, 120),
}
SKINS = {"light": (255, 224, 196), "medium": (238, 194, 155), "tan": (210, 155, 110),
         "brown": (165, 110, 72), "dark": (115, 74, 48)}
HAIRS = {"black": (40, 32, 30), "brown": (105, 62, 32), "blonde": (232, 196, 100),
         "red": (180, 72, 32), "gray": (185, 185, 192), "white": (236, 236, 236)}
TYPES = {
    "man":     dict(h=0.60, male=True,  kid=False, old=False, hair="black", shirt="blue",   pants="navy",  skin="medium"),
    "woman":   dict(h=0.57, male=False, kid=False, old=False, hair="brown", shirt="pink",   pants="navy",  skin="light"),
    "boy":     dict(h=0.45, male=True,  kid=True,  old=False, hair="black", shirt="orange", pants="blue",  skin="tan"),
    "girl":    dict(h=0.43, male=False, kid=True,  old=False, hair="brown", shirt="purple", pants="pink",  skin="medium"),
    "grandpa": dict(h=0.56, male=True,  kid=False, old=True,  hair="gray",  shirt="brown",  pants="gray",  skin="light"),
    "grandma": dict(h=0.53, male=False, kid=False, old=True,  hair="gray",  shirt="teal",   pants="gray",  skin="tan"),
    "officer": dict(h=0.61, male=True,  kid=False, old=False, hair="black", shirt="navy",   pants="navy",  skin="brown"),
}
VOICE_TWEAK = {"boy": ("+22Hz", "+5%"), "girl": ("+18Hz", "+5%"), "grandpa": ("-8Hz", "-10%"),
               "grandma": ("-4Hz", "-10%")}
EXPRESSIONS = ("happy", "sad", "angry", "surprised", "think", "laugh")
ACTIONS = ("wave", "jump", "point")
BACKGROUNDS = ("park", "street", "parking", "city", "office", "home", "classroom", "night",
               "hospital", "shop", "kitchen", "restaurant", "village", "beach", "forest", "busstop")
HEADER_KEYS = ("title", "language", "narrator", "character", "scene", "voice", "style")
OUTLINE = (45, 38, 45)


# =========================================================================== parsing
def _color(v, table, default):
    v = (v or "").strip().lower()
    if re.match(r"^#?[0-9a-f]{6}$", v):
        v = v.lstrip("#")
        return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    return table.get(v, table.get(default) if isinstance(default, str) else default)


def _make_character(name, ctype, opts):
    ctype = ctype if ctype in TYPES else "man"
    base = TYPES[ctype]
    return {
        "name": name, "type": ctype, **base,
        "shirt": _color(opts.get("shirt"), COLORS, base["shirt"]),
        "pants": _color(opts.get("pants"), COLORS, base["pants"]),
        "skin": _color(opts.get("skin"), SKINS, base["skin"]),
        "hair_c": _color(opts.get("hair"), HAIRS, base["hair"]),
        "voice": opts.get("voice"), "pitch": opts.get("pitch"), "rate": opts.get("rate"),
        "phase": (zlib.crc32(name.encode()) % 1000) / 1000 * 4,
    }


def parse(text):
    plan = {"title": None, "language": "en-US", "narrator": None, "characters": {}, "scenes": [], "style": "story"}
    auto_types = ["man", "woman", "boy", "girl"]
    warnings = []

    def scene():
        if not plan["scenes"]:
            plan["scenes"].append({"bg": "park", "extra": [], "lines": [], "desc": ""})
        return plan["scenes"][-1]

    def char(name):
        key = name.upper()
        if key not in plan["characters"]:
            t = auto_types[len(plan["characters"]) % len(auto_types)]
            plan["characters"][key] = _make_character(key, t, {})
        return plan["characters"][key]

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z\u0900-\u097F][A-Za-z0-9\u0900-\u097F .'_-]{0,30}?)\s*:\s*(.*)$", line)
        key = m.group(1).strip().lower() if m else None
        val = m.group(2).strip() if m else ""
        if key == "style":
            plan["style"] = "poem" if val.lower().startswith("poem") else "story"
        elif key in ("title", "language") or (key == "narrator" and re.match(r"^[a-z]{2,3}-[A-Z]{2}-\w+Neural$", val)):
            plan[key] = val
        elif key == "character":
            parts = [p.strip() for p in val.split(",") if p.strip()]
            if not parts:
                continue
            name, ctype, opts = parts[0].upper(), "man", {}
            for p in parts[1:]:
                if "=" in p:
                    k, v = p.split("=", 1)
                    opts[k.strip().lower()] = v.strip()
                elif p.lower() in TYPES:
                    ctype = p.lower()
                elif "Neural" in p:
                    opts["voice"] = p
                else:
                    warnings.append("Unknown character option '%s' for %s" % (p, name))
            plan["characters"][name] = _make_character(name, ctype, opts)
        elif key == "scene":
            val, _, desc = val.partition("|")
            parts = [p.strip() for p in val.split(",") if p.strip()]
            bg = (parts[0].lower() if parts else "park")
            if bg not in BACKGROUNDS:
                warnings.append("Unknown scene '%s', using park" % bg)
                bg = "park"
            plan["scenes"].append({"bg": bg, "extra": [p.upper() for p in parts[1:]], "lines": [],
                                   "desc": desc.strip()})
        else:
            speaker = None
            body = line
            if m and key != "narrator":
                speaker = m.group(1).strip().upper()
                body = val
            elif m and key == "narrator":
                body = val
            tags = [t.strip().lower() for t in re.findall(r"\(([^)]*)\)", body)]
            spoken = " ".join(re.sub(r"\([^)]*\)", " ", body).split())
            expr = next((t for t in tags if t in EXPRESSIONS), None)
            actions = [t for t in tags if t in ACTIONS]
            if speaker:
                char(speaker)
            if spoken or speaker:
                scene()["lines"].append({"speaker": speaker, "text": spoken, "expr": expr, "actions": actions})
    for sc in plan["scenes"]:
        for n in sc["extra"]:
            char(n)
    plan["scenes"] = [s for s in plan["scenes"] if s["lines"] or s["extra"]]
    if not plan["scenes"]:
        raise ValueError("The script has no dialogue. Add lines like  RAVI: Hello there!")
    plan["warnings"] = warnings
    return plan


# =========================================================================== characters
_sprite_cache = {}


def draw_character(c, h_px, mouth=0, blink=False, expr=None, arm="rest", look=0, side=1):
    """Return (RGBA sprite, anchor_x, anchor_y) - anchor is the point between the feet."""
    key = (c["name"], h_px, mouth, blink, expr, arm, look, side)
    if key in _sprite_cache:
        return _sprite_cache[key]
    u = SS * h_px / 100.0
    Wc, Hc = int(96 * u), int(114 * u)
    img = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    ow = max(1, int(0.55 * u))

    def P(x, y):
        return ((x + 48) * u, (y + 12) * u)

    def box(x0, y0, x1, y1):
        a, b = P(x0, y0), P(x1, y1)
        return [a[0], a[1], b[0], b[1]]

    def ell(x, y, rx, ry, fill, outline=OUTLINE, width=None):
        d.ellipse(box(x - rx, y - ry, x + rx, y + ry), fill=fill, outline=outline,
                  width=ow if width is None else width)

    def line(pts, fill, w):
        d.line([P(*p) for p in pts], fill=fill, width=max(1, int(w * u)), joint="curve")
        for p in (pts[0], pts[-1]):
            r = w / 2.0
            d.ellipse(box(p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=fill)

    kid, old, male, t = c["kid"], c["old"], c["male"], c["type"]
    skin, shirt, pants, hair = c["skin"], c["shirt"], c["pants"], c["hair_c"]
    hr, hy = (15, 16) if kid else (12, 13)
    tt, tb = (32, 64) if kid else (27, 62)
    sw = 10 if kid else 11
    skin_dark = tuple(max(0, int(v * 0.85)) for v in skin)

    # --- long hair behind (woman / girl / grandma bun later)
    if t == "woman":
        d.rounded_rectangle(box(-hr - 2.5, hy - hr + 2, hr + 2.5, tt + 12), radius=hr * u,
                            fill=hair, outline=OUTLINE, width=ow)
    # --- legs and shoes
    leg_c = skin if not male else pants
    for sx in (-1, 1):
        x0 = sx * 4.5
        d.rounded_rectangle(box(x0 - 3.2, tb - 3, x0 + 3.2, 96), radius=2 * u, fill=leg_c,
                            outline=OUTLINE, width=ow)
        ell(x0 + sx * 1.2, 97.5, 5, 2.6, (50, 45, 50))
    # --- body
    if male:
        d.rounded_rectangle(box(-sw, tt, sw, tb + 2), radius=5 * u, fill=shirt, outline=OUTLINE, width=ow)
        d.rectangle(box(-sw + 0.5, tb - 2, sw - 0.5, tb + 1.5), fill=pants)
        d.line([P(-sw, tb - 2), P(sw, tb - 2)], fill=OUTLINE, width=ow)
        if t == "officer":
            # badge and tie
            d.polygon([P(-6.5, tt + 6), P(-4.5, tt + 9.5), P(-6.5, tt + 13), P(-8.5, tt + 9.5)],
                      fill=(245, 200, 60), outline=OUTLINE)
            d.polygon([P(-1.2, tt + 1), P(1.2, tt + 1), P(1.8, tt + 15), P(0, tt + 18), P(-1.8, tt + 15)],
                      fill=(30, 30, 40))
        else:
            d.polygon([P(-3.5, tt), P(0, tt + 4.5), P(3.5, tt)], fill=(250, 250, 250), outline=OUTLINE)
    else:
        d.polygon([P(-sw + 1, tt), P(sw - 1, tt), P(sw + 6, tb + 8), P(-sw - 6, tb + 8)],
                  fill=shirt, outline=OUTLINE, width=ow)
        d.rounded_rectangle(box(-sw + 1, tt, sw - 1, tt + 12), radius=4 * u, fill=shirt)
        d.line([P(-sw - 5.5, tb + 5.5), P(sw + 5.5, tb + 5.5)],
               fill=tuple(max(0, v - 35) for v in shirt), width=max(1, int(1.2 * u)))

    # --- arms
    sh_y = tt + 4
    L = (tb - 4) - sh_y
    for sx in (-1, 1):
        shoulder = (sx * (sw - 1.5), sh_y)
        acting = sx == side
        if acting and isinstance(arm, tuple) and arm[0] == "wave":
            a = math.radians(arm[1])
            hand = (shoulder[0] + sx * L * math.sin(a), shoulder[1] - L * math.cos(a))
            elbow = (shoulder[0] + sx * L * 0.55, shoulder[1] - L * 0.1)
            pts = [shoulder, elbow, hand]
        elif acting and arm == "point":
            hand = (shoulder[0] + sx * L * 1.05, shoulder[1] - 4)
            pts = [shoulder, hand]
        elif acting and arm == "think":
            hand = (sx * 4, hy + hr - 1)
            elbow = (shoulder[0] + sx * 7, shoulder[1] + 13)
            pts = [shoulder, elbow, hand]
        else:
            hand = (shoulder[0] + sx * 4, tb - 3)
            pts = [shoulder, hand]
        line(pts, OUTLINE, 6.4)
        line(pts, shirt, 5)
        ell(hand[0], hand[1], 2.8, 2.8, skin)

    # --- neck and head
    d.rectangle(box(-2.6, hy + hr - 4, 2.6, tt + 1), fill=skin_dark)
    for sx in (-1, 1):
        ell(sx * hr, hy + 1, 2.6, 3, skin)
    ell(0, hy, hr, hr, skin)

    # --- face
    ex, ey = 4.6 if not kid else 5.4, hy - 1
    erx, ery = (3.0, 3.6) if not kid else (3.5, 4.3)
    if expr == "surprised":
        erx, ery = erx * 1.15, ery * 1.25
    for sx in (-1, 1):
        cx = sx * ex
        if blink or expr == "laugh":
            if expr == "laugh":
                d.arc(box(cx - erx, ey - ery * 0.6, cx + erx, ey + ery * 0.9), 200, 340, fill=OUTLINE,
                      width=max(1, int(0.9 * u)))
            else:
                d.line([P(cx - erx, ey + 0.4), P(cx + erx, ey + 0.4)], fill=OUTLINE, width=max(1, int(0.9 * u)))
        else:
            ell(cx, ey, erx, ery, (255, 255, 255), width=max(1, int(0.45 * u)))
            pr = 1.5 if expr == "surprised" else 1.8
            ell(cx + look * 1.1, ey + 0.4, pr, pr * 1.1, (30, 30, 40), outline=None)
            ell(cx + look * 1.1 + 0.6, ey - 0.4, 0.5, 0.5, (255, 255, 255), outline=None)
        # eyebrows
        by = ey - ery - 1.6
        inner, outer = (sx * (ex - 2.6), sx * (ex + 2.6))
        if expr == "angry":
            yi, yo = by + 1.6, by - 0.6
        elif expr == "sad":
            yi, yo = by - 1.2, by + 0.8
        elif expr == "surprised":
            yi, yo = by - 1.4, by - 1.4
        elif expr == "think" and sx == side:
            yi, yo = by - 1.6, by - 1.6
        else:
            yi, yo = by, by - 0.3
        brow = hair if t not in ("grandpa", "grandma") else (120, 120, 125)
        d.line([P(inner, yi), P(outer, yo)], fill=brow if hair != (236, 236, 236) else OUTLINE,
               width=max(1, int(1.1 * u)))
    # nose
    ell(0, hy + 2.6, 1.3, 1.0, skin_dark, outline=None)
    # blush
    if kid or not male:
        for sx in (-1, 1):
            ell(sx * (ex + 2.4), hy + 4.4, 2.2, 1.3, (240, 120, 120, 110), outline=None)
    # mouth
    my = hy + 6.4
    if mouth > 0:
        mw, mh = 2.4 + mouth * 0.4, 0.9 + mouth * 1.25
        if expr == "surprised":
            mw = mh * 0.85
        ell(0, my + mh * 0.3, mw, mh, (110, 35, 45), width=max(1, int(0.5 * u)))
        if mouth >= 2:
            ell(0, my + mh * 0.3 + mh * 0.5, mw * 0.6, mh * 0.35, (230, 110, 120), outline=None)
    elif expr == "surprised":
        ell(0, my + 0.4, 1.4, 1.7, (110, 35, 45), width=max(1, int(0.5 * u)))
    elif expr == "sad":
        d.arc(box(-3.2, my, 3.2, my + 4), 200, 340, fill=OUTLINE, width=max(1, int(0.8 * u)))
    elif expr == "angry":
        d.line([P(-3, my + 0.8), P(3, my + 0.8)], fill=OUTLINE, width=max(1, int(0.8 * u)))
    elif expr in ("happy", "laugh"):
        d.chord(box(-4, my - 2.6, 4, my + 2.6), 0, 180, fill=(110, 35, 45), outline=OUTLINE,
                width=max(1, int(0.5 * u)))
    else:
        d.arc(box(-3, my - 2.4, 3, my + 1.4), 25, 155, fill=OUTLINE, width=max(1, int(0.8 * u)))
    # mustache for grandpa
    if t == "grandpa":
        for sx in (-1, 1):
            ell(sx * 2.4, hy + 4.3, 2.8, 1.3, hair, width=max(1, int(0.35 * u)))

    # --- hair (front)
    hb = box(-hr - 0.9, hy - hr - 1.4, hr + 0.9, hy + hr - (10 if not kid else 12))
    if t in ("man", "officer"):
        d.pieslice(hb, 172, 368, fill=hair, outline=OUTLINE, width=ow)
    elif t == "boy":
        d.pieslice(hb, 175, 365, fill=hair, outline=OUTLINE, width=ow)
        for i, x in enumerate((-8, -2, 4)):
            d.polygon([P(x - 3, hy - hr + 2), P(x + 1, hy - hr - 4.5), P(x + 4, hy - hr + 2)], fill=hair)
    elif t == "girl":
        for sx in (-1, 1):
            ell(sx * (hr + 3), hy + 1, 5, 6, hair)
            ell(sx * (hr + 0.5), hy - 5, 2.2, 2.2, (235, 70, 120))
        d.pieslice(hb, 170, 370, fill=hair, outline=OUTLINE, width=ow)
    elif t == "woman":
        d.pieslice(hb, 165, 375, fill=hair, outline=OUTLINE, width=ow)
        d.pieslice(box(-hr - 0.6, hy - hr - 1, 5, hy - 2), 180, 290, fill=hair)
    elif t == "grandpa":
        for sx in (-1, 1):
            ell(sx * (hr - 1.2), hy - 2.5, 3.2, 4.2, hair)
    elif t == "grandma":
        ell(0, hy - hr - 2.5, 5.5, 4.2, hair)
        d.pieslice(hb, 175, 365, fill=hair, outline=OUTLINE, width=ow)
    if old:
        for sx in (-1, 1):
            d.ellipse(box(sx * ex - 3.8, ey - 3.6, sx * ex + 3.8, ey + 3.6), outline=(60, 60, 70),
                      width=max(1, int(0.7 * u)))
        d.line([P(-ex + 3.8, ey), P(ex - 3.8, ey)], fill=(60, 60, 70), width=max(1, int(0.7 * u)))
    if t == "officer":
        cap = (30, 42, 85)
        d.rounded_rectangle(box(-hr - 1, hy - hr - 6, hr + 1, hy - hr + 4.5), radius=3 * u, fill=cap,
                            outline=OUTLINE, width=ow)
        d.polygon([P(-hr - 1.5, hy - hr + 3.5), P(hr + 4.5, hy - hr + 3.5), P(hr + 3, hy - hr + 6.5),
                   P(-hr - 1.5, hy - hr + 6)], fill=(20, 20, 28), outline=OUTLINE)
        ell(0, hy - hr - 1, 2.2, 2.2, (245, 200, 60))

    sprite = img.resize((Wc // SS, Hc // SS), Image.LANCZOS)
    result = (sprite, Wc // SS // 2, int(112 * u / SS))
    if len(_sprite_cache) > 3000:
        _sprite_cache.clear()
    _sprite_cache[key] = result
    return result


# =========================================================================== backgrounds
def _grad(d, W, y0, y1, top, bot):
    for y in range(int(y0), int(y1)):
        t = (y - y0) / max(1, (y1 - y0))
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))


def _tree(d, x, base, s):
    d.rectangle([x - 0.08 * s, base - s, x + 0.08 * s, base], fill=(120, 80, 45), outline=OUTLINE)
    for dx, dy, r in ((0, -1.25, 0.5), (-0.35, -0.95, 0.4), (0.35, -0.95, 0.4), (0, -0.8, 0.38)):
        d.ellipse([x + dx * s - r * s, base + dy * s - r * s, x + dx * s + r * s, base + dy * s + r * s],
                  fill=(70, 160, 70), outline=(40, 110, 50), width=max(1, int(s * 0.02)))


def _buildings(d, W, ground, top_min, top_max, rng, lit=False, palette=None):
    palette = palette or [(196, 160, 140), (170, 185, 205), (220, 200, 160), (180, 150, 170), (160, 190, 170)]
    x = -20
    while x < W:
        bw = rng.uniform(0.09, 0.16) * W
        top = rng.uniform(top_min, top_max)
        col = rng.choice(palette)
        d.rectangle([x, top, x + bw, ground], fill=col, outline=OUTLINE, width=2)
        wy = top + 0.03 * (ground - top) + 12
        while wy < ground - 40:
            wx = x + 14
            while wx < x + bw - 26:
                on = lit and rng.random() < 0.55
                d.rectangle([wx, wy, wx + 18, wy + 24], fill=(255, 220, 120) if on else
                            ((60, 70, 95) if lit else (210, 230, 245)))
                wx += 32
            wy += 40
        x += bw + rng.uniform(4, 18)


def _car(d, x, y, w, color):
    h = w * 0.32
    d.rounded_rectangle([x, y - h * 0.65, x + w, y], radius=int(h * 0.25), fill=color, outline=OUTLINE, width=3)
    d.rounded_rectangle([x + w * 0.2, y - h * 1.15, x + w * 0.75, y - h * 0.55], radius=int(h * 0.3),
                        fill=color, outline=OUTLINE, width=3)
    d.rectangle([x + w * 0.27, y - h * 1.0, x + w * 0.46, y - h * 0.65], fill=(190, 225, 245))
    d.rectangle([x + w * 0.5, y - h * 1.0, x + w * 0.68, y - h * 0.65], fill=(190, 225, 245))
    for wx in (0.22, 0.78):
        r = h * 0.28
        d.ellipse([x + w * wx - r, y - r, x + w * wx + r, y + r], fill=(35, 35, 40))
        d.ellipse([x + w * wx - r * 0.45, y - r * 0.45, x + w * wx + r * 0.45, y + r * 0.45], fill=(170, 170, 180))


def _sign_p(d, x, ground, s):
    d.rectangle([x - 0.04 * s, ground - 1.6 * s, x + 0.04 * s, ground], fill=(150, 150, 160), outline=OUTLINE)
    d.rounded_rectangle([x - 0.35 * s, ground - 2.25 * s, x + 0.35 * s, ground - 1.55 * s], radius=int(0.08 * s),
                        fill=(30, 100, 210), outline=(255, 255, 255), width=max(2, int(0.04 * s)))
    f = s2v._font("bold", int(0.55 * s))
    tw = d.textbbox((0, 0), "P", font=f)
    d.text((x - (tw[2] - tw[0]) / 2 - tw[0], ground - 2.2 * s), "P", font=f, fill=(255, 255, 255))


def make_background(name, W, H):
    W2, H2 = W * SS, H * SS
    img = Image.new("RGB", (W2, H2))
    d = ImageDraw.Draw(img, "RGBA")
    rng = random.Random(name)
    sky_top, sky_bot = (110, 185, 245), (215, 238, 255)
    clouds = name in ("park", "street", "parking", "city")
    if name == "park":
        hz = 0.62 * H2
        _grad(d, W2, 0, hz, sky_top, sky_bot)
        d.ellipse([0.82 * W2, 0.06 * H2, 0.82 * W2 + 0.12 * H2, 0.18 * H2], fill=(255, 215, 80))
        for cx, r in ((0.2, 0.5), (0.65, 0.6), (1.0, 0.45)):
            d.ellipse([cx * W2 - r * W2, hz - 0.12 * H2, cx * W2 + r * W2, hz + 0.3 * H2], fill=(130, 195, 105))
        _grad(d, W2, hz, H2, (110, 185, 85), (80, 150, 65))
        for x in (0.07, 0.28, 0.93):
            _tree(d, x * W2, hz + 0.08 * H2, 0.3 * H2)
        d.rounded_rectangle([0.5 * W2, hz + 0.02 * H2, 0.68 * W2, hz + 0.05 * H2], radius=6, fill=(150, 100, 60),
                            outline=OUTLINE, width=3)
        for x in (0.52, 0.66):
            d.rectangle([x * W2, hz + 0.05 * H2, x * W2 + 10, hz + 0.1 * H2], fill=(90, 60, 40))
        for _ in range(60):
            x, y = rng.uniform(0, W2), rng.uniform(hz + 0.12 * H2, H2)
            c = rng.choice([(255, 90, 110), (255, 220, 80), (250, 250, 250), (180, 120, 255)])
            d.ellipse([x, y, x + 10, y + 10], fill=c)
    elif name in ("street", "city"):
        hz = 0.55 * H2 if name == "street" else 0.66 * H2
        _grad(d, W2, 0, hz, sky_top, sky_bot)
        _buildings(d, W2, hz, 0.08 * H2 if name == "city" else 0.18 * H2,
                   0.3 * H2 if name == "city" else 0.36 * H2, rng)
        if name == "street":
            d.rectangle([0, hz, W2, hz + 0.13 * H2], fill=(75, 78, 85))
            for x in range(0, W2, 160):
                d.rectangle([x, hz + 0.062 * H2, x + 80, hz + 0.07 * H2], fill=(250, 250, 250))
            _car(d, 0.55 * W2, hz + 0.1 * H2, 0.2 * W2, (220, 60, 60))
            d.rectangle([0, hz + 0.13 * H2, W2, hz + 0.145 * H2], fill=(150, 150, 155))
            _grad(d, W2, hz + 0.145 * H2, H2, (205, 205, 200), (180, 180, 175))
            for x in range(0, W2, 220):
                d.line([(x, hz + 0.145 * H2), (x - 120, H2)], fill=(160, 160, 158), width=3)
            _sign_p(d, 0.06 * W2, hz + 0.2 * H2, 0.14 * H2)
        else:
            _grad(d, W2, hz, H2, (215, 205, 190), (190, 178, 160))
            for x in range(0, W2, 200):
                d.line([(x, hz), (x - 150, H2)], fill=(175, 165, 150), width=3)
            _tree(d, 0.9 * W2, hz + 0.06 * H2, 0.25 * H2)
    elif name == "parking":
        hz = 0.45 * H2
        _grad(d, W2, 0, hz, sky_top, sky_bot)
        _buildings(d, W2, hz, 0.22 * H2, 0.33 * H2, rng, palette=[(200, 200, 210), (180, 190, 200)])
        _grad(d, W2, hz, H2, (95, 98, 105), (70, 72, 78))
        for i, x in enumerate(np.arange(0.02, 1.0, 0.14)):
            d.line([(x * W2, hz + 0.02 * H2), (x * W2 - 0.04 * W2, hz + 0.2 * H2)], fill=(245, 245, 245), width=6)
            if i % 3 != 1:
                _car(d, x * W2 + 0.005 * W2, hz + 0.17 * H2, 0.11 * W2,
                     [(60, 120, 220), (235, 235, 235), (40, 40, 45), (220, 170, 40), (200, 60, 60)][i % 5])
        _sign_p(d, 0.05 * W2, hz + 0.3 * H2, 0.13 * H2)
        mx = 0.92 * W2
        d.rounded_rectangle([mx - 0.03 * W2, hz + 0.08 * H2, mx + 0.03 * W2, hz + 0.32 * H2], radius=8,
                            fill=(120, 130, 145), outline=OUTLINE, width=3)
        d.rectangle([mx - 0.02 * W2, hz + 0.11 * H2, mx + 0.02 * W2, hz + 0.16 * H2], fill=(150, 220, 160))
    elif name == "night":
        hz = 0.62 * H2
        _grad(d, W2, 0, hz, (12, 18, 48), (45, 55, 110))
        for _ in range(140):
            x, y, r = rng.uniform(0, W2), rng.uniform(0, hz * 0.7), rng.uniform(1.5, 4)
            d.ellipse([x, y, x + r, y + r], fill=(255, 255, 230))
        d.ellipse([0.78 * W2, 0.07 * H2, 0.78 * W2 + 0.1 * H2, 0.17 * H2], fill=(245, 240, 200))
        _buildings(d, W2, hz, 0.25 * H2, 0.42 * H2, rng, lit=True,
                   palette=[(45, 50, 75), (55, 55, 85), (40, 45, 65)])
        _grad(d, W2, hz, H2, (55, 58, 75), (35, 38, 50))
        lx = 0.12 * W2
        d.ellipse([lx - 0.12 * H2, hz - 0.36 * H2, lx + 0.12 * H2, hz - 0.12 * H2], fill=(255, 230, 140, 55))
        d.rectangle([lx - 6, hz - 0.25 * H2, lx + 6, hz + 0.12 * H2], fill=(70, 70, 80))
        d.ellipse([lx - 22, hz - 0.27 * H2, lx + 22, hz - 0.22 * H2], fill=(255, 235, 150))
    else:  # indoor: office, home, classroom
        wall = {"office": (232, 226, 212), "home": (250, 232, 205), "classroom": (214, 234, 220)}[name]
        hz = 0.66 * H2
        _grad(d, W2, 0, hz, wall, tuple(max(0, v - 18) for v in wall))
        _grad(d, W2, hz, H2, (196, 150, 105), (165, 120, 82))
        for y in np.arange(hz + 30, H2, 0.045 * H2):
            d.line([(0, y), (W2, y)], fill=(150, 110, 75), width=2)
        d.rectangle([0, hz - 10, W2, hz + 4], fill=(150, 110, 80))
        if name == "classroom":
            d.rectangle([0.18 * W2, 0.1 * H2, 0.82 * W2, 0.45 * H2], fill=(45, 95, 70), outline=(130, 90, 55),
                        width=int(0.012 * H2))
            f = s2v._font("regular", int(0.06 * H2))
            d.text((0.23 * W2, 0.15 * H2), "A B C   1 2 3", font=f, fill=(235, 240, 235))
            d.line([(0.23 * W2, 0.3 * H2), (0.6 * W2, 0.3 * H2)], fill=(235, 240, 235), width=4)
        else:
            wx0, wx1 = (0.06, 0.32) if name == "office" else (0.1, 0.36)
            d.rectangle([wx0 * W2, 0.1 * H2, wx1 * W2, 0.44 * H2], fill=(170, 215, 245), outline=(240, 240, 240),
                        width=int(0.012 * H2))
            mxw = (wx0 + wx1) / 2 * W2
            d.line([(mxw, 0.1 * H2), (mxw, 0.44 * H2)], fill=(240, 240, 240), width=int(0.008 * H2))
            d.line([(wx0 * W2, 0.27 * H2), (wx1 * W2, 0.27 * H2)], fill=(240, 240, 240), width=int(0.008 * H2))
            if name == "home":
                for x0 in (wx0 - 0.04, wx1 - 0.005):
                    d.rectangle([x0 * W2, 0.07 * H2, (x0 + 0.045) * W2, 0.5 * H2], fill=(200, 80, 90),
                                outline=OUTLINE, width=2)
                d.rounded_rectangle([0.55 * W2, 0.45 * H2, 0.95 * W2, 0.68 * H2], radius=30, fill=(90, 130, 190),
                                    outline=OUTLINE, width=3)
                d.rounded_rectangle([0.57 * W2, 0.38 * H2, 0.93 * W2, 0.52 * H2], radius=30, fill=(110, 150, 205),
                                    outline=OUTLINE, width=3)
                d.rectangle([0.6 * W2, 0.12 * H2, 0.75 * W2, 0.3 * H2], fill=(250, 210, 120), outline=(120, 80, 50),
                            width=8)
            else:
                d.rectangle([0.6 * W2, 0.5 * H2, 0.96 * W2, 0.54 * H2], fill=(140, 95, 60), outline=OUTLINE, width=3)
                d.rectangle([0.62 * W2, 0.54 * H2, 0.64 * W2, 0.68 * H2], fill=(120, 80, 50))
                d.rectangle([0.92 * W2, 0.54 * H2, 0.94 * W2, 0.68 * H2], fill=(120, 80, 50))
                d.rounded_rectangle([0.7 * W2, 0.36 * H2, 0.84 * W2, 0.48 * H2], radius=8, fill=(40, 45, 55),
                                    outline=OUTLINE, width=3)
                d.rectangle([0.71 * W2, 0.37 * H2, 0.83 * W2, 0.47 * H2], fill=(110, 180, 240))
                d.rectangle([0.76 * W2, 0.48 * H2, 0.78 * W2, 0.5 * H2], fill=(40, 45, 55))
                cx, cy, r = 0.5 * W2, 0.18 * H2, 0.06 * H2
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255), outline=OUTLINE, width=5)
                d.line([(cx, cy), (cx, cy - r * 0.7)], fill=OUTLINE, width=5)
                d.line([(cx, cy), (cx + r * 0.5, cy)], fill=OUTLINE, width=5)
            # plant
            px = 0.03 * W2 if name == "home" else 0.45 * W2
            d.rectangle([px, hz - 0.12 * H2, px + 0.05 * W2, hz], fill=(190, 100, 60), outline=OUTLINE, width=3)
            for dx, dy in ((0.0, -0.2), (-0.02, -0.16), (0.03, -0.17), (0.01, -0.24)):
                d.ellipse([px + (0.01 + dx) * W2, hz + dy * H2, px + (0.05 + dx) * W2, hz + (dy + 0.08) * H2],
                          fill=(60, 150, 70), outline=(35, 100, 45), width=2)
    bg = img.resize((W, H), Image.LANCZOS)
    cloud_sprites = []
    if clouds:
        for i in range(4):
            cw = int(rng.uniform(0.12, 0.2) * W)
            ch = int(cw * 0.45)
            cimg = Image.new("RGBA", (cw * SS, ch * SS), (0, 0, 0, 0))
            cd = ImageDraw.Draw(cimg)
            for bx, by, br in ((0.3, 0.6, 0.28), (0.55, 0.45, 0.34), (0.75, 0.62, 0.24), (0.5, 0.7, 0.3)):
                cd.ellipse([(bx - br * 0.9) * cw * SS, (by - br * 1.6) * ch * SS * 0.7,
                            (bx + br * 0.9) * cw * SS, (by + br * 1.0) * ch * SS], fill=(255, 255, 255, 235))
            cloud_sprites.append({"img": cimg.resize((cw, ch), Image.LANCZOS), "x": rng.uniform(0, W),
                                  "y": rng.uniform(0.02, 0.2) * H, "v": rng.uniform(6, 18) * W / 1280})
    return bg, cloud_sprites


# =========================================================================== bubbles
def make_bubble(text, W, H, head_x, head_top, narrator=False):
    fs = int(min(W, H) * 0.037) if W >= H else int(W * 0.045)
    font = s2v._font("regular", fs, text)
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    max_w = int((0.42 if W > H else 0.8) * W) if not narrator else int(0.8 * W)
    lines = s2v._wrap(tmp, text, font, max_w)
    lh = int(fs * 1.3)
    tw = max(s2v._text_w(tmp, ln, font) for ln in lines)
    pad = int(fs * 0.8)
    bw, bh = tw + 2 * pad, lh * len(lines) + 2 * pad - int(fs * 0.3)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    m = int(0.02 * min(W, H))
    if narrator:
        x0, y0 = (W - bw) // 2, m * 2
        d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=int(fs * 0.6), fill=(20, 25, 40, 205))
        fill = (255, 255, 255)
    else:
        x0 = int(min(max(head_x - bw / 2, m), W - m - bw))
        y0 = int(max(head_top - int(0.05 * H) - bh, m))
        tail_x = min(max(head_x, x0 + 2 * pad), x0 + bw - 2 * pad)
        tip_y = max(head_top - int(0.01 * H), y0 + bh + 6)
        ow = max(2, int(fs * 0.12))
        d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=int(fs * 0.9), fill=(255, 255, 255),
                            outline=OUTLINE, width=ow)
        d.polygon([(tail_x - fs * 0.5, y0 + bh - ow), (tail_x + fs * 0.5, y0 + bh - ow),
                   (head_x * 0.4 + tail_x * 0.6, tip_y)], fill=(255, 255, 255), outline=OUTLINE)
        d.rectangle([tail_x - fs * 0.5 + ow, y0 + bh - 2 * ow, tail_x + fs * 0.5 - ow, y0 + bh], fill=(255, 255, 255))
        fill = (30, 30, 40)
    y = y0 + pad - int(fs * 0.15)
    for ln in lines:
        d.text((x0 + (bw - s2v._text_w(d, ln, font)) / 2, y), ln, font=font, fill=fill)
        y += lh
    bbox = layer.getbbox()
    return (layer.crop(bbox), bbox[0], bbox[1]) if bbox else None


def make_poem_caption(lines, cur, W, H):
    """The verse written like a poem, the line being read in yellow, the others soft white."""
    fs = int(min(W, H) * 0.05) if W >= H else int(W * 0.052)
    font = s2v._font("bold", fs, " ".join(lines))
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    max_w = int(0.84 * W)
    rows = []                                  # (text, is_current)
    for i, ln in enumerate(lines):
        for part in s2v._wrap(tmp, ln, font, max_w):
            rows.append((part, i == cur))
    lh = int(fs * 1.45)
    tw = max(s2v._text_w(tmp, r[0], font) for r in rows)
    pad = int(fs * 0.9)
    bw, bh = tw + 2 * pad, lh * len(rows) + 2 * pad - int(fs * 0.4)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    x0 = (W - bw) // 2
    y0 = int(H * 0.5 - bh / 2) if W >= H else int(H * 0.30 - bh / 2)
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=int(fs * 0.7), fill=(15, 18, 35, 165))
    y = y0 + pad - int(fs * 0.2)
    sw = max(1, fs // 18)
    for text, on in rows:
        x = x0 + (bw - s2v._text_w(d, text, font)) / 2
        d.text((x, y), text, font=font, fill=(255, 214, 90) if on else (235, 235, 245, 200),
               stroke_width=sw, stroke_fill=(20, 20, 30))
        y += lh
    bbox = layer.getbbox()
    return (layer.crop(bbox), bbox[0], bbox[1]) if bbox else None


# =========================================================================== music
def make_music(total, mood="story", seed=0):
    """Soft background music made in code (no downloads, no copyright): pad chords + a gentle arpeggio."""
    rng = random.Random(seed)
    n = int(total * SR) + SR
    out = np.zeros(n, dtype=np.float32)
    if mood == "poem":
        beat, prog = 0.75, [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]     # Am F C G, slow
    else:
        beat, prog = 0.5, [(48, 52, 55), (55, 59, 62), (57, 60, 64), (53, 57, 60)]     # C G Am F
    bar = beat * 4
    hz = lambda m: 440.0 * 2 ** ((m - 69) / 12.0)
    tt = np.arange(int(bar * SR)) / SR
    # pad: soft chord with slow swell
    env_pad = np.minimum(1, tt / 0.6) * np.minimum(1, (bar - tt) / 0.6)
    pads = []
    for ch in prog:
        w = sum(np.sin(2 * np.pi * hz(m) * tt) + 0.3 * np.sin(2 * np.pi * hz(m) * 2.003 * tt) for m in ch)
        w += 0.6 * np.sin(2 * np.pi * hz(ch[0] - 12) * tt)
        pads.append((w * env_pad * 0.09).astype(np.float32))
    # plucked note (soft piano-like)
    def pluck(m, length):
        x = np.arange(int(length * SR)) / SR
        f = hz(m)
        w = np.sin(2 * np.pi * f * x) + 0.4 * np.sin(4 * np.pi * f * x) + 0.15 * np.sin(6 * np.pi * f * x)
        return (w * np.exp(-x * 3.2) * np.minimum(1, x / 0.01) * 0.16).astype(np.float32)
    pattern = [0, 1, 2, 1, 2, 1, 0, 2] if mood != "poem" else [0, 2, 1, 2]
    step = bar / len(pattern)
    t0, b = 0.0, 0
    while int(t0 * SR) < n:
        ch = prog[b % len(prog)]
        i = int(t0 * SR)
        p = pads[b % len(prog)][:n - i]
        out[i:i + len(p)] += p
        for k, pi in enumerate(pattern):
            note = ch[pi] + 12 + (12 if (mood != "poem" and k == 6 and rng.random() < 0.5) else 0)
            j = int((t0 + k * step) * SR)
            if j >= n:
                break
            pl = pluck(note, min(2.0, step * 3))[:n - j]
            out[j:j + len(pl)] += pl
        t0 += bar
        b += 1
    out /= max(1e-6, float(np.abs(out).max()))
    return out[:int(total * SR)]


def mix_music(track, mood, total):
    """Music under the voices: quieter while someone speaks, fade in and out."""
    m = make_music(total, mood)
    v = np.abs(track[:len(m)].astype(np.float32)) / 32768.0
    win = int(0.25 * SR)
    env = np.convolve(v, np.ones(win, dtype=np.float32) / win, mode="same")
    speaking = np.clip(env / 0.02, 0, 1)
    gain = 0.16 - 0.10 * speaking                     # 0.16 alone, 0.06 under a voice
    fade = np.minimum(1, np.arange(len(m)) / (1.5 * SR))
    fade = np.minimum(fade, np.clip((len(m) - np.arange(len(m))) / (2.5 * SR), 0, 1))
    mixed = track[:len(m)].astype(np.float32) / 32768.0 + m * gain * fade
    peak = float(np.abs(mixed).max())
    if peak > 0.98:
        mixed *= 0.98 / peak
    out = track.copy()
    out[:len(m)] = (mixed * 32767).astype(np.int16)
    return out


# =========================================================================== timeline
def _assign_voices(plan, progress):
    lang = plan["language"]
    try:
        voices = s2v.list_voices()
    except Exception as e:
        raise RuntimeError("Could not load voices (internet needed): %s" % e)

    def pool(locale, gender):
        return [v["name"] for v in voices if v["locale"].lower() == locale.lower() and v["gender"] == gender]

    males, females = pool(lang, "Male"), pool(lang, "Female")
    if not males or not females:
        progress("No %s voices for language %s, using en-US for that gender" % (
            "male" if not males else "female", lang))
        males = males or pool("en-US", "Male")
        females = females or pool("en-US", "Female")
    used, i_m, i_f = {}, 0, 0
    for c in plan["characters"].values():
        auto = not c["voice"]
        if auto:
            if c["male"]:
                c["voice"] = males[i_m % len(males)]
                i_m += 1
            else:
                c["voice"] = females[i_f % len(females)]
                i_f += 1
        reuse = used.get(c["voice"], 0)
        used[c["voice"]] = reuse + 1
        tw = VOICE_TWEAK.get(c["type"], ("+0Hz", "+0%"))
        if not c["pitch"]:
            hz = int(tw[0].replace("Hz", ""))
            if auto and reuse:  # same voice as another character: shift pitch so they sound different
                hz += (-12, 12, -20, 20)[(reuse - 1) % 4]
            c["pitch"] = "%+dHz" % hz
        c["rate"] = c["rate"] or tw[1]
    if not plan["narrator"]:
        free = [v for v in females + males if v not in used]
        plan["narrator"] = (free or females)[0]


async def _tts_all(jobs, progress=print):
    import edge_tts
    sem = asyncio.Semaphore(2)          # the free voice service refuses when hit too hard
    done = [0]

    async def one(j):
        async with sem:
            last = None
            for attempt in range(6):
                try:
                    if "words" in j:            # poem verse: keep word timings to cut it into lines
                        words = []
                        comm = edge_tts.Communicate(j["text"], j["voice"], rate=j["rate"], pitch=j["pitch"],
                                                    boundary="WordBoundary")
                        with open(j["path"], "wb") as f:
                            async for ch in comm.stream():
                                if ch["type"] == "audio":
                                    f.write(ch["data"])
                                elif ch["type"] == "WordBoundary":
                                    words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7,
                                                  ch["text"]))
                        j["words"][:] = words
                    else:
                        await edge_tts.Communicate(j["text"], j["voice"], rate=j["rate"], pitch=j["pitch"]).save(j["path"])
                    if os.path.getsize(j["path"]) > 0:
                        done[0] += 1
                        return
                except Exception as e:
                    last = e
                await asyncio.sleep(2 * (attempt + 1))
            raise RuntimeError("The voice service did not return audio for %s line \"%s\" (voice %s) after 6 tries: %s. "
                               "Check the internet connection and try again." % (
                                   j.get("who", "a"), j["text"][:60], j["voice"], last))

    await asyncio.gather(*(one(j) for j in jobs))


def _decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         stdout=subprocess.PIPE, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16)


def _nlen(s):
    """Length of the spoken letters (no spaces / punctuation)."""
    return sum(1 for ch in s if unicodedata.category(ch)[0] not in "PZSC")


def _poem_cuts(lines, words, total):
    """Times where one line of a recited verse ends and the next begins (middle of the pause)."""
    lens = [max(1, _nlen(l)) for l in lines]
    if words:
        wl = [max(1, _nlen(w[2])) for w in words]
        scale = sum(wl) / float(sum(lens))
        starts, acc = [], 0
        for x in wl:
            starts.append(acc)
            acc += x
        cuts, cum, k_prev = [], 0, 0
        for i in range(len(lines) - 1):
            cum += lens[i]
            target = cum * scale
            k = min(range(k_prev + 1, len(words)), key=lambda q: abs(starts[q] - target), default=None)
            if k is None:
                break
            cuts.append((words[k - 1][1] + words[k][0]) / 2.0)
            k_prev = k
        if len(cuts) == len(lines) - 1 and 0.6 < scale < 1.6:
            return cuts
    # no word timings: split by length
    cuts, cum = [], 0
    for x in lens[:-1]:
        cum += x
        cuts.append(total * cum / float(sum(lens)))
    return cuts


def build_timeline(plan, W, H, workdir=None, progress=print, fake_audio=False):
    segs = []
    poem = plan.get("style") == "poem"
    if plan["title"]:
        segs.append({"scene": 0, "speaker": None, "text": plan["title"], "expr": None, "actions": [],
                     "title": True})
    for si, sc in enumerate(plan["scenes"]):
        if poem:
            verse = [ln["text"] for ln in sc["lines"] if ln["text"]]
            for k, txt in enumerate(verse):
                win = (k // 4) * 4               # show up to 4 lines of the verse at a time
                segs.append({"scene": si, "speaker": None, "text": txt, "expr": None, "actions": [],
                             "title": False, "poem_lines": verse[win:win + 4], "poem_cur": k - win,
                             "verse_end": k == len(verse) - 1, "verse": si})
            continue
        for ln in sc["lines"]:
            parts = s2v.split_sentences(ln["text"], 130) if ln["text"] else [""]
            for k, part in enumerate(parts):
                segs.append({"scene": si, "speaker": ln["speaker"], "text": part, "expr": ln["expr"],
                             "actions": ln["actions"] if k == 0 else [a for a in ln["actions"] if a != "jump"],
                             "title": False})
    # --- audio
    if not fake_audio:
        _assign_voices(plan, progress)
        jobs = []
        for i, s in enumerate(segs):
            if not re.search(r"[A-Za-z0-9\u0900-\u097F]", s["text"] or ""):
                s["text"] = ""
                continue
            c = plan["characters"].get(s["speaker"]) if s["speaker"] else None
            jobs.append({"text": s["text"], "voice": c["voice"] if c else plan["narrator"],
                         "rate": c["rate"] if c else "+0%", "pitch": c["pitch"] if c else "+0Hz",
                         "path": os.path.join(workdir, "v%04d.mp3" % i), "seg": i,
                         "who": (s["speaker"] or "NARRATOR") + "'s"})
        if poem:                                # one flowing recording per verse, then cut into lines
            pj = [j for j in jobs if "poem_lines" not in segs[j["seg"]]]
            for si in range(len(plan["scenes"])):
                idx = [i for i, s in enumerate(segs) if s.get("verse") == si and s["text"]]
                if not idx:
                    continue
                parts = []
                for i in idx:
                    t_ = segs[i]["text"].strip()
                    parts.append(t_ if re.search(r"[,.;:!?।॥…\-–—]$", t_) else t_ + ",")
                if not re.search(r"[.!?।॥]$", parts[-1]):
                    parts[-1] = parts[-1].rstrip(",;:") + "."
                pj.append({"text": " ".join(parts), "voice": plan["narrator"], "rate": plan.get("poem_rate", "-12%"),
                           "pitch": "-2Hz", "path": os.path.join(workdir, "verse%03d.mp3" % si), "segs": idx,
                           "words": [], "who": "the narrator's"})
            jobs = pj
        progress("Recording %d voice %s..." % (len(jobs), "parts" if poem else "lines"))
        asyncio.run(_tts_all(jobs, progress))
        for j in jobs:
            a = _decode(j["path"])
            if "segs" not in j:
                segs[j["seg"]]["audio"] = a
                continue
            cuts = _poem_cuts([segs[i]["text"] for i in j["segs"]], j["words"], len(a) / float(SR))
            bounds = [0] + [int(c * SR) for c in cuts] + [len(a)]
            for n_, i in enumerate(j["segs"]):
                segs[i]["audio"] = a[bounds[n_]:max(bounds[n_ + 1], bounds[n_] + 1)]
    for s in segs:
        a = s.get("audio")
        if a is None:
            s["dur"] = 1.0 if not s["text"] else max(1.5, len(s["text"]) * 0.06)
            s["levels"] = None
        else:
            s["dur"] = len(a) / SR
            spf = SR // FPS
            n = int(math.ceil(len(a) / spf))
            x = np.zeros(n * spf, dtype=np.float32)
            x[:len(a)] = a.astype(np.float32)
            rms = np.sqrt((x.reshape(n, spf) ** 2).mean(axis=1))
            ref = np.percentile(rms[rms > 0], 90) if (rms > 0).any() else 1
            lv = rms / max(ref, 1)
            s["levels"] = np.digitize(lv, [0.12, 0.35, 0.65])
    # --- layout in time
    scenes = [{"bg": sc["bg"], "start": 0, "end": 0, "cast": [], "desc": sc.get("desc", ""),
               "text": " ".join(l["text"] for l in sc["lines"])} for sc in plan["scenes"]]
    for si, sc in enumerate(plan["scenes"]):
        cast = list(dict.fromkeys(sc["extra"]))
        for ln in sc["lines"]:
            if ln["speaker"] and ln["speaker"] not in cast:
                cast.append(ln["speaker"])
        for n in sc["extra"]:
            if n not in cast:
                cast.append(n)
        scenes[si]["cast"] = cast[:5]
    t = 0.0
    cur = -1
    for s in segs:
        if s["scene"] != cur:
            if cur >= 0:
                t += 0.3
                scenes[cur]["end"] = t
            cur = s["scene"]
            scenes[cur]["start"] = t
            t += 0.5
        s["start"] = t
        if s.get("poem_lines") is not None:      # the recording already has the pauses between lines
            t += s["dur"] + (0.0 if not s["verse_end"] else (0.9 if fake_audio is False else 0.3))
            if fake_audio:
                t += 0.25
        else:
            t += s["dur"] + (0.9 if s["title"] else 0.3)
    t += 0.4
    scenes[cur]["end"] = t
    for i, sc in enumerate(scenes):
        if sc["end"] == 0:  # scene with only extra cast and no lines
            sc["start"] = sc["end"] = scenes[i - 1]["end"] if i else 0
    end_card = t
    total = t + 2.5
    for i, s in enumerate(segs):
        s["until"] = segs[i + 1]["start"] if i + 1 < len(segs) and segs[i + 1]["scene"] == s["scene"] \
            else scenes[s["scene"]]["end"]
    return {"segs": segs, "scenes": scenes, "total": total, "end_card": end_card}


# =========================================================================== rendering
class Renderer:
    def __init__(self, plan, tl, W, H, bg_mode="drawn", progress=print):
        self.plan, self.tl, self.W, self.H = plan, tl, W, H
        self.bg_mode, self.progress = bg_mode, progress
        self.bgs = {}
        self.bubbles = {}
        self.layouts = {}
        self.black = Image.new("RGB", (W, H), (0, 0, 0))

    def bg(self, si):
        if si not in self.bgs:
            import scenery
            sc = self.tl["scenes"][si]
            self.bgs[si] = scenery.scene_background(sc, self.W, self.H, self.bg_mode, self.progress)
        return self.bgs[si]

    def prepare_backgrounds(self):
        n = len(self.tl["scenes"])
        for si, sc in enumerate(self.tl["scenes"]):
            what = "AI picture" if self.bg_mode == "ai" else "drawing"
            self.progress("Background %d/%d (%s): %s%s" % (si + 1, n, what, sc["bg"],
                                                          (" - " + sc["desc"][:60]) if sc.get("desc") else ""))
            self.bg(si)

    def layout(self, si):
        if si not in self.layouts:
            cast = self.tl["scenes"][si]["cast"]
            n = max(1, len(cast))
            W, H = self.W, self.H
            spacing = W / (n + 1)
            k = min(1.0, (2.0 * spacing) / (0.6 * H))
            pos = {}
            for i, name in enumerate(cast):
                c = self.plan["characters"][name]
                x = spacing * (i + 1)
                pos[name] = {"x": x, "h": int(c["h"] * H * k), "side": 1 if x <= W / 2 else -1}
            self.layouts[si] = pos
        return self.layouts[si]

    def title_overlay(self, text):
        key = ("__title__", text)
        if key not in self.bubbles:
            W, H = self.W, self.H
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(layer, "RGBA")
            f = s2v._font("bold", int(min(W, H) * 0.08), text)
            lines = s2v._wrap(d, text, f, int(W * 0.8))
            lh = int(f.size * 1.2)
            bw = max(s2v._text_w(d, l, f) for l in lines) + int(f.size * 1.4)
            bh = lh * len(lines) + int(f.size * 0.9)
            x0, y0 = (W - bw) // 2, int(H * 0.12)
            d.rounded_rectangle([x0 + 8, y0 + 10, x0 + bw + 8, y0 + bh + 10], radius=int(f.size * 0.5),
                                fill=(0, 0, 0, 90))
            d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=int(f.size * 0.5), fill=(255, 205, 60),
                                outline=OUTLINE, width=max(3, int(f.size * 0.07)))
            y = y0 + int(f.size * 0.35)
            for l in lines:
                d.text(((W - s2v._text_w(d, l, f)) / 2, y), l, font=f, fill=(40, 30, 30))
                y += lh
            self.bubbles[key] = (layer, 0, 0)
        return self.bubbles[key]

    def frame(self, t, preview_mouth=None):
        tl, W, H = self.tl, self.W, self.H
        si = 0
        for i, sc in enumerate(tl["scenes"]):
            if sc["start"] <= t:
                si = i
        sc = tl["scenes"][si]
        bg, clouds = self.bg(si)
        if self.plan.get("style") == "poem":     # slow, gentle zoom on the picture
            span = max(0.5, (sc["end"] or tl["total"]) - sc["start"])
            z = 1.0 + 0.07 * min(1.0, max(0.0, (t - sc["start"]) / span))
            cw, ch = int(W / z), int(H / z)
            x0 = (W - cw) // 2 + int((W - cw) * 0.3 * (1 if si % 2 else -1))
            x0 = min(max(0, x0), W - cw)
            img = bg.crop((x0, (H - ch) // 2, x0 + cw, (H - ch) // 2 + ch)).resize((W, H), Image.BILINEAR)
        else:
            img = bg.copy()
        for cl in clouds:
            span = W + cl["img"].width
            x = int((cl["x"] + cl["v"] * t) % span) - cl["img"].width
            img.paste(cl["img"], (x, int(cl["y"])), cl["img"])

        seg = None
        for s in tl["segs"]:
            if s["scene"] == si and s["start"] <= t < s["until"]:
                seg = s
        speaking = seg is not None and seg["start"] <= t < seg["start"] + seg["dur"]
        speaker = seg["speaker"] if seg and not seg["title"] else None
        pos = self.layout(si)
        floor = int(FLOOR * H)
        heads = {}
        for name, p in pos.items():
            c = self.plan["characters"][name]
            u = p["h"] / 100.0
            blink = ((t + c["phase"]) % (3.6 + c["phase"] * 0.2)) < 0.12
            expr, arm, mouth, yoff = None, "rest", 0, 0.0
            look = 0
            if speaker and name != speaker and speaker in pos:
                look = 1 if pos[speaker]["x"] > p["x"] else -1
            if name == speaker:
                expr = seg["expr"]
                look = p["side"]
                lt = t - seg["start"]
                if speaking:
                    if preview_mouth is not None:
                        mouth = preview_mouth
                    elif seg["levels"] is not None:
                        fi = min(int(lt * FPS), len(seg["levels"]) - 1)
                        mouth = int(seg["levels"][fi])
                    else:
                        mouth = 2 if int(lt * 8) % 2 else 1
                    yoff -= abs(math.sin(lt * 7)) * 0.8 * u
                    if expr == "laugh":
                        yoff -= abs(math.sin(lt * 12)) * 2.5 * u
                if "jump" in seg["actions"] and lt < 0.6:
                    yoff -= math.sin(math.pi * lt / 0.6) * 14 * u
                if "wave" in seg["actions"]:
                    arm = ("wave", int(round((35 + 25 * math.sin(lt * 2 * math.pi * 2.2)) / 10.0) * 10))
                elif "point" in seg["actions"]:
                    arm = "point"
                elif expr == "think":
                    arm = "think"
                if blink and expr in ("surprised",):
                    blink = False
            sprite, ax, ay = draw_character(c, p["h"], mouth, blink, expr, arm, look, p["side"])
            px, py = int(p["x"] - ax), int(floor - ay + yoff)
            img.paste(sprite, (px, py), sprite)
            heads[name] = (p["x"], py + int((12 - 1) * u))
        # speech / narration / title
        if seg:
            if seg["title"]:
                ov = self.title_overlay(seg["text"])
            elif seg.get("poem_lines"):
                key = ("__poem__", id(seg))
                if key not in self.bubbles:
                    self.bubbles[key] = make_poem_caption(seg["poem_lines"], seg["poem_cur"], W, H)
                ov = self.bubbles[key]
            elif seg["text"]:
                key = id(seg)
                if key not in self.bubbles:
                    if speaker and speaker in heads:
                        hx, ht = heads[speaker]
                        ht = int(floor - (pos[speaker]["h"] * 1.0)) + int(pos[speaker]["h"] * 0.02)
                        self.bubbles[key] = make_bubble(seg["text"], W, H, hx, ht)
                    else:
                        self.bubbles[key] = make_bubble(seg["text"], W, H, W / 2, 0, narrator=True)
                ov = self.bubbles[key]
            else:
                ov = None
            if ov:
                img.paste(ov[0], (ov[1], ov[2]), ov[0])
        if t >= tl["end_card"]:
            ov = self.title_overlay("The End")
            img.paste(ov[0], (0, int(H * 0.15)), ov[0])
        # fades
        fade = 1.0
        if t - sc["start"] < 0.3 and si > 0:
            fade = (t - sc["start"]) / 0.3
        nxt = tl["scenes"][si + 1]["start"] if si + 1 < len(tl["scenes"]) else None
        if nxt is not None and nxt - t < 0.3:
            fade = min(fade, max(0.0, (nxt - t) / 0.3))
        if tl["total"] - t < 0.6:
            fade = min(fade, max(0.0, (tl["total"] - t) / 0.6))
        if t < 0.25:
            fade = min(fade, t / 0.25)
        if fade < 0.999:
            img = Image.blend(self.black, img, max(0.0, fade))
        return img


LANGS = {"en": "en-IN", "hi": "hi-IN"}


def prepare(script_text, video_lang="auto", progress=print, kind="auto"):
    """Plain script/story -> cartoon script, translated into the video language.
    video_lang: auto (same as the script), en, hi, or a voice locale like en-US.
    Returns (cartoon_text, notes, voice_locale or None)."""
    import understand
    import translate
    text, notes = understand.understand(script_text, kind)
    vl = (video_lang or "auto").strip()
    if vl in ("", "auto"):
        target, locale = None, None
    elif vl in LANGS:
        target, locale = vl, LANGS[vl]
    else:                                   # a locale such as en-US / hi-IN
        target, locale = vl[:2].lower(), vl
    src = translate.detect_lang(re.sub(r"^\s*(character|scene|language|narrator|style)\s*:.*$", "", text, flags=re.M))
    if target is None:
        target = src
        locale = None if re.search(r"^\s*language\s*:", text, re.M | re.I) else LANGS.get(src, "en-IN")
    if target in ("en", "hi") and target != src:
        text, _ = translate.translate_script(text, target, progress)
    return text, notes, locale


def preview(script_text, size="720p", path=None, video_lang="auto", bg_mode="drawn", kind="auto"):
    """Quick still image of the first dialogue line (no voices needed)."""
    W, H = SIZES[size]
    text, notes, _ = prepare(script_text, video_lang, progress=lambda *_: None, kind=kind)
    plan = parse(text)
    plan["understood"] = text
    plan["warnings"] = notes + plan["warnings"]
    tl = build_timeline(plan, W, H, fake_audio=True, progress=lambda *_: None)
    r = Renderer(plan, tl, W, H, bg_mode, progress=lambda *_: None)
    seg = next((s for s in tl["segs"] if s["speaker"] or s.get("poem_lines")), tl["segs"][0])
    img = r.frame(seg["start"] + 0.3, preview_mouth=2)
    if path:
        img.save(path)
    return img, plan


def build_cartoon(script_text, output, size="720p", language=None, progress=print, keep_temp=False,
                  bg_mode="drawn", kind="auto", music=True):
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not installed")
    W, H = SIZES[size]
    progress("Reading the script...")
    text, notes, locale = prepare(script_text, language, progress, kind)
    plan = parse(text)
    plan["warnings"] = notes + plan["warnings"]
    if locale:
        plan["language"] = locale
    progress("Voice language: %s%s" % (plan["language"], " - reading it as a poem" if plan.get("style") == "poem" else ""))
    fetcher = None
    if bg_mode == "ai":
        import scenery
        progress("Painting %d AI backgrounds from the script (in parallel with the voices)..." % len(plan["scenes"]))
        fetcher = scenery.prefetch([{"bg": sc["bg"], "desc": sc.get("desc", ""),
                                     "text": " ".join(l["text"] for l in sc["lines"])} for sc in plan["scenes"]],
                                   W, H, progress)
    for w in plan["warnings"]:
        progress("Note: " + w)
    progress("Cast: " + ", ".join("%s (%s)" % (n, c["type"]) for n, c in plan["characters"].items()))
    workdir = tempfile.mkdtemp(prefix="cartoon_")
    try:
        tl = build_timeline(plan, W, H, workdir, progress)
        for n, c in plan["characters"].items():
            progress("  %s speaks with %s (pitch %s)" % (n, c["voice"], c["pitch"]))
        # audio track
        total = tl["total"]
        track = np.zeros(int(total * SR) + SR, dtype=np.int16)
        for s in tl["segs"]:
            a = s.get("audio")
            if a is not None:
                i = int(s["start"] * SR)
                track[i:i + len(a)] = a[:len(track) - i]
        if music:
            progress("Adding soft background music...")
            track = mix_music(track, plan.get("style", "story"), total)
        wav = os.path.join(workdir, "track.wav")
        with wave.open(wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(track[:int(total * SR)].tobytes())
        # video
        nframes = int(total * FPS)
        progress("Animating %d frames (%.0f seconds of video)..." % (nframes, total))
        os.makedirs(os.path.dirname(os.path.abspath(output)) or ".", exist_ok=True)
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
               "-r", str(FPS), "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-shortest",
               "-movflags", "+faststart", output]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        if fetcher is not None and fetcher.is_alive():
            progress("Waiting for the AI backgrounds to finish...")
            fetcher.join()
        r = Renderer(plan, tl, W, H, bg_mode, progress)
        r.prepare_backgrounds()
        step = max(1, nframes // 10)
        try:
            for f in range(nframes):
                proc.stdin.write(r.frame(f / FPS).tobytes())
                if f % step == 0 and f:
                    progress("  %d%%" % (100 * f // nframes))
            proc.stdin.close()
        except BrokenPipeError:
            pass
        err = proc.stderr.read().decode(errors="replace")
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed: " + err[-1500:])
        progress("Done: %s (%.0f seconds)" % (output, total))
        return output
    finally:
        _sprite_cache.clear()
        if keep_temp:
            progress("Temp files kept in " + workdir)
        else:
            shutil.rmtree(workdir, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description="Turn a dialogue script into an animated cartoon MP4.")
    p.add_argument("script")
    p.add_argument("-o", "--output")
    p.add_argument("-s", "--size", choices=SIZES, default="720p")
    p.add_argument("-l", "--language", default="auto",
                   help="video language: auto (same as script), en, hi - translates if needed")
    p.add_argument("--preview", action="store_true", help="only save a PNG preview frame")
    p.add_argument("-b", "--background", choices=("ai", "drawn"), default="drawn",
                   help="ai = free AI picture made from the script (online), drawn = built-in drawings")
    p.add_argument("--poem", action="store_true", help="read the script as a poem (normally detected by itself)")
    p.add_argument("--story", action="store_true", help="never read the script as a poem")
    p.add_argument("--no-music", action="store_true", help="no background music")
    a = p.parse_args()
    kind = "poem" if a.poem else "story" if a.story else "auto"
    with open(a.script, encoding="utf-8") as f:
        text = f.read()
    base = os.path.splitext(os.path.basename(a.script))[0]
    outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    if a.preview:
        out = a.output or os.path.join(outdir, base + "_preview.png")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        img, plan = preview(text, a.size, out, a.language, a.background, kind)
        print(plan["understood"])
        print("Preview saved:", out)
        return
    build_cartoon(text, a.output or os.path.join(outdir, base + "_cartoon.mp4"), a.size, a.language,
                  bg_mode=a.background, kind=kind, music=not a.no_music)


if __name__ == "__main__":
    main()
