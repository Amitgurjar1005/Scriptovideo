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
from bisect import bisect_right
import math
import os
import random
import re
import shutil
import unicodedata
import subprocess
import sys
import tempfile
import time
import wave
import zlib

import numpy as np
from PIL import Image, ImageDraw

import script2video as s2v
from held_props import draw_held as _draw_held

SR = 24000                 # audio sample rate
TTS_CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache", "tts")
FPS = 24
SS = 2                     # supersampling for smooth edges
SIZES = {"720p": (1280, 720), "1080p": (1920, 1080), "vertical": (1080, 1920)}
FLOOR = 0.94               # feet line, fraction of height
MAX_ON_STAGE = 7           # characters on screen at once (the ones who speak always come first)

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
    "teacher": dict(h=0.57, male=False, kid=False, old=False, hair="black", shirt="maroon", pants="navy",  skin="medium"),
    "doctor":  dict(h=0.60, male=True,  kid=False, old=False, hair="brown", shirt="white",  pants="gray",  skin="light"),
    "shopkeeper": dict(h=0.59, male=True, kid=False, old=False, hair="black", shirt="yellow", pants="brown", skin="tan"),
    "guard":   dict(h=0.61, male=True,  kid=False, old=False, hair="black", shirt="khaki",  pants="brown", skin="brown"),
    "dog":     dict(h=0.30, male=True,  kid=True,  old=False, hair="brown", shirt="orange", pants="red",   skin="tan", animal=True),
    "cat":     dict(h=0.26, male=False, kid=True,  old=False, hair="black", shirt="orange", pants="pink",  skin="tan", animal=True),
    "ghost":   dict(h=0.50, male=True,  kid=False, old=False, hair="white", shirt="white",  pants="white", skin="light", ghost=True),
}
DEFAULT_GLASSES = ("grandpa", "grandma", "teacher")
ANIMAL_FUR = {"dog": (205, 145, 85), "cat": (245, 165, 70)}
VOICE_TWEAK = {"boy": ("+22Hz", "+5%"), "girl": ("+18Hz", "+5%"), "grandpa": ("-8Hz", "-10%"),
               "grandma": ("-4Hz", "-10%"), "dog": ("+14Hz", "+8%"), "cat": ("+26Hz", "+6%"),
               "ghost": ("+10Hz", "-6%")}
EXPRESSIONS = ("happy", "sad", "angry", "surprised", "think", "laugh")
ACTIONS = ("wave", "jump", "point", "dance", "clap", "walk", "nod", "shake")
BACKGROUNDS = ("park", "street", "parking", "city", "office", "home", "classroom", "night",
               "hospital", "shop", "kitchen", "restaurant", "village", "beach", "forest", "busstop", "bedroom")
HEADER_KEYS = ("title", "language", "narrator", "character", "scene", "voice", "style", "music", "sfx", "stage")
STAGE_ACTS = ("sleep", "lie", "wake", "sit", "stand", "enter", "exit", "walkto", "bend", "run", "walk",
              "write", "hold", "release", "drop", "plant", "water", "wear", "give")
OUTLINE = (45, 38, 45)


# =========================================================================== parsing
def _color(v, table, default):
    v = (v or "").strip().lower()
    if re.match(r"^#?[0-9a-f]{6}$", v):
        v = v.lstrip("#")
        return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    return table.get(v, table.get(default) if isinstance(default, str) else default)


def _yes(v):
    return str(v).strip().lower() in ("yes", "y", "true", "1", "on")


# Every character gets its own look (hair style, eyes, nose, smile, face shape, build, height, outfit,
# small extras), picked from its name, so it is the same in every scene and video. Options in the script
# win: character: RAVI, man, hairstyle=curly, outfit=kurta, eyes=big, nose=long, build=chubby, mustache=yes
UNIFORM = ("officer", "guard", "doctor")
LOOK_CHOICES = {
    "hair": {"man": ["short", "side", "curly", "puff", "buzz", "balding"], "boy": ["spiky", "side", "curly", "puff", "buzz"],
             "girl": ["pigtails", "ponytail", "plaits", "bob", "curly_long"],
             "woman": ["long", "ponytail", "bun", "bob", "plaits", "curly_long"],
             "teacher": ["bun", "long", "plaits"], "doctor": ["short", "side", "curly", "buzz"],
             "shopkeeper": ["short", "balding", "side", "curly"], "officer": ["short"], "guard": ["short"],
             "grandpa": ["grandpa", "balding"], "grandma": ["bun"]},
    "outfit": {"man": ["shirt", "tshirt", "kurta", "jacket", "hoodie"], "boy": ["shirt", "tshirt", "stripes", "hoodie", "shorts"],
               "woman": ["dress", "top_skirt", "kurti"], "girl": ["frock", "dress", "top_skirt"],
               "grandpa": ["shirt", "kurta"], "grandma": ["dress", "kurti"], "teacher": ["saree"],
               "shopkeeper": ["shirt", "kurta"]},
    "eyes": ["round", "big", "small", "sleepy", "dot", "round", "big", "dot"],
    "nose": ["dot", "button", "long", "wide"],
    "mouth": ["smile", "grin", "smirk"],
    "face": ["round", "oval", "wide"],
    "build": ["normal", "slim", "chubby", "normal"],
}
ACCENTS = ["yellow", "white", "red", "teal", "green", "pink", "orange", "purple", "blue"]
SHOES = [(50, 45, 50), (120, 70, 40), (200, 60, 60), (40, 70, 140), (235, 235, 235)]


def _make_look(name, ctype, opts):
    def pick(key, choices, salt=""):
        v = (opts.get(key) or "").strip().lower()
        if v in choices:
            return v
        return choices[zlib.crc32((name + "|" + key + salt).encode()) % len(choices)]

    def chance(key, n):
        v = opts.get(key)
        if v is not None:
            return _yes(v)
        return zlib.crc32((name + "|" + key).encode()) % n == 0

    old = ctype in ("grandpa", "grandma")
    look = {
        "hair": pick("hairstyle", LOOK_CHOICES["hair"].get(ctype, ["short"])),
        "outfit": pick("outfit", LOOK_CHOICES["outfit"].get(ctype, ["uniform"])),
        "eyes": pick("eyes", ["round", "small", "sleepy"] if old else LOOK_CHOICES["eyes"]),
        "nose": pick("nose", LOOK_CHOICES["nose"]),
        "mouth": pick("mouth", LOOK_CHOICES["mouth"]),
        "face": pick("face", LOOK_CHOICES["face"]),
        "build": pick("build", LOOK_CHOICES["build"]),
        "brow": 0.9 + (zlib.crc32((name + "|brow").encode()) % 8) / 10.0,
        "ear": 0.85 + (zlib.crc32((name + "|ear").encode()) % 4) / 10.0,
        "height": 0.94 + (zlib.crc32((name + "|h").encode()) % 13) / 100.0,
        "freckles": ctype in ("boy", "girl") and chance("freckles", 3),
        "mustache": ctype in ("grandpa", "shopkeeper") or (ctype in ("man", "officer", "guard", "doctor")
                                                           and chance("mustache", 3)),
        "beard": ctype in ("man", "grandpa") and chance("beard", 5),
        "earrings": ctype in ("woman", "grandma", "teacher") and chance("earrings", 2),
        "bindi": ctype == "teacher" or (ctype in ("woman", "grandma") and chance("bindi", 3)),
        "bag": ctype in ("boy", "girl") and chance("bag", 2),
        "headband": ctype == "woman" and chance("headband", 4),
        "shoe": SHOES[zlib.crc32((name + "|shoe").encode()) % len(SHOES)],
    }
    return look


def _make_character(name, ctype, opts):
    ctype = ctype if ctype in TYPES else "man"
    base = dict(TYPES[ctype])
    base.setdefault("animal", False)
    base.setdefault("ghost", False)
    if ctype in ANIMAL_FUR and not opts.get("shirt") and not opts.get("fur"):
        opts = dict(opts, fur="#%02x%02x%02x" % ANIMAL_FUR[ctype])
    hat = (opts.get("hat") or opts.get("cap") or "").strip().lower()
    look = _make_look(name, ctype, opts) if not base.get("animal") and not base.get("ghost") else {}
    if look:
        base["h"] = base["h"] * look["height"]
    shirt = _color(opts.get("shirt") or opts.get("fur"), COLORS, base["shirt"])
    pants = _color(opts.get("pants"), COLORS, base["pants"])
    acc = [COLORS[a] for a in ACCENTS if COLORS[a] not in (shirt, pants)]
    return {
        "name": name, "type": ctype, **base, "opts": dict(opts), "look": look,
        "accent": _color(opts.get("accent"), COLORS, acc[zlib.crc32((name + "|acc").encode()) % len(acc)]),
        "glasses": _yes(opts["glasses"]) if "glasses" in opts else ctype in DEFAULT_GLASSES,
        "hat": None if hat in ("", "no", "none", "off") else _color("red" if hat in ("yes", "cap") else hat,
                                                                     COLORS, (220, 60, 60)),
        "shirt": shirt,
        "pants": pants,
        "skin": _color(opts.get("skin"), SKINS, base["skin"]),
        "hair_c": _color(opts.get("hair"), HAIRS, base["hair"]),
        "voice": opts.get("voice"), "pitch": opts.get("pitch"), "rate": opts.get("rate"),
        "phase": (zlib.crc32(name.encode()) % 1000) / 1000 * 4,
    }


def parse(text):
    plan = {"title": None, "language": "en-US", "narrator": None, "characters": {}, "scenes": [], "style": "story",
            "music": None}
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
        if key == "stage":
            # stage: NAME action [target]   e.g.  stage: GOLU sleep bed / stage: MOTHER walkto GOLU
            parts = val.split()
            acts = [i for i, w in enumerate(parts) if w.lower() in STAGE_ACTS]
            if acts:
                i = acts[0]
                who = " ".join(parts[:i]).upper()
                tgt = " ".join(parts[i + 1:])
                if parts[i].lower() == "wear":
                    import wardrobe
                    try:
                        wardrobe.parse_change(tgt, COLORS, {v for values in LOOK_CHOICES["outfit"].values() for v in values})
                    except ValueError as error:
                        warnings.append("Clothing change for %s: %s" % (who, error))
                        continue
                tgt = tgt.lower() if tgt.lower() in ("bed", "door", "chair", "desk", "board", "sofa", "bench", "plant") or \
                    tgt.lower() in ("cup", "book", "phone", "ball", "bag", "flower", "pillow", "glass", "letter",
                                    "plate", "umbrella") else tgt.upper()
                if who:
                    scene().setdefault("stage_pending", []).append({"who": who, "act": parts[i].lower(),
                                                                     "target": tgt})
            continue
        if key == "style":
            plan["style"] = "poem" if val.lower().startswith("poem") else "story"
        elif key == "music":
            plan["music"] = val.strip() or None
        elif key == "sfx":
            for nm in re.split(r"[,\s]+", val.strip().lower()):
                if nm:
                    scene()["lines"].append({"speaker": None, "text": "", "expr": None, "actions": [], "sfx": nm})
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
                elif p.lower() in ("glasses", "spectacles"):
                    opts["glasses"] = "yes"
                elif p.lower() in ("cap", "hat"):
                    opts["hat"] = "yes"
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
                ln_ = {"speaker": speaker, "text": spoken, "expr": expr, "actions": actions}
                if scene().get("stage_pending"):
                    ln_["stage"] = scene().pop("stage_pending")
                scene()["lines"].append(ln_)
    for sc in plan["scenes"]:
        if sc.get("stage_pending") and sc["lines"]:          # actions after the last line: with that line
            sc["lines"][-1].setdefault("stage", []).extend(sc.pop("stage_pending"))
        for n in sc["extra"]:
            char(n)
    plan["scenes"] = [s for s in plan["scenes"] if s["lines"] or s["extra"]]
    if not plan["scenes"]:
        raise ValueError("The script has no dialogue. Add lines like  RAVI: Hello there!")
    plan["warnings"] = warnings
    return plan


# =========================================================================== characters
_sprite_cache = {}
LOOK3D = True               # 3D cartoon shading on characters (set by the Renderer; "simple" = flat original)


def _shade(result):
    """Give a finished sprite the 3D cartoon look (rounded, lit parts). Done once per pose (cached)."""
    if not LOOK3D:
        return result
    try:
        import effects
        return (effects.toon3d(result[0]),) + tuple(result[1:])
    except Exception:
        return result


def _visual_key(value):
    """Hashable appearance snapshot; names alone do not identify customized sprites."""
    if isinstance(value, dict):
        return tuple((key, _visual_key(item)) for key, item in sorted(value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_visual_key(item) for item in value)
    return value


def draw_character(c, h_px, mouth=0, blink=False, expr=None, arm="rest", look=0, side=1, legs=0, head_dy=0,
                   pose="stand", lean=0.0, hold=None, character_style="vector",
                   previous_expr=None, expression_mix=1.0, viseme=None):
    """Return (RGBA sprite, anchor_x, anchor_y) - anchor is the point between the feet.
    arm: rest | point | think | reach | ("wave", angle) | ("clap", 0/1) | ("dance", -1/1) | ("write", 0..3)
         | ("tail", angle) for animals
    legs: walking step -4..4 (running uses the bigger steps)   head_dy: nod (head moves down a little)
    pose: stand | sit (knees bent, for chairs, sofas, beds)   lean: degrees the upper body bends (+ = right)
    hold: an object in the hand (cup, book, phone, ball, bag, flower, pillow, glass, letter, plate, umbrella)
    expr "sleep": eyes closed, calm mouth"""
    lean = int(round(lean / 3.0)) * 3
    appearance = _visual_key({k: c.get(k) for k in (
        "type", "skin", "shirt", "pants", "hair_c", "kid", "male", "old", "animal", "ghost",
        "accent", "glasses", "hat", "look")})
    expression_mix = round(max(0.0, min(1.0, expression_mix)) * 8) / 8
    key = (c["name"], appearance, h_px, mouth, blink, expr, arm, look, side, legs, head_dy, pose, lean, hold,
           character_style, previous_expr, expression_mix, viseme)
    if key in _sprite_cache:
        return _sprite_cache[key]
    if previous_expr != expr and expression_mix < 1 and expr != "sleep":
        old = draw_character(c, h_px, mouth, blink, previous_expr, arm, look, side, legs, head_dy,
                             pose, lean, hold, character_style, viseme=viseme)
        new = draw_character(c, h_px, mouth, blink, expr, arm, look, side, legs, head_dy,
                             pose, lean, hold, character_style, viseme=viseme)
        result = (Image.blend(old[0], new[0], expression_mix), new[1], new[2])
        if len(_sprite_cache) > 3000:
            _sprite_cache.clear()
        _sprite_cache[key] = result
        return result
    if c.get("ghost"):
        result = _shade(draw_ghost(c, h_px, mouth, blink, expr, arm, look, side, head_dy))
        if len(_sprite_cache) > 3000:
            _sprite_cache.clear()
        _sprite_cache[key] = result
        return result
    if c.get("animal") and character_style != "cpu3d":
        result = _shade(draw_animal(c, h_px, mouth, blink, expr, arm, look, legs, head_dy))
        if len(_sprite_cache) > 3000:
            _sprite_cache.clear()
        _sprite_cache[key] = result
        return result
    if character_style == "cpu3d":
        import mesh3d
        result = mesh3d.render_character(c, h_px, mouth, blink, expr, arm, look, side, legs, head_dy,
                                         pose, lean, hold, viseme=viseme)
        if len(_sprite_cache) > 3000:
            _sprite_cache.clear()
        _sprite_cache[key] = result
        return result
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

    legs_img, legs_d = img, d
    upper = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0)) if lean else img
    d = ImageDraw.Draw(upper, "RGBA") if lean else d
    if expr == "sleep":
        blink, expr = True, None
    kid, old, male, t = c["kid"], c["old"], c["male"], c["type"]
    lk = c.get("look") or {}
    skin, shirt, pants, hair = c["skin"], c["shirt"], c["pants"], c["hair_c"]
    accent = c.get("accent") or (245, 245, 245)
    hr, hy = (15, 16) if kid else (12, 13)
    hy += head_dy
    tt, tb = (32, 64) if kid else (27, 62)
    sw0 = 10 if kid else 11
    sw = sw0 + {"slim": -1.5, "chubby": 2.8}.get(lk.get("build"), 0)
    fw, fh = {"oval": (0.92, 1.06), "wide": (1.08, 0.96)}.get(lk.get("face"), (1.0, 1.0))
    hrx, hry = hr * fw, hr * fh
    style = lk.get("hair") or {"boy": "spiky", "girl": "pigtails", "woman": "long", "grandpa": "grandpa",
                               "grandma": "bun", "teacher": "bun"}.get(t, "short")
    outfit = lk.get("outfit") or ("saree" if t == "teacher" else "shirt" if male else "dress")
    if t in UNIFORM:
        outfit = "uniform"
    skin_dark = tuple(max(0, int(v * 0.85)) for v in skin)
    darker = lambda col, k=35: tuple(max(0, v - k) for v in col[:3])
    thin = max(1, int(0.5 * u))

    # --- hair behind the head
    if style == "long":
        d.rounded_rectangle(box(-hrx - 2.5, hy - hry + 2, hrx + 2.5, tt + 12), radius=hr * u,
                            fill=hair, outline=OUTLINE, width=ow)
    elif style == "curly_long":
        for yy in range(int(hy - 4), int(tt + 11), 4):
            for sx in (-1, 1):
                ell(sx * (hrx + 1.2), yy, 4.3, 4.3, hair)
        d.rounded_rectangle(box(-hrx - 1.5, hy - hry + 2, hrx + 1.5, tt + 8), radius=hr * u, fill=hair)
    elif style == "bob":
        d.rounded_rectangle(box(-hrx - 2.6, hy - hry - 1, hrx + 2.6, hy + hry * 0.62), radius=hr * 0.8 * u,
                            fill=hair, outline=OUTLINE, width=ow)
    elif style == "ponytail":
        ell(-(hrx + 3.8), hy + 2, 4.4, 10, hair)
    elif style == "bun":
        ell(0, hy - hry - 2.5, 5.5, 4.4, hair)
    # --- legs and shoes (they swing while walking)
    up_d = d
    d = legs_d
    leg_c = pants if (male or outfit == "kurti") else skin
    if outfit == "shorts":
        leg_c = skin
    lx = 4.5 + max(0, sw - sw0) * 0.35
    shoe = lk.get("shoe") or (50, 45, 50)
    for sx in (-1, 1):
        x0 = sx * lx
        if pose == "sit":                 # thighs along the seat towards where they look, shins down
            f = look if look else 1
            knee = (x0 * 0.5 + f * 11, tb + 0.5 + (sx * f) * 0.6)
            foot = (knee[0] + f * 1.5, tb + 24)
            line([(x0, tb - 2), knee, foot], OUTLINE, 7.6)
            line([(x0, tb - 2), knee, foot], leg_c if outfit != "shorts" else skin, 6.4)
            if outfit == "shorts":
                line([(x0, tb - 2), knee], OUTLINE, 8.4)
                line([(x0, tb - 2), knee], pants, 7.3)
            ell(foot[0] + f * 1.6, foot[1] + 3.2, 5, 2.6, shoe)
            continue
        fx = x0 + sx * legs * 1.6
        lift = (1.5 + abs(legs) * 0.6) if legs and (sx * legs) > 0 else 0
        line([(x0, tb - 2), (fx, 94 - lift)], OUTLINE, 7.4)
        line([(x0, tb - 2), (fx, 94 - lift)], leg_c, 6.3)
        if outfit == "shorts":
            k = 0.42
            line([(x0, tb - 2), (x0 + (fx - x0) * k, tb - 2 + (94 - lift - tb + 2) * k)], OUTLINE, 8.4)
            line([(x0, tb - 2), (x0 + (fx - x0) * k, tb - 2 + (94 - lift - tb + 2) * k)], pants, 7.3)
        ell(fx + sx * 1.2, 97.5 - lift, 5, 2.6, shoe)
    d = up_d
    # --- body
    if male:
        long_top = outfit == "kurta"
        bot = tb + (9 if long_top else 2)
        d.rounded_rectangle(box(-sw, tt, sw, bot), radius=5 * u, fill=shirt, outline=OUTLINE, width=ow)
        if not long_top:
            d.rectangle(box(-sw + 0.5, tb - 2, sw - 0.5, tb + 1.5), fill=pants)
            d.line([P(-sw, tb - 2), P(sw, tb - 2)], fill=OUTLINE, width=ow)
        if t in ("officer", "guard"):
            # badge, tie / shoulder straps
            d.polygon([P(-6.5, tt + 6), P(-4.5, tt + 9.5), P(-6.5, tt + 13), P(-8.5, tt + 9.5)],
                      fill=(245, 200, 60), outline=OUTLINE)
            if t == "officer":
                d.polygon([P(-1.2, tt + 1), P(1.2, tt + 1), P(1.8, tt + 15), P(0, tt + 18), P(-1.8, tt + 15)],
                          fill=(30, 30, 40))
            else:
                for sx in (-1, 1):
                    d.rectangle(box(sx * sw - 3.5 * (sx > 0) - 0.5 * (sx < 0), tt + 0.5,
                                    sx * sw + 0.5 * (sx > 0) + 3.5 * (sx < 0), tt + 3), fill=darker(shirt, 60))
                d.line([P(-1, tt + 1), P(-1, tb - 3)], fill=darker(shirt, 50), width=max(1, int(0.5 * u)))
                for by in (tt + 6, tt + 13, tt + 20):
                    ell(-1, by, 0.7, 0.7, (240, 220, 120), outline=None)
                d.line([P(3, tt + 2), P(8, tt + 10)], fill=(200, 40, 40), width=max(1, int(0.7 * u)))
                ell(8.2, tt + 10.6, 1.3, 0.9, (200, 200, 210))
        elif t == "doctor":
            inner = (150, 200, 240)
            d.polygon([P(-3.5, tt), P(3.5, tt), P(2.2, tb - 2), P(-2.2, tb - 2)], fill=inner)
            d.polygon([P(-3.5, tt), P(0, tt + 5), P(3.5, tt)], fill=(250, 250, 250), outline=OUTLINE)
            for sx in (-1, 1):
                d.line([P(sx * 3.5, tt), P(sx * 2.2, tb - 2)], fill=OUTLINE, width=ow)
            d.arc(box(-6.5, tt - 3, 6.5, tt + 12), 20, 160, fill=(70, 75, 85), width=max(1, int(0.9 * u)))
            d.line([P(5.8, tt + 6), P(6.5, tt + 14)], fill=(70, 75, 85), width=max(1, int(0.9 * u)))
            ell(6.5, tt + 15, 1.6, 1.6, (180, 185, 195))
            d.rectangle(box(-9, tt + 10, -5, tt + 14), fill=(250, 250, 250), outline=OUTLINE)
            d.line([P(-8, tt + 10), P(-8, tt + 13)], fill=(40, 90, 200), width=max(1, int(0.6 * u)))
        elif outfit == "kurta":
            d.rectangle(box(-3, tt - 0.5, 3, tt + 1.8), fill=darker(shirt, 25))
            d.line([P(0, tt + 1), P(0, tt + 13)], fill=darker(shirt, 45), width=max(1, int(0.6 * u)))
            for by in (tt + 4, tt + 8, tt + 12):
                ell(0, by, 0.8, 0.8, accent, outline=None)
            for sx in (-1, 1):
                d.line([P(sx * (sw - 0.5), bot - 6), P(sx * (sw - 0.5), bot)], fill=darker(shirt, 45), width=thin)
            d.line([P(-sw + 1, bot - 1.2), P(sw - 1, bot - 1.2)], fill=accent, width=max(1, int(0.9 * u)))
        elif outfit == "jacket":
            d.polygon([P(-3.4, tt), P(3.4, tt), P(3.4, tb - 2), P(-3.4, tb - 2)], fill=accent)
            for sx in (-1, 1):
                d.line([P(sx * 3.4, tt), P(sx * 3.4, tb - 2)], fill=OUTLINE, width=ow)
                d.polygon([P(sx * 3.4, tt), P(sx * 7, tt), P(sx * 3.4, tt + 8)], fill=darker(shirt, 30))
            d.chord(box(-3.4, tt - 2.5, 3.4, tt + 3), 0, 180, fill=skin_dark)
        elif outfit == "hoodie":
            d.rounded_rectangle(box(-sw + 1.5, tt - 1.5, sw - 1.5, tt + 3.5), radius=2.5 * u, fill=darker(shirt, 30),
                                outline=OUTLINE, width=thin)
            for sx in (-1, 1):
                d.line([P(sx * 1.6, tt + 3), P(sx * 1.8, tt + 10)], fill=accent, width=max(1, int(0.7 * u)))
            d.rounded_rectangle(box(-6.5, tb - 11, 6.5, tb - 4), radius=2 * u, outline=darker(shirt, 50),
                                width=max(1, int(0.7 * u)))
        elif outfit in ("tshirt", "stripes", "shorts"):
            if outfit == "stripes":
                yy = tt + 8
                while yy < tb - 4:
                    d.line([P(-sw + 0.9, yy), P(sw - 0.9, yy)], fill=accent, width=max(1, int(1.7 * u)))
                    yy += 6
            else:
                ell(0, tt + 12, 3.4, 3.4, accent, width=thin)                   # print on the chest
                ell(0, tt + 12, 1.4, 1.4, darker(accent, 60), outline=None)
            d.chord(box(-3.6, tt - 2.5, 3.6, tt + 3), 0, 180, fill=skin_dark, outline=OUTLINE, width=thin)
        else:
            d.polygon([P(-3.5, tt), P(0, tt + 4.5), P(3.5, tt)], fill=(250, 250, 250), outline=OUTLINE)
        if t == "shopkeeper":
            apron = (45, 140, 95)
            d.rounded_rectangle(box(-sw + 2.5, tt + 7, sw - 2.5, tb + 3), radius=2 * u, fill=apron,
                                outline=OUTLINE, width=ow)
            for sx in (-1, 1):
                d.line([P(sx * (sw - 3), tt + 7), P(sx * 3, tt)], fill=apron, width=max(1, int(1.2 * u)))
            d.rectangle(box(-4, tt + 14, 4, tt + 19), fill=darker(apron, 25), outline=OUTLINE)
    else:
        if outfit == "top_skirt":
            d.polygon([P(-sw + 0.5, tb - 6), P(sw - 0.5, tb - 6), P(sw + 5, tb + 7), P(-sw - 5, tb + 7)],
                      fill=pants, outline=OUTLINE, width=ow)
            for x in (-4.5, 0, 4.5):
                d.line([P(x, tb - 5), P(x * 1.45, tb + 6.5)], fill=darker(pants, 30), width=max(1, int(0.6 * u)))
            d.rounded_rectangle(box(-sw + 1, tt, sw - 1, tb - 4), radius=4 * u, fill=shirt, outline=OUTLINE, width=ow)
            d.chord(box(-3.6, tt - 2.5, 3.6, tt + 3), 0, 180, fill=skin_dark)
            ell(0, tt + 10, 1.6, 1.6, accent, outline=None)
        elif outfit == "kurti":
            d.rounded_rectangle(box(-sw, tt, sw, tb + 10), radius=4 * u, fill=shirt, outline=OUTLINE, width=ow)
            d.line([P(-sw + 0.6, tb + 8.2), P(sw - 0.6, tb + 8.2)], fill=accent, width=max(1, int(1.3 * u)))
            d.polygon([P(-3, tt), P(0, tt + 5), P(3, tt)], fill=skin_dark)
            for x in (-3, 0, 3):
                ell(x, tt + 14, 0.9, 0.9, accent, outline=None)
            if not kid:                       # dupatta over one shoulder
                d.line([P(-sw - 0.5, tt + 1), P(sw - 1, tt + 17)], fill=OUTLINE, width=max(1, int(3.2 * u)))
                d.line([P(-sw - 0.5, tt + 1), P(sw - 1, tt + 17)], fill=accent, width=max(1, int(2.4 * u)))
        else:
            d.polygon([P(-sw + 1, tt), P(sw - 1, tt), P(sw + 6, tb + 8), P(-sw - 6, tb + 8)],
                      fill=shirt, outline=OUTLINE, width=ow)
            d.rounded_rectangle(box(-sw + 1, tt, sw - 1, tt + 12), radius=4 * u, fill=shirt)
            d.line([P(-sw - 5.5, tb + 5.5), P(sw + 5.5, tb + 5.5)],
                   fill=darker(shirt), width=max(1, int(1.2 * u)))
            if outfit == "frock":
                d.line([P(-sw - 0.2, tt + 12), P(sw + 0.2, tt + 12)], fill=accent, width=max(1, int(1.6 * u)))
                ell(0, tt + 12, 1.8, 1.3, accent, width=thin)
                for sx in (-1, 1):
                    d.pieslice(box(sx * 3.2 - 3.2, tt - 2, sx * 3.2 + 3.2, tt + 4), 0, 180, fill=(250, 250, 250),
                               outline=OUTLINE, width=thin)
            elif outfit == "dress" and not kid:
                d.polygon([P(-3, tt), P(0, tt + 5), P(3, tt)], fill=skin_dark)
        if t == "teacher":       # saree pallu across the body, with a golden border
            sash = (min(255, shirt[0] + 60), min(255, shirt[1] + 40), min(255, shirt[2] + 50))
            d.polygon([P(-sw + 2, tt), P(-sw + 7, tt), P(sw + 4, tb + 6), P(sw - 2, tb + 7)], fill=sash)
            d.line([P(-sw + 7, tt), P(sw + 4, tb + 6)], fill=(240, 195, 70), width=max(1, int(1.0 * u)))
            d.line([P(-sw + 2, tt), P(sw - 2, tb + 7)], fill=(240, 195, 70), width=max(1, int(1.0 * u)))
    if lk.get("bag"):                    # school bag straps
        for sx in (-1, 1):
            d.line([P(sx * (sw - 3.2), tt + 0.5), P(sx * (sw - 2.4), tb - 7)], fill=OUTLINE, width=max(1, int(2.2 * u)))
            d.line([P(sx * (sw - 3.2), tt + 0.5), P(sx * (sw - 2.4), tb - 7)], fill=accent, width=max(1, int(1.5 * u)))
    if style == "plaits":                # two braids over the shoulders
        for sx in (-1, 1):
            x, y = sx * (hrx + 0.6), hy + 3
            while y < tt + 13:
                ell(x, y, 2.6, 2.9, hair, width=thin)
                y += 3.8
            ell(x, y - 0.5, 2.0, 1.4, accent, width=thin)

    # --- arms
    sh_y = tt + 4
    L = (tb - 4) - sh_y
    act_hand = (side * sw, tb - 3)
    for sx in (-1, 1):
        shoulder = (sx * (sw - 1.5), sh_y)
        acting = sx == side
        kind = arm[0] if isinstance(arm, tuple) else arm
        if acting and kind == "wave":
            a = math.radians(arm[1])
            hand = (shoulder[0] + sx * L * math.sin(a), shoulder[1] - L * math.cos(a))
            elbow = (shoulder[0] + sx * L * 0.55, shoulder[1] - L * 0.1)
            pts = [shoulder, elbow, hand]
        elif acting and kind == "point":
            hand = (shoulder[0] + sx * L * 1.05, shoulder[1] - 4)
            pts = [shoulder, hand]
        elif acting and kind == "reach":          # reaching down / out to someone
            hand = (shoulder[0] + sx * L * 0.85, shoulder[1] + L * 0.55)
            elbow = (shoulder[0] + sx * L * 0.48, shoulder[1] + L * 0.12)
            pts = _fabrik_2d(shoulder, hand, (L * 0.58, L * 0.58), elbow)
        elif acting and kind == "write":          # hand up at the board, small writing movements
            ph = arm[1]
            hand = (shoulder[0] + sx * L * (0.62 + 0.06 * (ph % 2)), shoulder[1] - L * (0.78 + 0.05 * (ph // 2)))
            pts = [shoulder, (shoulder[0] + sx * L * 0.55, shoulder[1] - L * 0.2), hand]
        elif acting and hold and kind == "rest":  # holding something in front
            hand = (sx * 4.5, sh_y + 12)
            elbow = (shoulder[0] + sx * 3, shoulder[1] + 11)
            pts = _fabrik_2d(shoulder, hand, (L * 0.55, L * 0.55), elbow)
        elif acting and kind == "think":
            hand = (sx * 4, hy + hr - 1)
            elbow = (shoulder[0] + sx * 7, shoulder[1] + 13)
            pts = [shoulder, elbow, hand]
        elif kind == "clap":
            gap = 2.6 if arm[1] else 0.9
            hand = (sx * gap, sh_y + 9)
            elbow = (shoulder[0] + sx * 4, shoulder[1] + 11)
            pts = [shoulder, elbow, hand]
        elif kind == "dance":
            up = (sx == arm[1])
            if up:
                hand = (shoulder[0] + sx * L * 0.55, shoulder[1] - L * 0.95)
                elbow = (shoulder[0] + sx * L * 0.6, shoulder[1] - L * 0.35)
            else:
                hand = (shoulder[0] + sx * L * 0.95, shoulder[1] + L * 0.05)
                elbow = (shoulder[0] + sx * L * 0.5, shoulder[1] + L * 0.2)
            pts = [shoulder, elbow, hand]
        elif pose == "sit":                     # hands resting on the lap
            f = look if look else 1
            hand = (f * 7 + sx * 2, tb - 1)
            pts = [shoulder, (shoulder[0] + sx * 2.5, tb - 6), hand]
        else:
            swing = -legs * 1.2 * sx if legs else 0
            hand = (shoulder[0] + sx * 4 + swing, tb - 3)
            pts = [shoulder, hand]
        line(pts, OUTLINE, 6.4)
        line(pts, shirt, 5)
        ell(hand[0], hand[1], 2.8, 2.8, skin)
        if acting:
            act_hand = hand
    if isinstance(arm, tuple) and arm[0] == "write":
        ell(act_hand[0], act_hand[1] - 2.6, 0.9, 2.2, (250, 250, 245), width=thin)          # chalk
    if hold:
        _draw_held(d, P, ell, u, hold, act_hand, side, accent, OUTLINE)

    # --- neck and head
    d.rectangle(box(-2.6, hy + hry - 4, 2.6, tt + 1), fill=skin_dark)
    er = lk.get("ear", 1.0)
    for sx in (-1, 1):
        ell(sx * hrx, hy + 1, 2.6 * er, 3 * er, skin)
    ell(0, hy, hrx, hry, skin)
    if lk.get("earrings"):
        for sx in (-1, 1):
            ell(sx * hrx, hy + 1 + 3 * er + 0.8, 0.9, 0.9, (245, 200, 60), width=thin)

    # --- face
    es = lk.get("eyes", "round")
    ex, ey = (4.6 if not kid else 5.4) * fw, hy - 1
    erx, ery = (3.0, 3.6) if not kid else (3.5, 4.3)
    if es == "big":
        erx, ery = erx * 1.15, ery * 1.15
    elif es == "small":
        erx, ery = erx * 0.78, ery * 0.8
    if expr == "surprised":
        erx, ery = erx * 1.15, ery * 1.25
    lashes = not male and es != "dot"
    for sx in (-1, 1):
        cx = sx * ex
        if blink or expr == "laugh":
            if expr == "laugh":
                d.arc(box(cx - erx, ey - ery * 0.6, cx + erx, ey + ery * 0.9), 200, 340, fill=OUTLINE,
                      width=max(1, int(0.9 * u)))
            else:
                d.line([P(cx - erx, ey + 0.4), P(cx + erx, ey + 0.4)], fill=OUTLINE, width=max(1, int(0.9 * u)))
        elif es == "dot":
            ell(cx + look * 0.9, ey + 0.3, erx * 0.52, ery * 0.58, (30, 30, 40), outline=None)
            ell(cx + look * 0.9 + 0.5, ey - 0.6, 0.55, 0.55, (255, 255, 255), outline=None)
        else:
            ell(cx, ey, erx, ery, (255, 255, 255), width=max(1, int(0.45 * u)))
            pr = (1.5 if expr == "surprised" else 1.8) * {"big": 1.15, "small": 0.85}.get(es, 1.0)
            ell(cx + look * 1.1, ey + 0.4, pr, pr * 1.1, (30, 30, 40), outline=None)
            ell(cx + look * 1.1 + 0.6, ey - 0.4, 0.5, 0.5, (255, 255, 255), outline=None)
            if es == "big":
                ell(cx + look * 1.1 - 0.5, ey + 1.0, 0.3, 0.3, (255, 255, 255), outline=None)
            if es == "sleepy" and expr != "surprised":
                d.chord(box(cx - erx - 0.4, ey - ery - 0.4, cx + erx + 0.4, ey + ery * 0.5), 180, 360, fill=skin)
                d.line([P(cx - erx, ey - ery * 0.22), P(cx + erx, ey - ery * 0.22)], fill=OUTLINE,
                       width=max(1, int(0.7 * u)))
        if lashes and not blink:
            for k in (0, 1):
                d.line([P(cx + sx * erx * 0.55, ey - ery * 0.75 + k * 1.1),
                        P(cx + sx * (erx * 0.55 + 1.7), ey - ery * 0.75 - 1.1 + k * 1.6)],
                       fill=OUTLINE, width=max(1, int(0.55 * u)))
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
               width=max(1, int(1.1 * lk.get("brow", 1.0) * u)))
    # beard (around the jaw)
    my_b = hy + 6.4
    if lk.get("beard"):
        d.chord(box(-hrx * 0.86, hy - 5, hrx * 0.86, hy + hry + 0.8), 12, 168, fill=hair, outline=OUTLINE,
                width=thin)
        d.chord(box(-3.6, my_b - 1.6, 3.6, my_b + 3.2), 0, 360, fill=skin)          # skin around the mouth
    # nose
    ns = lk.get("nose", "dot")
    if ns == "button":
        ell(0, hy + 2.4, 1.7, 1.4, skin_dark, outline=darker(skin_dark, 30), width=thin)
    elif ns == "long":
        ell(0.3, hy + 1.7, 1.15, 2.3, skin_dark, outline=None)
        d.arc(box(-1.4, hy + 2.2, 1.8, hy + 4.2), 20, 160, fill=darker(skin_dark, 30), width=thin)
    elif ns == "wide":
        ell(0, hy + 2.8, 2.4, 1.25, skin_dark, outline=None)
        for sx in (-1, 1):
            ell(sx * 1.0, hy + 3.1, 0.45, 0.35, darker(skin_dark, 50), outline=None)
    else:
        ell(0, hy + 2.6, 1.3, 1.0, skin_dark, outline=None)
    # blush / freckles
    if kid or not male:
        for sx in (-1, 1):
            ell(sx * (ex + 2.4), hy + 4.4, 2.2, 1.3, (240, 120, 120, 110), outline=None)
    if lk.get("freckles"):
        for sx in (-1, 1):
            for fx_, fy_ in ((0, 0), (1.4, 0.7), (-1.2, 0.9)):
                ell(sx * (ex + 0.8) + fx_, hy + 3 + fy_, 0.35, 0.35, darker(skin, 70), outline=None)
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
    elif lk.get("mouth") == "grin":
        d.chord(box(-3.4, my - 2.0, 3.4, my + 2.2), 0, 180, fill=(252, 252, 252), outline=OUTLINE, width=thin)
    elif lk.get("mouth") == "smirk":
        d.arc(box(-2.4, my - 2.6, 4.0, my + 1.0), 20, 140, fill=OUTLINE, width=max(1, int(0.8 * u)))
    else:
        d.arc(box(-3, my - 2.4, 3, my + 1.4), 25, 155, fill=OUTLINE, width=max(1, int(0.8 * u)))
    # mustache
    if lk.get("mustache") or t in ("grandpa", "shopkeeper"):
        for sx in (-1, 1):
            ell(sx * 2.4, hy + 4.3, 2.8, 1.3, hair, width=max(1, int(0.35 * u)))
    if lk.get("bindi"):
        ell(0, hy - 5.5, 0.9, 0.9, (220, 40, 60), outline=None)

    # --- hair (front)
    hb = box(-hrx - 0.9, hy - hry - 1.4, hrx + 0.9, hy + hry - (10 if not kid else 12))
    top = hy - hry
    if style == "short":
        d.pieslice(hb, 172, 368, fill=hair, outline=OUTLINE, width=ow)
    elif style == "spiky":
        d.pieslice(hb, 175, 365, fill=hair, outline=OUTLINE, width=ow)
        for x in (-8, -2, 4):
            d.polygon([P(x - 3, top + 2), P(x + 1, top - 4.5), P(x + 4, top + 2)], fill=hair)
    elif style == "side":
        d.pieslice(hb, 175, 365, fill=hair, outline=OUTLINE, width=ow)
        d.polygon([P(-hrx - 0.6, hy - hry * 0.25), P(-hrx * 0.3, top - 3.2), P(hrx * 0.95, top + 1.5),
                   P(hrx * 0.1, hy - hry * 0.5)], fill=hair, outline=OUTLINE)
    elif style == "curly":
        d.pieslice(hb, 178, 362, fill=hair, outline=OUTLINE, width=ow)
        for a in range(185, 360, 21):
            ra = math.radians(a)
            ell((hrx + 0.2) * math.cos(ra), hy + (hry + 0.2) * math.sin(ra) + 1.2, 3.5, 3.5, hair, width=thin)
    elif style == "puff":
        d.pieslice(hb, 175, 365, fill=hair, outline=OUTLINE, width=ow)
        d.polygon([P(-hrx - 0.4, hy - hry * 0.25), P(-hrx * 0.85, top - 2.2), P(-hrx * 0.25, top - 4.6),
                   P(hrx * 0.45, top - 3.8), P(hrx * 0.95, top - 0.2), P(hrx * 0.35, top + 2.4),
                   P(-hrx * 0.35, top + 3.2)], fill=hair, outline=OUTLINE)
        d.line([P(-hrx * 0.5, top - 1.5), P(hrx * 0.3, top - 2.4)], fill=darker(hair, -45), width=thin)
    elif style == "buzz":
        d.chord(box(-hrx - 0.4, top - 0.8, hrx + 0.4, hy - hry * 0.15), 180, 360, fill=hair,
                outline=OUTLINE, width=thin)
        for x in (-6, -2, 2, 6):                                   # short-cut texture
            d.line([P(x, top + 0.6), P(x + 0.8, top + 2.2)], fill=darker(hair, -40), width=thin)
    elif style in ("balding", "grandpa"):
        for sx in (-1, 1):
            ell(sx * (hrx - 1.2), hy - 2.5, 3.2, 4.2, hair)
        if style == "balding":
            d.arc(box(-hrx + 3, top + 0.5, hrx - 3, top + 6), 200, 340, fill=hair, width=max(1, int(0.8 * u)))
    elif style == "pigtails":
        for sx in (-1, 1):
            ell(sx * (hrx + 3), hy + 1, 5, 6, hair)
            ell(sx * (hrx + 0.5), hy - 5, 2.2, 2.2, accent)
        d.pieslice(hb, 170, 370, fill=hair, outline=OUTLINE, width=ow)
    elif style == "bob":
        d.chord(box(-hrx - 1, top - 1.4, hrx + 1, hy + hry * 0.05), 180, 360, fill=hair, outline=OUTLINE, width=ow)
    elif style == "bun":
        d.pieslice(hb, 175, 365, fill=hair, outline=OUTLINE, width=ow)
    else:                                  # long, curly_long, ponytail, plaits: parted fringe
        d.pieslice(hb, 165, 375, fill=hair, outline=OUTLINE, width=ow)
        d.pieslice(box(-hrx - 0.6, top - 1, 5, hy - 2), 180, 290, fill=hair)
        if style == "ponytail":
            ell(-(hrx - 0.5), hy - hry * 0.45, 1.9, 1.9, accent, width=thin)
    if lk.get("headband"):
        d.arc(box(-hrx - 0.4, top - 0.8, hrx + 0.4, hy + hry * 0.9), 200, 340, fill=accent, width=max(1, int(1.6 * u)))
    if c.get("glasses"):
        gc = (60, 60, 70)
        for sx in (-1, 1):
            d.ellipse(box(sx * ex - 3.8, ey - 3.6, sx * ex + 3.8, ey + 3.6), outline=gc,
                      width=max(1, int(0.7 * u)))
        d.line([P(-ex + 3.8, ey), P(ex - 3.8, ey)], fill=gc, width=max(1, int(0.7 * u)))
    if t in ("officer", "guard"):
        cap = (30, 42, 85) if t == "officer" else (70, 60, 45)
        d.rounded_rectangle(box(-hr - 1, hy - hr - 6, hr + 1, hy - hr + 4.5), radius=3 * u, fill=cap,
                            outline=OUTLINE, width=ow)
        d.polygon([P(-hr - 1.5, hy - hr + 3.5), P(hr + 4.5, hy - hr + 3.5), P(hr + 3, hy - hr + 6.5),
                   P(-hr - 1.5, hy - hr + 6)], fill=(20, 20, 28), outline=OUTLINE)
        ell(0, hy - hr - 1, 2.2, 2.2, (245, 200, 60))
    elif c.get("hat"):
        cap = c["hat"]
        d.chord(box(-hr - 0.5, hy - hr - 3, hr + 0.5, hy - hr + 9), 180, 360, fill=cap, outline=OUTLINE, width=ow)
        d.polygon([P(-hr * side * 0.2 - 2, hy - hr + 3), P(hr * side + 6 * side, hy - hr + 3.5),
                   P(hr * side + 5 * side, hy - hr + 5.5), P(-hr * side * 0.2 - 2, hy - hr + 5)],
                  fill=darker(cap, 30), outline=OUTLINE)
        ell(0, hy - hr - 2.6, 1.3, 1.0, darker(cap, 40), outline=None)

    if lean:
        hip = P(0, tb - 2)
        upper = upper.rotate(-lean, center=hip, resample=Image.BICUBIC)
        img = legs_img
        img.alpha_composite(upper)
    sprite = img.resize((Wc // SS, Hc // SS), Image.LANCZOS)
    result = _shade((sprite, Wc // SS // 2, int(112 * u / SS)))
    if len(_sprite_cache) > 3000:
        _sprite_cache.clear()
    _sprite_cache[key] = result
    return result


def draw_ghost(c, h_px, mouth=0, blink=False, expr=None, arm="rest", look=0, side=1, head_dy=0):
    """A friendly cartoon ghost: a soft white sheet with a wavy bottom, big eyes, small stubby arms.
    Same frame as a person (head top at the same place), so bubbles and effects line up."""
    u = SS * h_px / 100.0
    Wc, Hc = int(96 * u), int(114 * u)
    img = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    ow = max(1, int(0.6 * u))
    body = (246, 248, 255, 232)
    edge = (150, 160, 200)

    def P(x, y):
        return ((x + 48) * u, (y + 12) * u)

    def box(x0, y0, x1, y1):
        a, b = P(x0, y0), P(x1, y1)
        return [a[0], a[1], b[0], b[1]]

    def ell(x, y, rx, ry, fill, outline=edge, width=None):
        d.ellipse(box(x - rx, y - ry, x + rx, y + ry), fill=fill, outline=outline,
                  width=ow if width is None else width)

    hy = 16 + head_dy
    r = 16
    # --- the sheet: dome on top, sides widening, wavy hem
    pts = [(r * math.cos(math.radians(a)), hy + r * math.sin(math.radians(a))) for a in range(180, 361, 10)]
    pts += [(r + 2, hy + 30), (21, 84)]
    for i in range(41):
        x = 21 - 42 * i / 40.0
        pts.append((x, 86 + 4.5 * math.sin(i / 40.0 * 4 * math.pi + c["phase"])))
    pts += [(-21, 84), (-r - 2, hy + 30)]
    d.polygon([P(*q) for q in pts], fill=body, outline=edge)
    d.line([P(*q) for q in pts + pts[:1]], fill=edge, width=ow, joint="curve")

    # --- little arms
    for sx in (-1, 1):
        sh = (sx * (r + 0.5), 42)
        acting = sx == side
        kind = arm[0] if isinstance(arm, tuple) else arm
        if acting and kind == "wave":
            a = math.radians(arm[1])
            hand = (sh[0] + sx * 12 * math.sin(a), sh[1] - 12 * math.cos(a))
        elif acting and kind == "point":
            hand = (sh[0] + sx * 13, sh[1] - 3)
        elif kind == "dance":
            hand = (sh[0] + sx * 8, sh[1] - 11) if sx == arm[1] else (sh[0] + sx * 11, sh[1] + 3)
        elif kind == "clap":
            hand = (sx * (2.5 if arm[1] else 1), 50)
        else:
            hand = (sh[0] + sx * 6, sh[1] + 8)
        d.line([P(*sh), P(*hand)], fill=edge, width=max(1, int(7.4 * u)))
        d.line([P(*sh), P(*hand)], fill=body, width=max(1, int(6 * u)))
        ell(hand[0], hand[1], 3.2, 3.2, body)

    # --- face
    ex, ey = 6, hy - 1
    erx, ery = (3.4, 4.6) if expr != "surprised" else (4, 5.6)
    for sx in (-1, 1):
        cx = sx * ex
        if blink or expr == "laugh":
            if expr == "laugh":
                d.arc(box(cx - erx, ey - 1.5, cx + erx, ey + 3), 200, 340, fill=OUTLINE, width=max(1, int(1 * u)))
            else:
                d.line([P(cx - erx, ey + 0.5), P(cx + erx, ey + 0.5)], fill=OUTLINE, width=max(1, int(1 * u)))
        else:
            ell(cx + look * 0.9, ey, erx, ery, (30, 32, 60), outline=None)
            ell(cx + look * 0.9 + 1.1, ey - 1.6, 1.1, 1.3, (255, 255, 255), outline=None)
        by = ey - ery - 2
        if expr == "angry":
            d.line([P(sx * 3, by + 1.6), P(sx * 8.5, by - 0.6)], fill=(70, 75, 110), width=max(1, int(1.1 * u)))
        elif expr == "sad":
            d.line([P(sx * 3, by - 1), P(sx * 8.5, by + 0.8)], fill=(70, 75, 110), width=max(1, int(1.1 * u)))
        elif expr == "surprised":
            d.arc(box(sx * ex - 3.5, by - 2.5, sx * ex + 3.5, by + 1), 200, 340, fill=(70, 75, 110),
                  width=max(1, int(1.0 * u)))
        ell(sx * (ex + 4), hy + 5.5, 2.6, 1.5, (255, 150, 180, 150), outline=None)       # blush
    my = hy + 8
    if mouth > 0:
        mw, mh = 2.8 + mouth * 0.5, 1.2 + mouth * 1.4
        if expr == "surprised":
            mw = mh * 0.85
        ell(0, my + mh * 0.3, mw, mh, (90, 40, 70), outline=OUTLINE, width=max(1, int(0.5 * u)))
        if mouth >= 2:
            ell(0, my + mh * 0.8, mw * 0.6, mh * 0.35, (240, 120, 150), outline=None)
    elif expr == "surprised":
        ell(0, my + 0.6, 2, 2.6, (90, 40, 70), outline=OUTLINE, width=max(1, int(0.5 * u)))
    elif expr == "sad":
        d.arc(box(-3.5, my, 3.5, my + 4.5), 200, 340, fill=OUTLINE, width=max(1, int(0.9 * u)))
    elif expr == "angry":
        d.line([P(-3, my + 1), P(3, my + 1)], fill=OUTLINE, width=max(1, int(0.9 * u)))
    else:
        d.chord(box(-4.5, my - 2.6, 4.5, my + 3), 0, 180, fill=(90, 40, 70), outline=OUTLINE,
                width=max(1, int(0.5 * u)))
        ell(0, my + 1.8, 2, 0.9, (240, 120, 150), outline=None)
    sprite = img.resize((Wc // SS, Hc // SS), Image.LANCZOS)
    return sprite, Wc // SS // 2, int(112 * u / SS)


def draw_animal(c, h_px, mouth=0, blink=False, expr=None, arm="rest", look=0, legs=0, head_dy=0):
    """A sitting dog or cat that talks: big head, blinking eyes, moving mouth and a wagging tail."""
    u = SS * h_px / 100.0
    Wc, Hc = int(120 * u), int(114 * u)
    img = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    ow = max(1, int(0.8 * u))

    def P(x, y):
        return ((x + 60) * u, (y + 12) * u)

    def box(x0, y0, x1, y1):
        a, b = P(x0, y0), P(x1, y1)
        return [a[0], a[1], b[0], b[1]]

    def ell(x, y, rx, ry, fill, outline=OUTLINE, width=None):
        d.ellipse(box(x - rx, y - ry, x + rx, y + ry), fill=fill, outline=outline,
                  width=ow if width is None else width)

    dog = c["type"] == "dog"
    fur = c["shirt"]
    light = tuple(min(255, v + 45) for v in fur)
    dark = tuple(max(0, v - 55) for v in fur)
    tail = math.radians(arm[1]) if isinstance(arm, tuple) and arm[0] == "tail" else 0.3
    hy = 38 + head_dy
    # tail behind the body
    base = (16, 80)
    tl = 24 if dog else 30
    tip = (base[0] + math.sin(tail) * tl * 0.9, base[1] - math.cos(tail) * tl)
    mid = ((base[0] + tip[0]) / 2 + (6 if not dog else 3), (base[1] + tip[1]) / 2 + 2)
    w = max(1, int((5.5 if dog else 4.2) * u))
    d.line([P(*base), P(*mid), P(*tip)], fill=OUTLINE, width=w + 2 * ow, joint="curve")
    d.line([P(*base), P(*mid), P(*tip)], fill=fur, width=w, joint="curve")
    ell(tip[0], tip[1], w / u / 2 + 0.3, w / u / 2 + 0.3, light if dog else fur)
    # body (sitting)
    ell(4, 74, 21, 19, fur)
    ell(0, 79, 11, 13, light, outline=None)
    # back paws and front legs (they step when walking)
    for sx in (-1, 1):
        ell(sx * 15 + 4, 95, 8, 4.5, fur)
    for sx in (-1, 1):
        lx = sx * 6 + (legs * sx * 1.5 if legs else 0)
        d.rounded_rectangle(box(lx - 3.6, 72, lx + 3.6, 97), radius=3 * u, fill=fur, outline=OUTLINE, width=ow)
        ell(lx, 97.5, 4.6, 2.6, light)
    # collar
    if dog:
        d.rounded_rectangle(box(-13, hy + 17, 13, hy + 21), radius=2 * u, fill=c["pants"], outline=OUTLINE, width=ow)
        ell(0, hy + 23, 2.4, 2.4, (245, 200, 60))
    # ears
    if dog:
        droop = 4 if expr == "sad" else 0
        for sx in (-1, 1):
            d.ellipse(box(sx * 20 - 6, hy - 14 + droop, sx * 20 + 6, hy + 12 + droop), fill=dark, outline=OUTLINE,
                      width=ow)
    else:
        for sx in (-1, 1):
            d.polygon([P(sx * 6, hy - 16), P(sx * 19, hy - 25), P(sx * 19, hy - 6)], fill=fur, outline=OUTLINE)
            d.polygon([P(sx * 9, hy - 15), P(sx * 17, hy - 21), P(sx * 17, hy - 9)], fill=(245, 170, 180))
    # head
    ell(0, hy, 19 if dog else 18, 17 if dog else 16, fur)
    if not dog:
        for k in (-1, 0, 1):
            d.line([P(k * 3, hy - 15), P(k * 3, hy - 10)], fill=dark, width=max(1, int(1.2 * u)))
    # muzzle
    ell(0, hy + 7, 9 if dog else 7, 6.5 if dog else 5, light, outline=None)
    # eyes
    for sx in (-1, 1):
        cx, cy = sx * 7, hy - 2
        rx, ry = (3.2, 3.8) if expr != "surprised" else (3.8, 4.6)
        if blink or expr == "laugh":
            d.arc(box(cx - rx, cy - ry * 0.4, cx + rx, cy + ry), 200, 340, fill=OUTLINE, width=max(1, int(1.0 * u)))
        else:
            ell(cx, cy, rx, ry, (255, 255, 255), width=max(1, int(0.5 * u)))
            if dog:
                ell(cx + look * 1.0, cy + 0.5, 2.2, 2.6, (30, 30, 40), outline=None)
            else:
                ell(cx + look * 1.0, cy + 0.5, 1.1, 2.8, (40, 120, 60), outline=None)
            ell(cx + look * 1.0 + 0.7, cy - 0.6, 0.6, 0.6, (255, 255, 255), outline=None)
        by = cy - ry - 1.5
        if expr == "angry":
            d.line([P(sx * 3.5, by + 1.5), P(sx * 10, by - 0.8)], fill=OUTLINE, width=max(1, int(1.0 * u)))
        elif expr == "sad":
            d.line([P(sx * 3.5, by - 1.2), P(sx * 10, by + 0.8)], fill=OUTLINE, width=max(1, int(1.0 * u)))
    # nose
    if dog:
        ell(0, hy + 4, 3.6, 2.6, (35, 30, 35))
        ell(-1, hy + 3.3, 1, 0.6, (120, 120, 130), outline=None)
    else:
        d.polygon([P(-1.8, hy + 3), P(1.8, hy + 3), P(0, hy + 5)], fill=(240, 120, 140), outline=OUTLINE)
        for sx in (-1, 1):
            for k in (-1, 1):
                d.line([P(sx * 6, hy + 6 + k * 1.2), P(sx * 16, hy + 5 + k * 3)], fill=(80, 70, 70),
                       width=max(1, int(0.5 * u)))
    # mouth
    my = hy + 8.5
    if mouth > 0:
        mh = 1.0 + mouth * 1.3
        ell(0, my + mh * 0.5, 3.2 + mouth * 0.4, mh, (110, 35, 45), width=max(1, int(0.6 * u)))
        if dog and mouth >= 2:
            ell(0, my + mh * 1.1, 2, 1.6, (235, 110, 125), outline=None)
    elif expr in ("happy", "laugh") and dog:
        d.chord(box(-4, my - 2, 4, my + 3.5), 0, 180, fill=(110, 35, 45), outline=OUTLINE)
        ell(0, my + 3, 1.8, 1.5, (235, 110, 125), outline=None)
    else:
        for sx in (-1, 1):
            d.arc(box(sx * 2.4 - 2.4, my - 2.5, sx * 2.4 + 2.4, my + 1), 20, 160, fill=OUTLINE,
                  width=max(1, int(0.8 * u)))
    sprite = img.resize((Wc // SS, Hc // SS), Image.LANCZOS)
    return sprite, Wc // SS // 2, int(112 * u / SS)


# =========================================================================== backgrounds
def _grad(d, W, y0, y1, top, bot):
    for y in range(int(y0), int(y1)):
        t = (y - y0) / max(1, (y1 - y0))
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))


def _tree(d, x, base, s):
    # Warm shaded trunk instead of a single flat rectangle.
    d.rectangle([x - 0.08 * s, base - s, x + 0.08 * s, base], fill=(115, 76, 43), outline=OUTLINE)
    d.rectangle([x - 0.07 * s, base - s, x - 0.015 * s, base], fill=(164, 111, 61))
    d.rectangle([x + 0.035 * s, base - s, x + 0.075 * s, base], fill=(84, 56, 36))
    for dx, dy, r in ((0, -1.25, 0.5), (-0.35, -0.95, 0.4), (0.35, -0.95, 0.4), (0, -0.8, 0.38)):
        cx, cy, rad = x + dx * s, base + dy * s, r * s
        outline_w = max(1, int(s * 0.02))
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad],
                  fill=(42, 112, 54), outline=(35, 82, 45), width=outline_w)
        # Offset nested leaf masses simulate a broad soft key light and give
        # each canopy a rounded, layered volume at the app's 2x render scale.
        inset = 0.10 * rad
        d.ellipse([cx - rad + inset, cy - rad + inset, cx + rad - inset, cy + rad - inset],
                  fill=(67, 151, 69))
        d.ellipse([cx - rad * 0.64, cy - rad * 0.80, cx + rad * 0.34, cy + rad * 0.13],
                  fill=(91, 177, 79, 175))
        d.arc([cx - rad * 0.83, cy - rad * 0.84, cx + rad * 0.84, cy + rad * 0.84],
              205, 335, fill=(145, 206, 105, 190), width=max(1, int(s * 0.012)))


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
        bench_left, bench_right = 0.5 * W2, 0.68 * W2
        bench_y = hz + 0.035 * H2
        d.ellipse([bench_left - 0.01 * W2, bench_y + 0.075 * H2, bench_right + 0.02 * W2,
                   bench_y + 0.105 * H2], fill=(40, 65, 42, 75))
        d.rounded_rectangle([bench_left, bench_y, bench_right, bench_y + 0.034 * H2], radius=6,
                            fill=(125, 76, 43), outline=(75, 48, 36), width=3)
        d.line([(bench_left + 5, bench_y + 5), (bench_right - 5, bench_y + 5)],
               fill=(202, 148, 86), width=max(2, int(0.006 * H2)))
        d.line([(bench_left + 0.06 * W2, bench_y + 0.02 * H2), (bench_right - 0.05 * W2, bench_y + 0.022 * H2)],
               fill=(93, 57, 38, 180), width=2)
        for x in (0.52, 0.66):
            d.polygon([(x * W2, bench_y + 0.025 * H2), (x * W2 + 11, bench_y + 0.025 * H2),
                       (x * W2 + 5, bench_y + 0.095 * H2)], fill=(85, 55, 37), outline=(65, 46, 34))
        # Short, varied strokes read as grass rather than the old confetti-like
        # dots; small flower clusters add controlled colour across the lawn.
        for _ in range(320):
            gx, gy = rng.uniform(0, W2), rng.uniform(hz + 0.12 * H2, H2)
            height = rng.uniform(4, 13) * SS
            shade = rng.choice([(52, 124, 54, 125), (155, 192, 89, 145), (205, 210, 117, 105)])
            d.line([(gx, gy), (gx - rng.uniform(1, 5) * SS, gy - height)],
                   fill=shade, width=max(1, int(1.2 * SS)))
        flower_cols = [(235, 113, 144), (245, 218, 116), (238, 236, 207), (184, 151, 219)]
        for _ in range(26):
            fx, fy = rng.uniform(0.03 * W2, 0.97 * W2), rng.uniform(hz + 0.18 * H2, H2)
            radius = rng.uniform(2.2, 3.5) * SS
            colour = rng.choice(flower_cols)
            for angle in range(0, 360, 90):
                a = math.radians(angle)
                px, py = fx + math.cos(a) * radius * 0.72, fy + math.sin(a) * radius * 0.72
                d.ellipse([px - radius * 0.55, py - radius * 0.55, px + radius * 0.55, py + radius * 0.55],
                          fill=colour)
            d.ellipse([fx - radius * 0.28, fy - radius * 0.28, fx + radius * 0.28, fy + radius * 0.28],
                      fill=(245, 193, 67))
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
            f = s2v._font("regular", int(min(0.06 * H2, 0.07 * W2)))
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
def make_bubble(text, W, H, head_x, head_top, narrator=False, keys=()):
    """Speech bubble (or narrator caption). Words in `keys` (numbers, letters, objects) are highlighted."""
    if re.search(r"[\u0900-\u097F]", text):
        # the Hindi font draws "?" with a wide gap after it: "क्या? !" / "में?  मुझे" - close it up on screen
        text = re.sub(r"\?\s*!", "!?", text)
        text = re.sub(r"\?[ \t]+(?=\S)", "?\u200a", text)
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
    hl = (255, 196, 60) if narrator else (225, 80, 40)
    for ln in lines:
        x = x0 + (bw - s2v._text_w(d, ln, font)) / 2
        if not keys:
            d.text((x, y), ln, font=font, fill=fill)
        else:
            sp = s2v._text_w(d, "a b", font) - s2v._text_w(d, "ab", font)
            for w in ln.split(" "):
                core = w.strip(",.!?;:\"“”()'")
                on = core in keys
                d.text((x, y), w, font=font, fill=hl if on else fill,
                       stroke_width=max(1, fs // 16) if on else 0, stroke_fill=(40, 30, 30) if narrator else (255, 240, 200))
                x += s2v._text_w(d, w, font) + sp
        y += lh
    bbox = layer.getbbox()
    return (layer.crop(bbox), bbox[0], bbox[1]) if bbox else (None, 0, 0)


# =========================================================================== timeline
VOICES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache", "voices.json")


def _tts_cache_path(job):
    import hashlib
    key = hashlib.sha1(("%s|%s|%s|%s" % (job["text"], job["voice"], job["rate"], job["pitch"])).encode("utf-8")).hexdigest()[:24]
    return os.path.join(TTS_CACHE, key + ".mp3")


def _load_tts_cache(path, job):
    """Copy a complete cached recording into a job, ignoring damaged cache entries."""
    import json
    meta = path + ".json"
    if not os.path.isfile(path) or not os.path.isfile(meta):
        return False
    try:
        if os.path.getsize(path) <= 0:
            raise ValueError("empty cached audio")
        with open(meta, encoding="utf-8") as f:
            words = json.load(f)
        if not isinstance(words, list) or any(
                not isinstance(w, list) or len(w) != 3 or
                not isinstance(w[0], (int, float)) or not isinstance(w[1], (int, float)) or
                not isinstance(w[2], str) for w in words):
            raise ValueError("invalid cached word timings")
        shutil.copyfile(path, job["path"])
        job["words"][:] = [tuple(w) for w in words]
        return True
    except (OSError, ValueError, TypeError):
        # A bad cache is disposable. Removing the metadata makes the next save
        # publish a fresh pair instead of repeatedly failing this job.
        try:
            os.unlink(meta)
        except OSError:
            pass
        return False


def _save_tts_cache(path, audio_path, words):
    """Publish audio and word metadata with unique temporary files for concurrent renders."""
    import json
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temps = []
    try:
        for suffix in (".mp3", ".json"):
            fd, tmp = tempfile.mkstemp(prefix="tts-", suffix=suffix + ".tmp", dir=os.path.dirname(path))
            os.close(fd)
            temps.append(tmp)
        shutil.copyfile(audio_path, temps[0])
        with open(temps[1], "w", encoding="utf-8") as f:
            json.dump(words or [], f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temps[0], path)
        os.replace(temps[1], path + ".json")
    finally:
        for tmp in temps:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass


def _voices(progress=print):
    """The voice list from the service (3 tries), saved to .cache so a short network drop doesn't stop a video."""
    import json
    last = None
    for attempt in range(3):
        try:
            v = s2v.list_voices()
            if v:
                os.makedirs(os.path.dirname(VOICES_FILE), exist_ok=True)
                with open(VOICES_FILE, "w", encoding="utf-8") as f:
                    json.dump(v, f)
                return v
        except Exception as e:
            last = e
            time.sleep(2 * (attempt + 1))
    if os.path.exists(VOICES_FILE):
        progress("Note: could not reach the voice list (%s) - using the saved copy" % last)
        with open(VOICES_FILE, encoding="utf-8") as f:
            return json.load(f)
    raise RuntimeError("Could not load voices (internet needed): %s" % last)


def _assign_voices(plan, progress, active_names=None):
    lang = plan["language"]
    voices = _voices(progress)

    def pool(locale, gender):
        return [v["name"] for v in voices if v["locale"].lower() == locale.lower() and v["gender"] == gender]

    males, females = pool(lang, "Male"), pool(lang, "Female")
    if not males or not females:
        progress("No %s voices for language %s, using en-US for that gender" % (
            "male" if not males else "female", lang))
        males = males or pool("en-US", "Male")
        females = females or pool("en-US", "Female")
    used, i_m, i_f = {}, 0, 0
    for name, c in plan["characters"].items():
        if active_names is not None and name not in active_names:
            continue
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
        cpath = _tts_cache_path(j)
        if _load_tts_cache(cpath, j):
            done[0] += 1
            return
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
                        try:
                            _save_tts_cache(cpath, j["path"], j.get("words"))
                        except OSError:
                            pass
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


ANIM_LEVELS = ("full", "gentle", "simple")
ENTER_TIME = 1.1          # seconds a character takes to walk in the first time it appears


def anim_options(level="full", style="story"):
    """What is switched on for an animation level. full: everything; gentle: calmer camera, no speaker zoom;
    simple: the original look (no camera, particles, emotion effects or teaching pictures)."""
    level = level if level in ANIM_LEVELS else "full"
    on = level != "simple"
    return {"level": level, "camera": on, "speaker_zoom": level == "full", "ambient": on, "emotion": on,
            "edu": on, "entrances": on, "idle": on, "poem_fx": on, "dancers": level == "full",
            "transitions": on, "pastel": on and style == "poem", "look3d": on}


def _voice_words(words, a0, a1):
    """Word timings overlapping [a0, a1), clipped and made relative to a0."""
    out = []
    for w0, w1, tx in words or []:
        if w1 <= a0 or w0 >= a1:
            continue
        start = max(0.0, w0 - a0)
        end = min(a1 - a0, w1 - a0)
        if end > start:
            out.append((start, end, tx))
    return out


def build_timeline(plan, W, H, workdir=None, progress=print, fake_audio=False):
    segs = []
    poem = plan.get("style") == "poem"
    anim = plan.get("anim") or anim_options("full", plan.get("style"))
    if plan.get("intro"):
        segs.append({"scene": 0, "speaker": None, "text": plan["intro"], "expr": None, "actions": [],
                     "title": False, "card": "intro"})
    if plan["title"]:
        segs.append({"scene": 0, "speaker": None, "text": plan["title"], "expr": None, "actions": [],
                     "title": True})
    for si, sc in enumerate(plan["scenes"]):
        if poem:
            verse = [ln["text"] for ln in sc["lines"] if ln["text"]]
            for ln in sc["lines"]:
                if ln.get("sfx"):
                    segs.append({"scene": si, "speaker": None, "text": "", "expr": None, "actions": [],
                                 "title": False, "sfx": ln["sfx"]})
            for k, txt in enumerate(verse):
                win = (k // 4) * 4               # show up to 4 lines of the verse at a time
                segs.append({"scene": si, "speaker": None, "text": txt, "expr": None, "actions": [],
                             "title": False, "poem_lines": verse[win:win + 4], "poem_cur": k - win,
                             "verse_end": k == len(verse) - 1, "verse": si})
            continue
        for ln in sc["lines"]:
            if ln.get("sfx"):
                segs.append({"scene": si, "speaker": None, "text": "", "expr": None, "actions": [],
                             "title": False, "sfx": ln["sfx"]})
                continue
            parts = s2v.split_sentences(ln["text"], 130) if ln["text"] else [""]
            # Keep an inferred plant/water gesture aligned to the sentence
            # that actually names the action ("हाँ! रोज़ पानी देंगे...").
            # Generic screenplay gestures without a matching verb stay on the
            # first sentence, preserving the explicit cue semantics.
            stage_parts = {}
            for event in ln.get("stage") or []:
                act = event.get("act")
                pattern = (r"plant|sow|bury|बीज|बोते|बोया|बोई|रोप|लगाते|लगाया" if act == "plant" else
                           r"water|पानी|जल|सिंच" if act == "water" else None)
                index = next((i for i, part in enumerate(parts) if pattern and re.search(pattern, part, re.I)), 0)
                stage_parts.setdefault(index, []).append(event)
            for k, part in enumerate(parts):
                segs.append({"scene": si, "speaker": ln["speaker"], "text": part, "expr": ln["expr"],
                             "actions": ln["actions"] if k == 0 else [a for a in ln["actions"] if a not in
                                                                      ("jump", "walk", "clap")],
                             "title": False, "stage": stage_parts.get(k)})
    outro = None
    if plan.get("outro"):
        outro = {"scene": len(plan["scenes"]) - 1, "speaker": None, "text": plan["outro"], "expr": None,
                 "actions": [], "title": False, "card": "outro"}
    allsegs = segs + ([outro] if outro else [])
    # --- audio
    if not fake_audio:
        active_speakers = {segment["speaker"] for segment in allsegs if segment.get("speaker")}
        _assign_voices(plan, progress, active_speakers)
        jobs = []
        for i, s in enumerate(allsegs):
            if s.get("sfx") or not re.search(r"[^\W_]", s["text"] or ""):
                s["text"] = s["text"] if s.get("sfx") else ""
                continue
            c = plan["characters"].get(s["speaker"]) if s["speaker"] else None
            jobs.append({"text": s["text"], "voice": c["voice"] if c else plan["narrator"],
                         "rate": c["rate"] if c else "+0%", "pitch": c["pitch"] if c else "+0Hz",
                         "path": os.path.join(workdir, "v%04d.mp3" % i), "seg": i, "words": [],
                         "who": (s["speaker"] or "NARRATOR") + "'s"})
        if poem:                                # one flowing recording per verse, then cut into lines
            pj = [j for j in jobs if "poem_lines" not in allsegs[j["seg"]]]
            for si in range(len(plan["scenes"])):
                idx = [i for i, s in enumerate(allsegs) if s.get("verse") == si and s["text"]]
                if not idx:
                    continue
                parts = []
                for i in idx:
                    t_ = allsegs[i]["text"].strip()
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
                allsegs[j["seg"]]["audio"] = a
                allsegs[j["seg"]]["words"] = j["words"]
                continue
            cuts = _poem_cuts([allsegs[i]["text"] for i in j["segs"]], j["words"], len(a) / float(SR))
            bounds = [0] + [int(c * SR) for c in cuts] + [len(a)]
            for n_, i in enumerate(j["segs"]):
                allsegs[i]["audio"] = a[bounds[n_]:max(bounds[n_ + 1], bounds[n_] + 1)]
                allsegs[i]["words"] = _voice_words(j["words"], bounds[n_] / float(SR), bounds[n_ + 1] / float(SR))
    for s in allsegs:
        a = s.get("audio")
        if s.get("sfx"):
            s["dur"], s["levels"] = 0.6, None
            try:
                import audio_fx
                s["dur"] = min(1.4, max(0.4, len(audio_fx.make_sfx(s["sfx"])) / float(audio_fx.SR) * 0.7))
            except Exception:
                pass
        elif a is None:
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
            from speech_motion import timed_visemes
            s["visemes"] = timed_visemes(s.get("words"), s["levels"], FPS)
    # --- layout in time
    scenes = [{"bg": sc["bg"], "start": 0, "end": 0, "cast": [], "desc": sc.get("desc", ""), "enter": [],
               "text": " ".join(l["text"] for l in sc["lines"])} for sc in plan["scenes"]]
    seen = set()
    for si, sc in enumerate(plan["scenes"]):
        cast = list(dict.fromkeys(sc["extra"]))
        for ln in sc["lines"]:                               # whoever acts in the scene is in it
            for e in ln.get("stage") or []:
                for nm in (e["who"], e.get("target") or ""):
                    if nm in plan["characters"] and nm not in cast:
                        cast.append(nm)
        talking = []
        for ln in sc["lines"]:
            if ln["speaker"] and ln["speaker"] not in talking:
                talking.append(ln["speaker"])
            if ln["speaker"] and ln["speaker"] not in cast:
                cast.append(ln["speaker"])
        # everyone who speaks is always on stage; silent ones fill the rest (at most MAX_ON_STAGE in all)
        room = max(0, MAX_ON_STAGE - len(talking))
        silent = [n for n in cast if n not in talking][:room]
        cast = [n for n in cast if n in talking or n in silent]
        scenes[si]["cast"] = cast
        if anim.get("entrances"):
            scenes[si]["enter"] = [n for n in cast if n not in seen]
        seen.update(cast)
    t = 0.0
    cur = -1
    for s in segs:
        if s["scene"] != cur:
            if cur >= 0:
                t += 0.3 if not poem else 0.5
                scenes[cur]["end"] = t
            cur = s["scene"]
            scenes[cur]["start"] = t
            t += 0.5
            if scenes[cur]["enter"]:
                t += 0.6                            # time to walk in before the first line
        s["start"] = t
        if s.get("sfx"):
            t += s["dur"]
        elif s.get("poem_lines") is not None:      # the recording already has the pauses between lines
            t += s["dur"] + (0.0 if not s["verse_end"] else (0.9 if fake_audio is False else 0.3))
            if fake_audio:
                t += 0.25
        else:
            t += s["dur"] + (0.9 if s["title"] or s.get("card") else 0.3)
    t += 0.4
    scenes[cur]["end"] = t
    for i, sc in enumerate(scenes):
        if sc["end"] == 0:  # scene with only extra cast and no lines
            sc["start"] = sc["end"] = scenes[i - 1]["end"] if i else 0
    end_card = t
    total = t + 2.5
    if outro:
        outro["start"] = total
        total = outro["start"] + outro["dur"] + 1.6
        segs.append(outro)
    for i, s in enumerate(segs):
        s["until"] = segs[i + 1]["start"] if i + 1 < len(segs) and segs[i + 1]["scene"] == s["scene"] \
            else scenes[s["scene"]]["end"]
    if outro:
        outro["until"] = total
        segs[-2]["until"] = min(segs[-2]["until"], end_card) if len(segs) > 1 else segs[-2]["until"]
    # --- teaching pictures (numbers, letters, objects, animal sounds) from what is said
    edu_ev = []
    if anim.get("edu"):
        import edu
        for s in segs:
            if s["text"] and not s.get("title") and not s.get("card") and not s.get("sfx"):
                for e in edu.plan_events(s["text"], s["start"], s["dur"], words=s.get("words")):
                    e["scene"] = s["scene"]
                    e["until"] = min(e["until"], scenes[s["scene"]]["end"])
                    edu_ev.append(e)
    return {"segs": segs, "scenes": scenes, "total": total, "end_card": end_card, "edu": edu_ev}


# =========================================================================== rendering
def _ease(x):
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return x * x * (3 - 2 * x)


def _perspective(depth, height, floor):
    """Cheap CPU 2.5D projection: distant stage marks are smaller and nearer the horizon."""
    depth = max(0.0, min(1.0, float(depth)))
    scale = 1.0 - 0.42 * depth
    horizon = height * 0.68
    return scale, int(round(floor - depth * (floor - horizon)))


def _fabrik_2d(root, target, lengths, elbow_hint, iterations=12):
    """Two-bone FABRIK solve in character-local pixels; returns shoulder, elbow, hand."""
    points = [tuple(map(float, root)), tuple(map(float, elbow_hint)), tuple(map(float, target))]
    lengths = [max(1e-4, float(v)) for v in lengths]
    root = points[0]
    reach = sum(lengths)
    delta = (points[2][0] - root[0], points[2][1] - root[1])
    dist = math.hypot(*delta)
    if dist >= reach:
        ux, uy = ((delta[0] / dist, delta[1] / dist) if dist > 1e-9 else (1.0, 0.0))
        return [root, (root[0] + ux * lengths[0], root[1] + uy * lengths[0]),
                (root[0] + ux * reach, root[1] + uy * reach)]

    for _ in range(max(1, int(iterations))):
        points[2] = tuple(map(float, target))
        for i in (1, 0):
            dx, dy = points[i][0] - points[i + 1][0], points[i][1] - points[i + 1][1]
            d = max(1e-9, math.hypot(dx, dy))
            points[i] = (points[i + 1][0] + dx * lengths[i] / d,
                         points[i + 1][1] + dy * lengths[i] / d)
        points[0] = root
        for i in (0, 1):
            dx, dy = points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1]
            d = max(1e-9, math.hypot(dx, dy))
            points[i + 1] = (points[i][0] + dx * lengths[i] / d,
                             points[i][1] + dy * lengths[i] / d)
    return points


def scenery_is_ai(mode):
    try:
        import scenery
        return bool(scenery.style_of(mode))
    except Exception:
        return False


def staging_indoor():
    return ("home", "bedroom", "classroom", "office", "hospital", "shop", "kitchen", "restaurant")


class Renderer:
    def __init__(self, plan, tl, W, H, bg_mode="drawn", progress=print, character_style="vector"):
        self.plan, self.tl, self.W, self.H = plan, tl, W, H
        self.character_style = "cpu3d" if character_style == "cpu3d" else "vector"
        bg_mode = effective_background_mode(bg_mode, self.character_style)
        self._index_timeline()
        self.bg_mode, self.progress = bg_mode, progress
        self.anim = plan.get("anim") or anim_options("full", plan.get("style"))
        self.poem = plan.get("style") == "poem"
        global LOOK3D
        if LOOK3D != bool(self.anim.get("look3d", True)):
            LOOK3D = bool(self.anim.get("look3d", True))
            _sprite_cache.clear()
        self.shadows = {}
        self.bgs = {}
        self.bubbles = {}
        self.layouts = {}
        self.ambient = {}
        self.lights = {}                  # scene -> light of its background (for matching characters)
        self.stages = {}                  # scene -> staging.SceneStage (props, depth, poses) or None
        self.graded = {}                  # (sprite id, scene) -> sprite in the scene's light
        self.secondary = {}                # deterministic CPU Verlet samples: tail chain by scene / speed
        self.black = Image.new("RGB", (W, H), (0, 0, 0))
        self.white = Image.new("RGB", (W, H), (255, 252, 245))
        self.logo = None
        self.poem_panel = None
        self.bpm = 72 if self.poem else 90
        try:
            import audio_fx
            mood = plan.get("music_mood") or ("poem" if self.poem else "calm")
            self.bpm = float(audio_fx._MOOD_CFG.get(mood, {}).get("bpm", self.bpm))
        except Exception:
            pass
        if plan.get("logo"):
            try:
                lg = Image.open(plan["logo"]).convert("RGBA")
                lw = int(min(W, H) * 0.16)
                lg.thumbnail((lw, lw), Image.LANCZOS)
                a = lg.getchannel("A").point(lambda v: int(v * 0.88))
                lg.putalpha(a)
                self.logo = lg
            except Exception as e:
                progress("Note: could not read the logo (%s) - making the video without it" % e)
        self.dancers = []
        if self.poem and self.anim.get("dancers"):
            self.dancers = self._pick_dancers()

    def _index_timeline(self):
        """Build per-scene lookup tables so frame rendering does not scan the whole story."""
        self._scene_starts = [scene.get("start", 0.0) for scene in self.tl.get("scenes", [])]
        self._card_segments = [segment for segment in self.tl.get("segs", []) if segment.get("card")]
        self._segments_by_scene = {}
        for segment in self.tl.get("segs", []):
            if segment.get("card") or segment.get("sfx"):
                continue
            self._segments_by_scene.setdefault(segment["scene"], []).append(segment)
        self._segment_starts_by_scene = {
            scene: [segment["start"] for segment in segments]
            for scene, segments in self._segments_by_scene.items()
        }
        self._expressions = {}
        self._expression_starts = {}
        for segment in self.tl.get("segs", []):
            if not segment.get("speaker") or segment.get("card") or segment.get("sfx"):
                continue
            key = (segment["scene"], segment["speaker"])
            events = self._expressions.setdefault(key, [])
            previous = events[-1][2] if events else None
            current = segment.get("expr")
            if previous != current:
                events.append((segment["start"], previous, current))
        self._expression_starts = {key: [event[0] for event in events]
                                   for key, events in self._expressions.items()}
        self._costumes = {}
        self._costume_starts = {}
        characters = getattr(self, "plan", {}).get("characters", {})
        import wardrobe
        for segment in self.tl.get("segs", []):
            for event in segment.get("stage") or []:
                name = event.get("who")
                if event.get("act") != "wear" or name not in characters:
                    continue
                changes = wardrobe.parse_change(event.get("target", ""), COLORS,
                                                 {v for values in LOOK_CHOICES["outfit"].values() for v in values})
                events = self._costumes.setdefault(name, [])
                previous = events[-1][1] if events else characters[name]
                current = characters[name] if changes.get("reset") else wardrobe.apply_change(previous, changes)
                events.append((segment["start"], current))
        self._costume_starts = {name: [event[0] for event in events] for name, events in self._costumes.items()}

    def _appearance_at(self, name, t):
        index = bisect_right(self._costume_starts.get(name, []), t) - 1
        return self._costumes[name][index][1] if index >= 0 else self.plan["characters"][name]

    def _expression_at(self, scene, name, t):
        """Seekable expression transition, independent of frame order or worker."""
        key = (scene, name)
        index = bisect_right(self._expression_starts.get(key, []), t) - 1
        if index < 0:
            return None, None, 1.0
        start, previous, current = self._expressions[key][index]
        return current, previous, _ease((t - start) / 0.25)

    # ---------------------------------------------------------------- set-up
    def _pick_dancers(self):
        """Little characters who dance to the music in a rhyme: animals the poem names, else two children."""
        text = " ".join(sc["text"] for sc in self.tl["scenes"]).lower()
        out = []
        if re.search(r"\b(dog|puppy|doggy)\b|कुत्त|पिल्ल", text):
            out.append(_make_character("_DOG", "dog", {}))
        if re.search(r"\b(cat|kitten|kitty|pussy ?cat)\b|बिल्ली", text):
            out.append(_make_character("_CAT", "cat", {}))
        kids = [("_GIRL", "girl"), ("_BOY", "boy")]
        while len(out) < 2:
            n, t = kids.pop(0)
            out.append(_make_character(n, t, {}))
        return out[:2]

    def bg(self, si):
        if si not in self.bgs:
            import scenery
            sc = self.tl["scenes"][si]
            st = self.stage(si)
            animals = {c.get("type") for c in self.plan["characters"].values() if c.get("animal")}
            sc = dict(sc, animal_entities=sorted(animals))
            if st is not None:                    # the app draws these itself: keep them out of the picture
                sc["stage_props"] = list(st.props)
            img, clouds = scenery.scene_background(sc, self.W, self.H, self.bg_mode, self.progress)
            if LOOK3D and not img.info.get("ai"):
                try:
                    import effects
                    img = effects.light_scene(effects.toon3d(img, radius=self.H * 0.03, strength=1.5,
                                                             shine=False).convert("RGB"),
                                              night=sc["bg"] == "night")
                except Exception as e:
                    self.progress("  (3D shading skipped: %s)" % e)
            if self.anim.get("pastel"):
                img = Image.blend(img, self.white, 0.14)
            self.bgs[si] = (img, clouds)
        return self.bgs[si]

    def amb(self, si):
        if si not in self.ambient:
            import effects
            sc = self.tl["scenes"][si]
            kinds = effects.scene_particles(sc["bg"], (sc.get("desc") or "") + " " + sc["text"], self.poem) \
                if self.anim.get("ambient") else []
            back = [k for k in kinds if k in ("birds", "stars", "sunrise", "sunset", "water", "bloom", "butterflies")]
            front = [k for k in kinds if k not in back]
            a1 = effects.Ambient(back, self.W, self.H, seed=si * 7 + 1)
            a2 = effects.Ambient(front, self.W, self.H, seed=si * 7 + 2)
            for a in (a1, a2):
                a.set_span(sc["start"], sc["end"])
                a.sun_disc = False      # the background picture/drawing already has its own sun: only warm light
            self.ambient[si] = (a1, a2, kinds)
        return self.ambient[si]

    def prepare_backgrounds(self):
        n = len(self.tl["scenes"])
        for si, sc in enumerate(self.tl["scenes"]):
            what = "AI picture" if self.bg_mode.startswith("ai") else "drawing"
            self.progress("Background %d/%d (%s): %s%s" % (si + 1, n, what, sc["bg"],
                                                          (" - " + sc["desc"][:60]) if sc.get("desc") else ""))
            self.bg(si)
            kinds = self.amb(si)[2]
            if kinds:
                self.progress("  animation for this scene: " + ", ".join(kinds))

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
                # Stage a small group on a shallow arc: central figures stand a little
                # closer to camera while edge figures recede towards the background.
                # SceneStage applies perspective scale and horizon height to this z.
                z = 0.18 * abs(2.0 * x / W - 1.0)
                pos[name] = {"x": x, "z": z, "h": int(c["h"] * H * k),
                             "side": 1 if x <= W / 2 else -1}
            self.layouts[si] = pos
        return self.layouts[si]

    def _tail_secondary(self, c, scene_start, t, speed):
        """Damped Verlet follow-through for animal tails, cached by frame for random-access rendering."""
        key = (c["name"], float(scene_start), float(speed))
        samples = self.secondary.setdefault(key, [25.0 * math.sin(scene_start * speed + c["phase"])])
        frame = max(0.0, (t - scene_start) * FPS)
        index = int(frame)
        dt = 1.0 / FPS
        omega_sq = 72.0
        while len(samples) <= index + 1:
            i = len(samples) - 1
            current = samples[-1]
            previous = samples[-2] if len(samples) > 1 else current
            target = 25.0 * math.sin((scene_start + (i + 1) * dt) * speed + c["phase"])
            nxt = current + 0.84 * (current - previous) + (target - current) * omega_sq * dt * dt
            samples.append(max(-38.0, min(38.0, nxt)))
        mix = frame - index
        return samples[index] * (1.0 - mix) + samples[index + 1] * mix

    def stage(self, si):
        """The scene's stage when its script has actions (sleep, sit, enter, walk to ...), else None."""
        if si not in self.stages:
            st = None
            try:
                events = []
                for sg in self.tl["segs"]:
                    if sg["scene"] == si and sg.get("stage"):
                        n_ = len(sg["stage"])
                        step = min(1.2, sg.get("dur", 2.0) / max(1, n_))
                        for i_, e in enumerate(sg["stage"]):     # in the order the sentence tells them
                            if e["act"] == "wear":
                                continue
                            events.append(dict(e, t=sg["start"] + i_ * step, dur=sg.get("dur", 2.0)))
                # Carry resolved ownership, including transfers and ordinary
                # props, across scenes. Use evaluated state so late actions
                # beyond the scene boundary cannot take effect early.
                carried = {}
                scene_start = self.tl["scenes"][si]["start"]
                previous_stage = self.stage(si - 1) if si > 0 else None
                if previous_stage is not None:
                    carried = {who: previous_stage.held_item(who, scene_start - 1e-6)
                               for who in previous_stage.hold}
                for who, target in carried.items():
                    if target:
                        events.append({"who": who, "act": "hold", "target": target, "t": scene_start, "dur": 0.0})
                if events and os.environ.get("S2V_NO_STAGING", "") not in ("1", "yes", "true"):
                    import staging
                    sc = self.tl["scenes"][si]
                    st = staging.SceneStage(self.W, self.H, int(FLOOR * self.H), self.layout(si), events,
                                            sc["start"], sc["end"], indoor=sc["bg"] in staging_indoor(),
                                            chars=self.plan["characters"],
                                            bg=None if scenery_is_ai(self.bg_mode) else sc["bg"])
            except Exception as e:
                self.progress("  (staging skipped for scene %d: %s)" % (si + 1, e))
                st = None
            self.stages[si] = st
        return self.stages[si]

    def light(self, si):
        """The scene's light, read from its background (None in the Simple look)."""
        if not LOOK3D:
            return None
        if si not in self.lights:
            try:
                import effects
                self.lights[si] = effects.scene_light(self.bg(si)[0])
            except Exception:
                self.lights[si] = None
        return self.lights[si]

    def graded_sprite(self, sprite, si):
        L = self.light(si)
        if L is None:
            return sprite
        key = (id(sprite), si)
        hit = self.graded.get(key)
        if hit is not None and hit[0] is sprite:
            return hit[1]
        try:
            import effects
            out = effects.grade_sprite(sprite, L)
        except Exception:
            return sprite
        if len(self.graded) > 2500:
            self.graded.clear()
        self.graded[key] = (sprite, out)
        return out

    def _ground_shadow(self, img, x, floor, w, k=1.0, si=None):
        """Soft shadow on the ground under a character: a wide soft patch that falls away from the light
        plus a darker contact spot right under the feet (smaller and lighter while jumping)."""
        k = max(0.4, k)
        L = self.light(si) if si is not None else None
        sw, sh = int(w * 0.70 * k), max(4, int(w * 0.11 * k))
        key = (sw, sh, L is not None)
        if key not in self.shadows:
            from PIL import ImageFilter
            pad = sh * 2
            m = Image.new("L", (sw + 2 * pad, sh + 2 * pad), 0)
            dm = ImageDraw.Draw(m)
            dm.ellipse([pad, pad, pad + sw, pad + sh], fill=120 if L is not None else 95)
            m = m.filter(ImageFilter.GaussianBlur(sh * 0.5))
            if L is not None:
                core = Image.new("L", m.size, 0)
                cw, ch = sw * 0.45, sh * 0.55
                ImageDraw.Draw(core).ellipse([m.width / 2 - cw / 2, m.height / 2 - ch / 2,
                                              m.width / 2 + cw / 2, m.height / 2 + ch / 2], fill=120)
                core = core.filter(ImageFilter.GaussianBlur(sh * 0.22))
                from PIL import ImageChops
                m = ImageChops.add(m, core)
            self.shadows[key] = m
        m = self.shadows[key]
        col = (20, 25, 35)
        dx = 0
        if L is not None:
            g = L["ground"]
            col = tuple(int(v * 255 * 0.28) for v in g)
            dx = -L["side"] * w * 0.10
        img.paste(Image.new("RGB", m.size, col), (int(x + dx - m.width / 2), int(floor - m.height / 2)), m)

    def title_overlay(self, text, color=(255, 205, 60)):
        key = ("__title__", text, color)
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
            d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=int(f.size * 0.5), fill=color,
                                outline=OUTLINE, width=max(3, int(f.size * 0.07)))
            y = y0 + int(f.size * 0.35)
            for l in lines:
                d.text(((W - s2v._text_w(d, l, f)) / 2, y), l, font=f, fill=(40, 30, 30))
                y += lh
            bbox = layer.getbbox()
            self.bubbles[key] = (layer.crop(bbox), bbox[0], bbox[1])
        return self.bubbles[key]

    def card(self, kind, text, k):
        """Full-screen intro / outro card: soft gradient, the logo, the text popping in."""
        key = ("__card__", kind, text)
        W, H = self.W, self.H
        if key not in self.bubbles:
            img = Image.new("RGB", (W, H))
            d = ImageDraw.Draw(img)
            top, bot = ((255, 228, 196), (255, 196, 214)) if kind == "intro" else ((200, 228, 255), (214, 200, 255))
            _grad(d, W, 0, H, top, bot)
            for i in range(14):
                rng = random.Random(i + (0 if kind == "intro" else 99))
                x, y, r = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(0.01, 0.04) * min(W, H)
                d.ellipse([x - r, y - r, x + r, y + r], fill=tuple(min(255, v + 18) for v in top))
            self.bubbles[key] = img
        img = self.bubbles[key].copy()
        if self.logo is not None:
            lg = self.logo
            s = 1.6 * (0.6 + 0.4 * min(1.0, k / 0.5))
            big = lg.resize((max(1, int(lg.width * s)), max(1, int(lg.height * s))), Image.LANCZOS)
            img.paste(big, ((W - big.width) // 2, int(H * 0.3 - big.height / 2)), big)
        ov = self.title_overlay(text, (255, 255, 255))
        sc = max(0.05, min(1.2, _ease_back(k / 0.5)))
        self._paste_scaled(img, ov, sc, dy=int(H * (0.42 if self.logo is not None else 0.25)))
        return img

    def _paste_scaled(self, img, ov, sc, dy=0, anchor=None):
        layer, x, y = ov
        if sc < 0.995 or sc > 1.005:
            w, h = max(1, int(layer.width * sc)), max(1, int(layer.height * sc))
            ax, ay = anchor if anchor else (x + layer.width / 2, y + layer.height / 2)
            nx, ny = int(ax - (ax - x) * sc), int(ay - (ay - y) * sc)
            img.paste(layer.resize((w, h), Image.BILINEAR), (nx, ny + dy), layer.resize((w, h), Image.BILINEAR))
        else:
            img.paste(layer, (x, y + dy), layer)

    # ---------------------------------------------------------------- camera
    def _scene_of(self, t):
        return max(0, bisect_right(self._scene_starts, t) - 1)

    def _seg_at(self, si, t):
        segments = self._segments_by_scene.get(si, [])
        starts = self._segment_starts_by_scene.get(si, [])
        index = bisect_right(starts, t) - 1
        if index < 0:
            return None
        segment = segments[index]
        return segment if t < segment["until"] else None

    def cam(self, t):
        """(zoom, focus x, focus y) of the camera at time t - smooth, slow, eased between targets."""
        W, H = self.W, self.H
        if not self.anim.get("camera"):
            return 1.0, W / 2, H / 2
        si = self._scene_of(t)
        sc = self.tl["scenes"][si]
        span = max(1.0, sc["end"] - sc["start"])
        p = min(1.0, max(0.0, (t - sc["start"]) / span))
        if self.poem:
            # slow Ken Burns: verses alternate zoom-in / zoom-out and pan left / right
            zin = si % 2 == 0
            z = 1.04 + 0.08 * (_ease(p) if zin else 1 - _ease(p))
            fx = W * (0.5 + (0.05 if si % 4 in (0, 3) else -0.05) * (2 * _ease(p) - 1))
            return z, fx, H * 0.5
        # story: a slow drift across the scene, plus a gentle push-in on the person speaking
        z = 1.035
        fx = W * (0.5 + 0.03 * math.sin(p * math.pi * 2 * 0.5 + si))
        fy = H * 0.55
        if not self.anim.get("speaker_zoom") or len(sc["cast"]) < 2:
            return z, fx, fy

        def target(s):
            if s is None or not s["speaker"] or s["speaker"] not in self.layout(si):
                return 1.035, W / 2
            return 1.1, self.layout(si)[s["speaker"]]["x"]
        segs = self._segments_by_scene.get(si, [])
        index = bisect_right(self._segment_starts_by_scene.get(si, []), t) - 1
        if index < 0:
            return z, fx, fy
        cur = segs[index]
        prev = segs[index - 1] if index > 0 else None
        z1, x1 = target(cur)
        z0, x0 = target(prev) if prev else (1.035, W / 2)
        e = _ease((t - cur["start"]) / 0.9)
        zz = z0 + (z1 - z0) * e
        xx = x0 + (x1 - x0) * e
        return zz, xx * 0.6 + fx * 0.4, fy

    # ---------------------------------------------------------------- one frame
    def frame(self, t, preview_mouth=None):
        import effects
        tl, W, H = self.tl, self.W, self.H
        # intro / outro cards cover the whole screen
        for s in self._card_segments:
            if s["start"] - (0.5 if s["card"] == "intro" else 0.0) <= t < s["until"] + 0.01:
                img = self.card(s["card"], s["text"], t - s["start"] + 0.5)
                f = 1.0
                if s["card"] == "intro":
                    f = min(1.0, max(0.0, t / 0.3), max(0.0, (s["until"] - t) / 0.35))
                else:
                    f = min(1.0, max(0.0, (t - s["start"]) / 0.4), max(0.0, (tl["total"] - t) / 0.6))
                return Image.blend(self.black, img, f) if f < 0.999 else img
        si = self._scene_of(t)
        sc = tl["scenes"][si]
        bg, clouds = self.bg(si)
        img = bg.copy()
        for cl in clouds or []:
            span = W + cl["img"].width
            x = int((cl["x"] + cl["v"] * t) % span) - cl["img"].width
            img.paste(cl["img"], (x, int(cl["y"])), cl["img"])
        back, front, _k = self.amb(si)
        self._safe(back.draw, img, t)

        seg = self._seg_at(si, t)
        speaking = seg is not None and seg["start"] <= t < seg["start"] + seg["dur"]
        speaker = seg["speaker"] if seg and not seg["title"] else None
        pos = self.layout(si)
        floor = int(FLOOR * H)
        heads = {}
        d = ImageDraw.Draw(img, "RGBA")
        fx_list = []
        st = self.stage(si)
        layers = []                                   # (depth, order, image, x, y)
        if st is not None:
            for z_, im_, x_, y_ in st.prop_layers(t):
                layers.append((z_, len(layers), self.graded_sprite(im_, si), x_, y_))
        zzz_marks = []
        actor_states = {name: st.state(name, t) if st is not None and st.controls(name) else None
                        for name in pos}
        live_x = {name: state["x"] if state else pos[name]["x"]
                  for name, state in actor_states.items() if not state or not state["hidden"]}
        for name, p in pos.items():
            c = self._appearance_at(name, t)
            z = p.get("z", 0.0)
            scale, person_floor = _perspective(z, H, floor)
            h = max(8, int(p["h"] * scale))
            u = h / 100.0
            sst = actor_states[name]
            if sst is not None and sst["hidden"]:
                continue
            if c.get("animal") and st is not None and st.is_held(name, t):
                continue
            blink = ((t + c["phase"]) % (3.6 + c["phase"] * 0.2)) < 0.12
            expr, previous_expr, expression_mix = self._expression_at(si, name, t)
            arm, mouth, yoff, viseme = "rest", 0, 0.0, None
            look, legs, head_dy = 0, 0, 0
            x = p["x"]
            if speaker and name != speaker and speaker in live_x:
                look = 1 if live_x[speaker] > live_x[name] else -1
                # listeners nod now and then
                if self.anim.get("idle") and ((t + c["phase"] * 1.7) % 3.1) < 0.28 and not c.get("animal"):
                    head_dy = 1
            elif not speaker and self.anim.get("idle"):
                # eyes wander gently when nobody is talking
                look = (-1, 0, 1, 0)[int((t + c["phase"] * 2) / 1.7) % 4]
            if self.anim.get("idle"):
                yoff -= (math.sin(t * 2.1 + c["phase"] * 3) + 1) * 0.35 * u          # breathing
            if c.get("ghost"):                                                       # floats up and down
                yoff -= (7 + 3.5 * math.sin(t * 2.0 + c["phase"] * 2)) * u
            # first appearance: walk in from the nearest side
            if sst is None and name in sc["enter"] and t - sc["start"] < ENTER_TIME:
                k = _ease((t - sc["start"]) / ENTER_TIME)
                edge = -0.12 * W if p["x"] < W / 2 else 1.12 * W
                x = edge + (p["x"] - edge) * k
                if k < 0.999:
                    legs = (-2, -1, 0, 1, 2, 1, 0, -1)[int(t * 12) % 8]
                    yoff -= abs(math.sin(t * 12 * math.pi / 4)) * 1.2 * u
                    look = 1 if edge < 0 else -1
            if name == speaker:
                expr = seg["expr"]
                peers = [peer for peer in live_x if peer != name
                         and not self.plan["characters"][peer].get("animal")]
                if peers:
                    peer = min(peers, key=lambda peer: abs(live_x[peer] - live_x[name]))
                    look = 1 if live_x[peer] > live_x[name] else -1
                else:
                    look = 0
                lt = t - seg["start"]
                if speaking:
                    if preview_mouth is not None:
                        mouth = preview_mouth
                    elif seg["levels"] is not None:
                        fi = min(int(lt * FPS), len(seg["levels"]) - 1)
                        mouth = int(seg["levels"][fi])
                        if seg.get("visemes"):
                            viseme = seg["visemes"][min(fi, len(seg["visemes"]) - 1)]
                    else:
                        mouth = 2 if int(lt * 8) % 2 else 1
                    yoff -= abs(math.sin(lt * 7)) * 0.8 * u
                    if expr == "laugh":
                        yoff -= abs(math.sin(lt * 12)) * 2.5 * u
                acts = seg["actions"]
                if "jump" in acts and lt < 0.6:
                    yoff -= math.sin(math.pi * lt / 0.6) * 14 * u
                if "walk" in acts and lt < 2.4 and sst is None:
                    k = math.sin(math.pi * min(1.0, lt / 2.4))
                    # Explicit dialogue tags do not create a full stage track;
                    # give them a visible travel arc even for a solo speaker
                    # whose default position is exactly at the screen center.
                    x += p["side"] * W * 0.035 * k
                    if 0.05 < lt < 2.35:
                        legs = (-2, -1, 1, 2, 1, -1)[int(lt * 12) % 6]
                        yoff -= abs(math.sin(lt * 12 * math.pi / 3)) * 1.0 * u
                if "dance" in acts:
                    beat = 60.0 / self.bpm
                    ph = int(lt / beat) % 2
                    arm = ("dance", 1 if ph else -1)
                    yoff -= abs(math.sin(lt * math.pi / beat)) * 3 * u
                    legs = 1 if ph else -1
                elif "clap" in acts and lt < 1.8:
                    arm = ("clap", int(lt * 6) % 2)
                elif "wave" in acts:
                    arm = ("wave", int(round((35 + 25 * math.sin(lt * 2 * math.pi * 2.2)) / 10.0) * 10))
                elif "point" in acts:
                    arm = "point"
                elif expr == "think":
                    arm = "think"
                if "nod" in acts and lt < 1.3:
                    head_dy = 2 if int(lt * 6) % 2 else 0
                if "shake" in acts and lt < 1.3:
                    look = -1 if int(lt * 8) % 2 else 1
                if blink and expr in ("surprised",):
                    blink = False
                if self.anim.get("emotion"):
                    kind = "dance" if "dance" in acts else expr
                    if kind:
                        fx_list.append((kind, name, lt))
            if c.get("animal"):
                # Keep one continuous spring target so speech-state changes cannot reset the tail.
                speed = 4.2
                arm = ("tail", int(round(self._tail_secondary(c, sc["start"], t, speed) / 10.0) * 10))
            if sst is None:
                sprite, ax, ay = draw_character(c, h, mouth, blink, expr, arm, look, p["side"], legs, head_dy,
                                                character_style=self.character_style, previous_expr=previous_expr,
                                                expression_mix=expression_mix, viseme=viseme)
                px, py = int(x - ax), int(person_floor - ay + yoff)
                if LOOK3D:
                    self._ground_shadow(img, x, person_floor, sprite.width * (0.7 if c.get("ghost") else 1),
                                        max(0.15, min(1.0, 1 + yoff / max(1, h) * 3)) *
                                        (0.5 if c.get("ghost") else 1), si=si)
                sprite = self.graded_sprite(sprite, si)
                layers.append((z, len(layers), sprite, px, py))
                top_units = (21 if c["type"] == "dog" else 13) if c.get("animal") else 0
                heads[name] = (x, py + int((12 + top_units) * u), u)
                continue
            # --- a character on the stage: depth, pose, props
            import staging
            x, z = sst["x"], sst["z"]
            scale, person_floor = _perspective(z, H, floor)
            h = max(8, int(p["h"] * scale))
            u = h / 100.0
            feet = person_floor
            if sst["moving"]:
                legs = sst["legs"]
                yoff = -abs(math.sin(t * (14 if abs(legs) > 2 else 10) * math.pi / 4)) * 1.4 * u
            if sst["look"] is not None and name != speaker:
                look = sst["look"]
            if sst["arm"] is not None and arm in ("rest", "think"):
                arm = sst["arm"]
            if sst["sleeping"]:
                expr, mouth, blink = "sleep", 0, True
                previous_expr, expression_mix, viseme = None, 1.0, None
                head_dy = 0
            pose = sst["pose"] if sst["pose"] in ("sit", "plant", "water") else "stand"
            side_ = (1 if (sst["look"] or p["side"]) > 0 else -1) if sst["arm"] else p["side"]
            held_name = sst["hold"] if sst["hold"] in self.plan["characters"] and \
                self.plan["characters"][sst["hold"]].get("animal") else None
            if held_name and self.character_style == "cpu3d":
                arm = "carry"
            sprite, ax, ay = draw_character(c, h, mouth, blink, expr, arm, look, side_, legs, head_dy,
                                            pose=pose, lean=sst["lean"], hold=None if held_name else sst["hold"],
                                            character_style=self.character_style, previous_expr=previous_expr,
                                            expression_mix=expression_mix, viseme=viseme)
            if held_name and self.character_style == "cpu3d":
                sprite = sprite.copy()  # Never paint a carried pet into the cached base pose.
                pet = self.plan["characters"][held_name]
                pet_h = max(42, int(h * 0.30))
                pet_sprite, _, _ = draw_character(pet, pet_h, blink=False, arm=("tail", int(t * 90) % 40 - 20),
                                                  character_style=self.character_style)
                pet_x = max(0, (sprite.width - pet_sprite.width) // 2)
                pet_y = max(0, min(sprite.height - pet_sprite.height,
                                   int(sprite.height * (0.39 if h >= 100 else 0.35))))
                sprite.alpha_composite(pet_sprite, (pet_x, pet_y))
                import mesh3d
                mesh3d.draw_cradle_hands(sprite, c["skin"],
                                         (pet_x, pet_y, pet_sprite.width, pet_sprite.height))
            hip = staging.hip_y(c, h)
            hx_, hy_ = None, None
            if sst["prop"] == "bed" and "bed" in st.props:
                bed = st.props["bed"]
                l_, r_, top_ = bed.bed_box()
                hx_ = l_ + (r_ - l_) * 0.17 + staging.head_offset(c, h)
                hy_ = top_ - bed.ref() * (0.05 if sst["rot"] > 45 else 0.02)
            elif sst["pose"] == "sit" and sst["prop"] in st.props:
                pr = st.props[sst["prop"]]
                hx_, hy_ = pr.x, pr.seat_y()
            if hx_ is not None:
                if sst["prop"] == "bed":                  # in bed the legs are under the blanket
                    sprite = sprite.crop((0, 0, sprite.width, int(hip + 2 * u)))
                spr, nax, nay = staging.rotate_about(sprite, ax, hip, sst["rot"])
                px, py = int(hx_ - nax), int(hy_ - nay)
                a_ = math.radians(sst["rot"])
                d_ = staging.head_offset(c, h)
                head_c = (hx_ - d_ * math.sin(a_), hy_ - d_ * math.cos(a_))
                head_top = head_c[1] - (15 if c["kid"] else 12) * u
                sprite = spr
                x = head_c[0]
            else:
                px, py = int(x - ax), int(feet - ay + yoff)
                head_c = (x, py + (12 + (16 if c["kid"] else 13)) * u)
                head_top = py + 12 * u
                if LOOK3D:
                    self._ground_shadow(img, x, feet, sprite.width, 1.0, si=si)
            if sst["alpha"] < 0.999:
                sprite = sprite.copy()
                sprite.putalpha(sprite.getchannel("A").point(lambda v, k=sst["alpha"]: int(v * k)))
            sprite = self.graded_sprite(sprite, si) if sst["alpha"] >= 0.999 else sprite
            layers.append((z, len(layers), sprite, px, py))
            heads[name] = (x, int(head_top), u)
            if st.is_zzz(name, t) and name != speaker:      # no "Zzz" while they talk in their sleep
                zzz_marks.append((head_c[0], head_top, h))
        for z_, _o, im_, x_, y_ in sorted(layers, key=lambda L_: (-L_[0], L_[1])):
            img.paste(im_, (x_, y_), im_)
        if zzz_marks:
            import staging
            dz = ImageDraw.Draw(img, "RGBA")
            for zx, zy, zh in zzz_marks:
                staging.zzz(dz, zx, zy, zh, t)
        # dancers in a rhyme: small, at the sides, moving with the beat
        if self.dancers and seg is not None:
            beat = 60.0 / self.bpm
            for i, c in enumerate(self.dancers):
                h = int(H * (0.26 if W >= H else 0.17) * (c["h"] / 0.5 if not c.get("animal") else 1.5))
                x = W * (0.09 if i == 0 else 0.91)
                bt = t / beat
                ph = int(bt) % 2
                bob = abs(math.sin(bt * math.pi)) * h * 0.035
                if c.get("animal"):
                    arm = ("tail", 30 if ph else -30)
                else:
                    arm = ("dance", (1 if ph else -1) * (1 if i == 0 else -1))
                blink = ((t + i) % 3.3) < 0.12
                sprite, ax, ay = draw_character(c, h, 0, blink, "happy", arm, 0, 1 if i == 0 else -1,
                                                (1 if ph else -1) if not c.get("animal") else 0, 0,
                                                character_style=self.character_style)
                sprite = self.graded_sprite(sprite, si)
                img.paste(sprite, (int(x - ax), int(floor - ay - bob)), sprite)
        # teaching pictures
        if tl.get("edu"):
            import edu
            ev = [e for e in tl["edu"] if e["scene"] == si]
            animal_types = {c.get("type") for c in self.plan["characters"].values() if c.get("animal")}
            # A story animal has a persistent character sprite; suppress the
            # educational sticker for that noun so it cannot replace the pet.
            ev = [e for e in ev if not (e.get("kind") == "object" and e.get("name") in animal_types)]
            if ev:
                self._safe(edu.draw_events, img, ev, t, W, H, crowded=bool(pos))
        self._safe(front.draw, img, t)
        if fx_list:
            d = ImageDraw.Draw(img, "RGBA")
            for kind, name, lt in fx_list:
                hx, ht, u = heads[name]
                self._safe(effects.emotion, d, kind, hx, ht, u, lt, pos[name]["side"])
        # camera
        z, cx, cy = self.cam(t)
        img, mapper = effects.camera(img, z, cx, cy)
        # poem: notes on the beat
        if self.poem and self.anim.get("poem_fx"):
            self._safe(effects.beat_notes, img, t, self.bpm, W, H, 0.8)
        # speech / narration / title / poem lines
        if seg:
            lt = t - seg["start"]
            if seg["title"]:
                ov = self.title_overlay(seg["text"])
                drop = (1 - _ease_back(lt / 0.6)) * -H * 0.35 if self.anim.get("transitions") else 0
                self._paste_scaled(img, ov, 1.0, dy=int(drop))
            elif seg.get("poem_lines"):
                self._poem(img, seg, t)
            elif seg["text"]:
                key = id(seg)
                if key not in self.bubbles:
                    import edu
                    keys = edu.keywords(seg["text"]) if self.anim.get("edu") else set()
                    if speaker and speaker in heads:
                        zz, ccx, ccy = self.cam(seg["start"] + 0.9)
                        _, mp = effects.camera(Image.new("RGB", (8, 8)), 1.0, 0, 0) if zz <= 1.001 else \
                            (None, self._mapper(zz, ccx, ccy))
                        hx = heads[speaker][0] if not (speaker in sc["enter"]) else pos[speaker]["x"]
                        sp = pos[speaker]
                        speaker_scale, speaker_floor = _perspective(sp.get("z", 0.0), H, floor)
                        speaker_h = sp["h"] * speaker_scale
                        ht = int(speaker_floor - speaker_h) + int(speaker_h * 0.02)
                        if self.stage(si) is not None and self.stage(si).controls(speaker):
                            hx, ht = heads[speaker][0], heads[speaker][1]
                        if self.plan["characters"][speaker].get("animal"):
                            ht += int(pos[speaker]["h"] * 0.15)
                        mx, my = mp(hx, ht)
                        self.bubbles[key] = make_bubble(seg["text"], W, H, mx, my, keys=keys) + ((mx, my),)
                    else:
                        self.bubbles[key] = make_bubble(seg["text"], W, H, W / 2, 0, narrator=True, keys=keys) + (None,)
                ov = self.bubbles[key]
                if ov and ov[0] is not None:
                    sc_ = _ease_back(lt / 0.22) if self.anim.get("transitions") else 1.0
                    anchor = ov[3] if ov[3] else (W / 2, ov[2])
                    self._paste_scaled(img, ov[:3], max(0.05, sc_), anchor=anchor)
        if t >= tl["end_card"] and not (tl["segs"] and tl["segs"][-1].get("card") == "outro"
                                        and t >= tl["segs"][-1]["start"]):
            ov = self.title_overlay("The End")
            lt = t - tl["end_card"]
            sc_ = _ease_back(lt / 0.5) if self.anim.get("transitions") else 1.0
            self._paste_scaled(img, ov, max(0.05, sc_), dy=int(H * 0.15))
            if self.anim.get("poem_fx"):
                d = ImageDraw.Draw(img, "RGBA")
                for i in range(10):
                    a = i * math.pi / 5 + lt
                    effects.star(d, W / 2 + math.cos(a) * W * 0.3, H * 0.33 + math.sin(a) * H * 0.18,
                                 min(W, H) * 0.008 * (1 + 0.5 * math.sin(lt * 4 + i)), (255, 220, 90, 220))
        if self.logo is not None:
            m = int(min(W, H) * 0.025)
            img.paste(self.logo, (W - self.logo.width - m, m), self.logo)
        return self._transition(img, t, si, sc)

    def _mapper(self, z, fx, fy):
        W, H = self.W, self.H
        cw, ch = W / z, H / z
        x0 = min(max(fx - cw / 2, 0), W - cw)
        y0 = min(max(fy - ch / 2, 0), H - ch)
        return lambda x, y: ((x - x0) * z, (y - y0) * z)

    def _poem(self, img, seg, t):
        import effects
        if self.poem_panel is None:
            self.poem_panel = effects.PoemPanel(self.W, self.H)
        lt = t - seg["start"]
        frac = min(1.0, max(0.0, lt / max(0.3, seg["dur"])))
        words = seg.get("words") or []
        n_words = len(seg["text"].split())
        if words:
            said = sum(1 for w in words if w[0] <= lt)
            nw = min(n_words, max(0, said if len(words) >= n_words * 0.7 else int(frac * n_words + 0.999)))
            last = max([w[0] for w in words if w[0] <= lt] or [0.0])
        else:
            nw = int(frac * n_words + 0.999)
            last = (nw - 1) / max(1, n_words) * seg["dur"]
        if lt >= seg["dur"]:
            nw = n_words
        appear = 1.0
        if seg["poem_cur"] == 0 and self.anim.get("transitions"):
            appear = min(1.0, (lt + 0.4) / 0.5)
        self._safe(self.poem_panel.draw, img, seg["poem_lines"], seg["poem_cur"], frac, appear,
                   nw if self.anim.get("poem_fx") else None, lt - last)

    def _transition(self, img, t, si, sc):
        tl = self.tl
        fade = 1.0
        if t - sc["start"] < 0.3 and si > 0:
            fade = (t - sc["start"]) / 0.3
        nxt = tl["scenes"][si + 1]["start"] if si + 1 < len(tl["scenes"]) else None
        if nxt is not None and nxt - t < 0.3:
            fade = min(fade, max(0.0, (nxt - t) / 0.3))
        end_fade = 1.0
        if tl["total"] - t < 0.6:
            end_fade = max(0.0, (tl["total"] - t) / 0.6)
        if t < 0.25:
            end_fade = min(end_fade, t / 0.25)
        if fade < 0.999:
            if not self.anim.get("transitions"):
                img = Image.blend(self.black, img, max(0.0, fade))
            elif self.poem:
                # soft white dissolve with a rainbow growing across it
                import effects
                import edu
                img = Image.blend(self.white, img, max(0.0, fade))
                k = 1 - fade
                d = ImageDraw.Draw(img, "RGBA")
                edu.rainbow(d, self.W / 2, self.H * 0.78, min(self.W, self.H) * 0.5, min(1.0, k * 1.6),
                            alpha=int(220 * k))
            else:
                import effects
                img = effects.iris(img, max(0.0, fade), self.black) if si % 2 == 0 else \
                    Image.blend(self.black, img, max(0.0, fade))
        if end_fade < 0.999:
            img = Image.blend(self.black, img, max(0.0, end_fade))
        return img

    def _safe(self, fn, *a, **kw):
        """An effect that fails is skipped (the video still renders)."""
        try:
            fn(*a, **kw)
        except Exception as e:
            if not getattr(self, "_warned", None):
                self._warned = True
                self.progress("Note: an animation effect was skipped (%s: %s)" % (type(e).__name__, e))


def _ease_back(x):
    x = (0.0 if x < 0 else 1.0 if x > 1 else x) - 1
    k = 1.70158
    return 1 + (k + 1) * x * x * x + k * x * x


# =========================================================================== languages
LANGS = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN", "bn": "bn-IN", "gu": "gu-IN", "ta": "ta-IN", "te": "te-IN",
         "kn": "kn-IN", "ml": "ml-IN", "ur": "ur-IN"}
LANG_NAMES = {"en": "English", "hi": "Hindi", "mr": "Marathi", "bn": "Bengali", "gu": "Gujarati", "ta": "Tamil",
              "te": "Telugu", "kn": "Kannada", "ml": "Malayalam", "ur": "Urdu"}


def prepare(script_text, video_lang="auto", progress=print, kind="auto"):
    """Plain script/story -> cartoon script, translated into the video language.
    video_lang: auto (same as the script), a language code (en, hi, ta, ...), or a voice locale like en-US.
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
    src = translate.detect_lang(re.sub(r"^\s*(character|scene|language|narrator|style|music|sfx)\s*:.*$", "", text,
                                       flags=re.M))
    if target is None:
        target = src
        locale = None if re.search(r"^\s*language\s*:", text, re.M | re.I) else LANGS.get(src, "en-IN")
    if target in LANGS and target != src:
        text, _ = translate.translate_script(text, target, progress)
    return text, notes, locale


def apply_cast(plan, cast):
    """Apply voice/type and whitelisted visual editor choices to stable profiles."""
    for name, ov in (cast or {}).items():
        name = name.upper()
        c = plan["characters"].get(name)
        if not c or not isinstance(ov, dict):
            continue
        opts = dict(c.get("opts") or {})
        if "voice" in ov:
            if ov["voice"]:
                opts["voice"] = ov["voice"]
            else:
                opts.pop("voice", None)
        appearance = ov.get("appearance")
        if isinstance(appearance, dict):
            for key in ("shirt", "pants", "skin", "hair", "hairstyle", "outfit", "glasses", "hat"):
                if key in appearance and isinstance(appearance[key], str):
                    opts[key] = appearance[key]
        t = ov.get("type") if ov.get("type") in TYPES else c["type"]
        plan["characters"][name] = _make_character(name, t, opts)


def appearance_options(character):
    """Resolved values for the visual editor (including generated defaults)."""
    def color(value):
        return "#%02x%02x%02x" % tuple(value)
    look = character.get("look") or {}
    return {"shirt": color(character["shirt"]), "pants": color(character["pants"]),
            "skin": color(character["skin"]), "hair": color(character["hair_c"]),
            "hairstyle": look.get("hair", ""), "outfit": look.get("outfit", ""),
            "glasses": "yes" if character.get("glasses") else "no",
            "hat": color(character["hat"]) if character.get("hat") else "none"}


# second, third ... character of the same type: other clothes / hair / skin so they can be told apart
LOOK_VARIANTS = {
    True: [dict(shirt="green", pants="brown", hair="brown", skin="tan"),
           dict(shirt="red", pants="navy", hair="black", skin="light"),
           dict(shirt="teal", pants="gray", hair="brown", skin="brown"),
           dict(shirt="yellow", pants="navy", hair="black", skin="medium"),
           dict(shirt="purple", pants="black", hair="brown", skin="tan")],
    False: [dict(shirt="teal", pants="navy", hair="black", skin="tan"),
            dict(shirt="yellow", pants="purple", hair="black", skin="light"),
            dict(shirt="green", pants="navy", hair="brown", skin="brown"),
            dict(shirt="red", pants="pink", hair="black", skin="medium"),
            dict(shirt="orange", pants="teal", hair="brown", skin="tan")],
}


def vary_looks(plan):
    seen = {}
    used = {}                                   # type -> [(hair, outfit), ...]
    for name, c in list(plan["characters"].items()):
        if not c.get("look"):
            continue
        t, lk, opts = c["type"], c["look"], dict(c.get("opts") or {})
        taken = used.setdefault(c["male"], [])         # all girls/women (boys/men) look different
        hairs = LOOK_CHOICES["hair"].get(t, ["short"])
        outfits = LOOK_CHOICES["outfit"].get(t, ["uniform"])
        if t in ("grandpa", "grandma") or c.get("type") in UNIFORM:
            taken.append((lk["hair"], lk["outfit"]))
            continue
        if any(h == lk["hair"] for h, _ in taken) and "hairstyle" not in opts:
            free = [h for h in hairs if h not in [x for x, _ in taken]]
            if free:
                opts["hairstyle"] = free[0]
        if any(o == lk["outfit"] for _, o in taken) and "outfit" not in opts:
            free = [o for o in outfits if o not in [y for _, y in taken]]
            if free:
                opts["outfit"] = free[0]
        if opts != c.get("opts"):
            c = plan["characters"][name] = _make_character(name, t, opts)
        taken.append((c["look"]["hair"], c["look"]["outfit"]))
    for name, c in list(plan["characters"].items()):
        t = c["type"]
        k = seen.get(t, 0)
        seen[t] = k + 1
        if k == 0 or c.get("animal") or c.get("ghost"):
            continue
        opts = dict(c.get("opts") or {})
        var = LOOK_VARIANTS[c["male"]][(k - 1) % len(LOOK_VARIANTS[c["male"]])]
        for key, v in var.items():
            if key not in opts and not (key == "hair" and c["old"]):
                opts[key] = v
        if t in ("man", "shopkeeper") and k % 2 == 1 and "glasses" not in opts:
            opts["glasses"] = "yes"
        plan["characters"][name] = _make_character(name, t, opts)


def _setup_plan(text, notes, anim="full", cast=None, logo=None, intro=None, outro=None):
    plan = parse(text)
    plan["warnings"] = notes + plan["warnings"]
    apply_cast(plan, cast)
    vary_looks(plan)
    plan["anim"] = anim_options(anim, plan.get("style"))
    plan["logo"] = logo if logo and os.path.isfile(logo) else None
    plan["intro"] = (intro or "").strip() or None
    plan["outro"] = (outro or "").strip() or None
    return plan


def effective_background_mode(bg_mode, character_style):
    """CPU3D renders use deterministic built-in scenery, never remote image generation."""
    if character_style == "cpu3d" and str(bg_mode or "").startswith("ai"):
        return "drawn"
    return bg_mode


def preview(script_text, size="720p", path=None, video_lang="auto", bg_mode="drawn", kind="auto", anim="full",
            cast=None, logo=None, character_style="vector"):
    """Quick still image of the first dialogue line (no voices needed)."""
    bg_mode = effective_background_mode(bg_mode, character_style)
    W, H = SIZES[size]
    text, notes, locale = prepare(script_text, video_lang, progress=lambda *_: None, kind=kind)
    plan = _setup_plan(text, notes, anim, cast, logo)
    if locale:
        plan["language"] = locale
    plan["understood"] = text
    tl = build_timeline(plan, W, H, fake_audio=True, progress=lambda *_: None)
    r = Renderer(plan, tl, W, H, bg_mode, progress=lambda *_: None, character_style=character_style)
    seg = next((s for s in tl["segs"] if s["speaker"] or s.get("poem_lines")), tl["segs"][0])
    tt = max(seg["start"] + 0.3, tl["scenes"][seg["scene"]]["start"] + ENTER_TIME + 0.05)
    img = r.frame(min(tt, seg["until"] - 0.01), preview_mouth=2)
    if path:
        img.save(path)
    return img, plan


# =========================================================================== audio track
def _load_music_file(path, seconds):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         stdout=subprocess.PIPE, check=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if not len(a):
        raise ValueError("no audio in the music file")
    n = int(seconds * SR)
    out = np.tile(a, n // len(a) + 1)[:n]
    peak = float(np.abs(out).max()) or 1.0
    fade = np.minimum(1, np.arange(n) / (1.5 * SR)) * np.clip((n - np.arange(n)) / (2.5 * SR), 0, 1)
    return (out / peak * 0.9 * fade).astype(np.float32)


def make_soundtrack(plan, tl, music="auto", progress=print):
    """Voices + background music (quieter under speech) + sound effects. Returns int16 at SR."""
    total = tl["total"]
    track = np.zeros(int(total * SR) + SR, dtype=np.int16)
    for s in tl["segs"]:
        a = s.get("audio")
        if a is not None:
            i = int(s["start"] * SR)
            track[i:i + len(a)] = a[:len(track) - i]
    try:
        import audio_fx
    except Exception as e:
        progress("Note: music and sound effects are not available (%s)" % e)
        return track
    events = []
    for s in tl["segs"]:
        if s.get("sfx"):
            if s["sfx"] in audio_fx.SFX:
                events.append((s["start"], s["sfx"], 0.6))
            else:
                progress("Note: unknown sound effect '%s' skipped (known: %s)" % (s["sfx"], ", ".join(sorted(audio_fx.SFX))))
        elif s.get("title"):
            events.append((max(0.0, s["start"] - 0.25), "whoosh", 0.25))
    animal_sfx = {"dog": "dog", "cat": "cat", "bird": "birds", "duck": None}
    for e in tl.get("edu") or []:
        if e["kind"] == "object" and e.get("sound") and animal_sfx.get(e["name"]):
            events.append((e["t"] + 0.3, animal_sfx[e["name"]], 0.45))
    anim = plan.get("anim") or {}
    for si, sc in enumerate(tl["scenes"]):          # rain you can hear, when it rains in the story
        import effects
        kinds = effects.scene_particles(sc["bg"], (sc.get("desc") or "") + " " + sc["text"],
                                        plan.get("style") == "poem") if anim.get("ambient") else []
        if "rain" in kinds:
            for k in range(int(max(1, (sc["end"] - sc["start"]) // 2.5))):
                events.append((sc["start"] + k * 2.5, "rain", 0.22))
    events.append((tl["end_card"], "ding", 0.3))
    m = None
    choice = (music if isinstance(music, str) else ("auto" if music else "off")).strip()
    if choice.lower() not in ("off", "none", "no", "false"):
        if choice.lower() in ("auto", "on", "true", ""):
            choice = plan.get("music") or "auto"
        if choice.lower() in ("off", "none"):
            m = None
        elif os.path.isfile(choice):
            try:
                progress("Adding your music: %s" % os.path.basename(choice))
                m = _load_music_file(choice, total)
            except Exception as e:
                progress("Note: could not use the music file (%s) - using made-up music" % e)
                choice = "auto"
        if m is None and choice.lower() not in ("off", "none"):
            mood = choice.lower() if choice.lower() in audio_fx.MOODS else (
                "poem" if plan.get("style") == "poem" else
                audio_fx.guess_mood(" ".join(sc["text"] for sc in tl["scenes"]) + " " + (plan.get("title") or "")))
            plan["music_mood"] = mood
            progress("Adding soft background music (%s mood)..." % mood)
            m = audio_fx.make_music(mood, len(track) / float(SR), seed=zlib.crc32((plan.get("title") or "").encode()) % 97)
    level = 0.2 if plan.get("style") == "poem" else 0.14
    if events:
        progress("Adding %d sound effects: %s" % (len(events), ", ".join(sorted(set(e[1] for e in events)))))
    return audio_fx.mix(track, m, level, events)


def write_srt(tl, path):
    """Subtitles (.srt) for every spoken line, with the times they are said."""
    def ts(x):
        ms = int(round(x * 1000))
        return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
    n = 0
    out = []
    for s in tl["segs"]:
        if not s.get("text") or s.get("sfx"):
            continue
        n += 1
        who = "" if not s.get("speaker") else s["speaker"].title() + ": "
        end = s["start"] + max(0.8, s["dur"])
        out.append("%d\n%s --> %s\n%s%s\n" % (n, ts(s["start"]), ts(end), who, s["text"]))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    return path


# =========================================================================== video
_RENDER = None


def _init_render_worker(renderer):
    global _RENDER
    _RENDER = renderer


def _render_frame(i):
    return _RENDER.frame(i / FPS).tobytes()


def build_cartoon(script_text, output, size="720p", language=None, progress=print, keep_temp=False,
                  bg_mode="drawn", kind="auto", music="auto", anim="full", cast=None, logo=None, intro=None,
                  outro=None, srt=True, on_progress=None, workers=None, cancel_check=None, character_style="vector"):
    """Make the MP4. on_progress(fraction 0..1, seconds left or None, stage) is called as work goes on."""
    def check_cancel():
        if cancel_check and cancel_check():
            raise InterruptedError("Render cancelled")

    global _RENDER
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not installed")
    if bg_mode != effective_background_mode(bg_mode, character_style):
        progress("CPU3D mode uses built-in CPU backgrounds; remote image generation is disabled.")
        bg_mode = effective_background_mode(bg_mode, character_style)
    t_start = time.time()

    def report(frac, stage, eta=None):
        if on_progress:
            try:
                on_progress(max(0.0, min(1.0, frac)), eta, stage)
            except Exception:
                pass

    W, H = SIZES[size]
    progress("Reading the script...")
    report(0.01, "Reading the script")
    text, notes, locale = prepare(script_text, language, progress, kind)
    plan = _setup_plan(text, notes, anim, cast, logo, intro, outro)
    if locale:
        plan["language"] = locale
    progress("Voice language: %s%s" % (plan["language"], " - reading it as a poem" if plan.get("style") == "poem" else ""))
    progress("Animation: %s" % plan["anim"]["level"])
    fetcher = None
    if bg_mode.startswith("ai"):
        import scenery
        progress("Painting %d AI backgrounds from the script (in parallel with the voices)..." % len(plan["scenes"]))
        fetcher = scenery.prefetch([{"bg": sc["bg"], "desc": sc.get("desc", ""),
                                     "text": " ".join(l["text"] for l in sc["lines"])} for sc in plan["scenes"]],
                                   W, H, progress, mode=bg_mode)
    for w in plan["warnings"]:
        progress("Note: " + w)
    if plan["characters"]:
        progress("Cast: " + ", ".join("%s (%s)" % (n, c["type"]) for n, c in plan["characters"].items()))
    workdir = tempfile.mkdtemp(prefix="cartoon_")
    try:
        check_cancel()
        report(0.05, "Recording the voices")
        tl = build_timeline(plan, W, H, workdir, progress)
        check_cancel()
        active_speakers = {segment.get("speaker") for segment in tl["segs"] if segment.get("speaker")}
        for n, c in plan["characters"].items():
            if n not in active_speakers:
                continue
            progress("  %s speaks with %s (pitch %s)" % (n, c["voice"], c["pitch"]))
        report(0.25, "Mixing music and sound effects")
        total = tl["total"]
        check_cancel()
        track = make_soundtrack(plan, tl, music, progress)
        check_cancel()
        wav = os.path.join(workdir, "track.wav")
        with wave.open(wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(track[:int(total * SR)].tobytes())
        nframes = int(total * FPS)
        os.makedirs(os.path.dirname(os.path.abspath(output)) or ".", exist_ok=True)
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
               "-r", str(FPS), "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-shortest",
               "-movflags", "+faststart", output]
        if fetcher is not None and fetcher.is_alive():
            progress("Waiting for the AI backgrounds to finish...")
            report(0.3, "Waiting for the AI backgrounds")
            fetcher.join()
        report(0.33, "Preparing backgrounds")
        r = Renderer(plan, tl, W, H, bg_mode, progress, character_style=character_style)
        r.prepare_backgrounds()
        check_cancel()
        n_workers = workers if workers is not None else max(1, min(6, (os.cpu_count() or 2) - 1))
        progress("Animating %d frames (%.0f seconds of video) on %d CPU core%s..." % (
            nframes, total, n_workers, "s" if n_workers > 1 else ""))
        # Keep FFmpeg diagnostics off a pipe: a full stderr pipe can block the
        # encoder while the parent is still feeding frames on stdin.
        err_file = tempfile.TemporaryFile()
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=err_file)
        except BaseException:
            err_file.close()
            raise
        step = max(1, nframes // 10)
        t0 = time.time()
        pool = None
        frames_complete = False
        try:
            if n_workers > 1:
                import multiprocessing as mp
                import pickle
                import copy
                render_for_workers = copy.copy(r)
                # Callbacks often close over the web job object and cannot be
                # serialized for Windows' spawn context. Workers only need the
                # renderer, so use a plain progress function in their copy.
                render_for_workers.progress = print
                try:
                    pickle.dumps(render_for_workers)
                except Exception as e:
                    n_workers = 1
                    progress("Using one rendering worker (renderer is not portable: %s)" % e)
                if n_workers > 1:
                    try:
                        pool = mp.get_context().Pool(n_workers, initializer=_init_render_worker,
                                                     initargs=(render_for_workers,))
                    except Exception as e:
                        n_workers = 1
                        progress("Using one rendering worker (could not start process pool: %s)" % e)
                    if pool is not None:
                        frames = pool.imap(_render_frame, range(nframes), chunksize=6)
                    else:
                        frames = (r.frame(f / FPS).tobytes() for f in range(nframes))
                else:
                    frames = (r.frame(f / FPS).tobytes() for f in range(nframes))
            else:
                frames = (r.frame(f / FPS).tobytes() for f in range(nframes))
            for f, data in enumerate(frames):
                check_cancel()
                proc.stdin.write(data)
                if f % 12 == 0 and f:
                    el = time.time() - t0
                    eta = el / f * (nframes - f)
                    report(0.35 + 0.63 * f / nframes, "Animating frame %d of %d" % (f, nframes), eta)
                if f % step == 0 and f:
                    progress("  %d%%" % (100 * f // nframes))
            proc.stdin.close()
            frames_complete = True
        except BaseException:
            try:
                proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            err_file.close()
            raise
        finally:
            if pool is not None:
                if frames_complete:
                    pool.close()
                else:
                    pool.terminate()
                pool.join()
        try:
            rc = proc.wait()
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            raise
        finally:
            err_file.seek(0)
            err = err_file.read().decode(errors="replace")
            err_file.close()
        if rc != 0:
            raise RuntimeError("ffmpeg failed: " + err[-1500:])
        if srt:
            sp = os.path.splitext(output)[0] + ".srt"
            write_srt(tl, sp)
            progress("Subtitles saved: %s" % os.path.basename(sp))
        progress("Done: %s (%.0f seconds of video, made in %.0f s)" % (output, total, time.time() - t_start))
        report(1.0, "Done", 0)
        plan["understood"] = text
        return output
    finally:
        _sprite_cache.clear()
        if keep_temp:
            progress("Temp files kept in " + workdir)
        else:
            shutil.rmtree(workdir, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description="Turn a script, story or poem into an animated cartoon MP4.")
    p.add_argument("script", help="a script file, or a folder of .txt scripts (batch mode)")
    p.add_argument("-o", "--output", help="output file (or folder in batch mode)")
    p.add_argument("-s", "--size", choices=SIZES, default="720p")
    p.add_argument("-l", "--language", default="auto",
                   help="video language: auto (same as script), " + ", ".join(sorted(LANGS)) + " - translates if needed")
    p.add_argument("--preview", action="store_true", help="only save a PNG preview frame")
    p.add_argument("-b", "--background", choices=("ai", "ai-3d", "ai-storybook", "ai-flat", "drawn"), default="drawn",
                   help="ai = free AI picture made from the script (online, 3D cartoon style; or ai-storybook, "
                        "ai-flat), drawn = built-in drawings")
    p.add_argument("--poem", action="store_true", help="read the script as a poem (normally detected by itself)")
    p.add_argument("--story", action="store_true", help="never read the script as a poem")
    p.add_argument("--music", default="auto", help="auto, off, one of: calm happy sad playful adventure mystery poem, "
                                                   "or a music file (mp3/wav)")
    p.add_argument("--no-music", action="store_true", help="no background music")
    p.add_argument("-a", "--animation", choices=ANIM_LEVELS, default="full",
                   help="full (camera, effects, teaching pictures), gentle, or simple")
    p.add_argument("--character-style", choices=("vector", "cpu3d"), default="vector",
                   help="vector = current shaded drawings, cpu3d = experimental low-poly software render")
    p.add_argument("--logo", help="a logo picture shown in the corner and on the intro/outro cards")
    p.add_argument("--intro", help="intro card text, e.g. 'Presented by ParkSmart'")
    p.add_argument("--outro", help="outro card text, e.g. 'Visit example.com'")
    p.add_argument("--no-srt", action="store_true", help="do not save a .srt subtitles file")
    p.add_argument("--workers", type=int, help="CPU cores for drawing frames (default: all but one, up to 6)")
    a = p.parse_args()
    kind = "poem" if a.poem else "story" if a.story else "auto"
    music = "off" if a.no_music else a.music
    outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    if os.path.isdir(a.script):
        files = sorted(f for f in os.listdir(a.script) if f.lower().endswith((".txt", ".md")))
        if not files:
            sys.exit("No .txt scripts in %s" % a.script)
        odir = a.output or outdir
        print("Batch: %d scripts -> %s" % (len(files), odir))
        ok, failed = 0, []
        for i, fn in enumerate(files, 1):
            base = os.path.splitext(fn)[0]
            print("\n[%d/%d] %s" % (i, len(files), fn))
            try:
                with open(os.path.join(a.script, fn), encoding="utf-8") as f:
                    text = f.read()
                build_cartoon(text, os.path.join(odir, base + ".mp4"), a.size, a.language, bg_mode=a.background,
                              kind=kind, music=music, anim=a.animation, logo=a.logo, intro=a.intro, outro=a.outro,
                              srt=not a.no_srt, workers=a.workers, character_style=a.character_style)
                ok += 1
            except Exception as e:
                print("  FAILED: %s" % e)
                failed.append(fn)
        print("\nBatch finished: %d made, %d failed%s" % (ok, len(failed), (": " + ", ".join(failed)) if failed else ""))
        sys.exit(1 if failed else 0)
    with open(a.script, encoding="utf-8") as f:
        text = f.read()
    base = os.path.splitext(os.path.basename(a.script))[0]
    if a.preview:
        out = a.output or os.path.join(outdir, base + "_preview.png")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        img, plan = preview(text, a.size, out, a.language, a.background, kind, a.animation, logo=a.logo,
                            character_style=a.character_style)
        print(plan["understood"])
        print("Preview saved:", out)
        return
    build_cartoon(text, a.output or os.path.join(outdir, base + "_cartoon.mp4"), a.size, a.language,
                  bg_mode=a.background, kind=kind, music=music, anim=a.animation, logo=a.logo, intro=a.intro,
                  outro=a.outro, srt=not a.no_srt, workers=a.workers, character_style=a.character_style)


if __name__ == "__main__":
    main()
