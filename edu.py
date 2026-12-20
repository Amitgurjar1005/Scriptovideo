"""
edu - educational animation for kids' videos, chosen from the words being said.

  * letters      "A for Apple", "the letter B", "A B C D"     -> big letters bounce in, one by one
  * numbers      "one, two, three...", "1 2 3", "count", "एक दो तीन" -> numbers pop up one by one (with dots to count)
  * objects      apple, ball, star, sun, fish, car ... when named -> a drawn picture pops up at that moment
  * animal sounds "the cow says moo"                            -> the animal pops up with a "Moo!" bubble
  * keywords     the words above are highlighted in captions (see keywords())
  * arrows       "look", "this is", "here is", "see the"        -> an animated arrow points at the object

plan_events(text, start, dur, ...) returns timed events for one spoken line; draw_events() draws the active ones.
Timing inside a line comes from word timings when the voice service gave them, otherwise from the position
of the word in the sentence. Everything is drawn in code (no image files), in soft pastel colours.
"""
import math
import re

from PIL import Image, ImageDraw

import effects as fx

OUTLINE = (60, 52, 70)

# --------------------------------------------------------------------------- vocabulary
NUM_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "छह": 6, "छः": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
}
# object -> (regex, drawing). Words in English and Hindi.
OBJECTS = [
    ("apple", r"\bapples?\b|सेब"), ("ball", r"\bballs?\b|गेंद"), ("star", r"\bstars?\b|(?<![\u0900-\u097F])तार[ाे](?![\u0900-\u097F])"),
    ("sun", r"\bsun\b|sunshine|सूरज|सूर्य"), ("moon", r"\bmoon\b|चाँद|चांद|चंदा"), ("flower", r"\bflowers?\b|फूल"),
    ("tree", r"\btrees?\b|पेड़"), ("car", r"\bcars?\b|(?<![\u0900-\u097F])गाड़ी|(?<![\u0900-\u097F])कार(?![\u0900-\u097F])"),
    ("bus", r"\bbus(es)?\b|स्कूल बस|बस (?:में|से|पर|स्टॉप|अड्डा|आई|आ गई|चल|रुक)"),
    ("fish", r"\bfish(es)?\b|मछली"), ("bird", r"\bbirds?\b|चिड़िया|पक्षी"), ("duck", r"\bducks?\b|बत्तख"),
    ("cow", r"\bcows?\b|(?<![\u0900-\u097F])गाय(?:ें)?(?![\u0900-\u097F])"), ("sheep", r"\bsheep\b|lamb|भेड़"), ("frog", r"\bfrogs?\b|मेंढक"),
    ("lion", r"\blions?\b|(?<![\u0900-\u097F])शेर(?![\u0900-\u097F])"), ("cat", r"\bcats?\b|kitten|बिल्ली"), ("dog", r"\bdogs?\b|puppy|कुत्त"),
    ("house", r"\bhouses?\b|\bhome\b|मकान"), ("book", r"\bbooks?\b|किताब"), ("balloon", r"\bballoons?\b|गुब्बार"),
    ("heart", r"\bheart\b|\blove\b|(?<![\u0900-\u097F])दिल(?![\u0900-\u097F])"), ("cloud", r"\bclouds?\b|बादल"), ("butterfly", r"\bbutterfl(y|ies)\b|तितली"),
    ("egg", r"\beggs?\b|अंडा"), ("banana", r"\bbananas?\b|केला"), ("umbrella", r"\bumbrellas?\b|छाता"),
    ("rainbow", r"\brainbows?\b|इंद्रधनुष"), ("elephant", r"\belephants?\b|हाथी"), ("hat", r"\bhats?\b|टोपी"),
]
SOUNDS = {"cow": "Moo!", "dog": "Woof!", "cat": "Meow!", "duck": "Quack!", "sheep": "Baa!", "lion": "Roar!",
          "frog": "Ribbit!", "bird": "Tweet!", "elephant": "Pawoo!"}
SOUND_WORDS = r"\b(moo+|woof|bow[- ]?wow|meow|miaow|quack|baa+|roar|ribbit|croak|tweet|chirp|cluck|oink|neigh|hiss)\b"
POINT_WORDS = r"\b(look|this is|here is|here's|see the|see this|that is|these are|shows?)\b|देखो|यह है|ये है"
COUNT_WORDS = r"\b(count|counting|numbers?|how many)\b|गिनती|गिनो"
LETTER_RX = re.compile(r"\b([A-Z])\s+(?:for|is for|se)\s+([A-Za-z]+)|\bletter\s+([A-Za-z])\b")

PASTELS = [(255, 179, 186), (255, 223, 186), (255, 255, 186), (186, 255, 201), (186, 225, 255), (218, 192, 255),
           (255, 192, 230), (190, 240, 230)]
BRIGHT = [(240, 90, 110), (250, 160, 60), (245, 200, 40), (70, 190, 110), (60, 150, 240), (150, 100, 230),
          (235, 100, 180), (40, 180, 170)]


def _word_times(text, start, dur, words=None):
    """[(word, time)] for each word of the line: from voice word timings if given, else by position."""
    toks = [(m.group(0), m.start()) for m in re.finditer(r"[^\s,.!?;:\"“”()]+", text)]
    if not toks:
        return []
    if words and len(words) >= len(toks) * 0.7:
        out, k = [], 0
        for w, _ in toks:
            wl = re.sub(r"\W", "", w.lower())
            j = next((q for q in range(k, min(len(words), k + 4)) if re.sub(r"\W", "", words[q][2].lower()) == wl), None)
            if j is None:
                j = min(k, len(words) - 1)
            out.append((w, start + words[j][0]))
            k = j + 1
        return out
    n = max(1, len(text))
    return [(w, start + dur * (pos / n) * 0.92) for w, pos in toks]


def is_counting(text):
    """True for counting lines ("one, two, three", "एक दो तीन", "count the apples: 1, 2"), not for
    "four friends and one ghost" or "बस पाँच मिनट"."""
    if re.search(COUNT_WORDS, text.lower()):
        return True
    vals = [NUM_WORDS.get(w.lower().strip("'")) or (int(w) if re.fullmatch(r"\d{1,2}", w) else None)
            for w in re.findall(r"[^\s,.!?;:\"“”()]+", text)]
    for i, v in enumerate(vals):
        if v is None:
            continue
        nxt = [x for x in vals[i + 1:i + 3] if x is not None]
        if nxt and nxt[0] == v + 1:
            return True
    return False


def keywords(text):
    """Words in a line worth highlighting (numbers, letters, named objects, animal sounds)."""
    low = text.lower()
    keys = set()
    counting = is_counting(text)
    for w in re.findall(r"[^\s,.!?;:\"“”()]+", text):
        lw = w.lower().strip("'")
        if (counting and (lw in NUM_WORDS or re.fullmatch(r"\d{1,3}", lw))) or re.fullmatch(SOUND_WORDS, lw):
            keys.add(w)
        for _, rx in OBJECTS:
            if re.fullmatch(rx.replace(r"\b", ""), lw):
                keys.add(w)
    for m in LETTER_RX.finditer(text):
        keys.update(x for x in m.groups() if x)
    return keys


def plan_events(text, start, dur, scene_text="", words=None, max_objects=3):
    """Educational events for one spoken line. Each event: dict(kind, t, until, ...)."""
    if not text:
        return []
    ev = []
    end = start + dur + 0.6
    wt = _word_times(text, start, dur, words)
    low = text.lower()
    counting = bool(re.search(COUNT_WORDS, low))
    # numbers: a run of two or more numbers in a line (or any number while counting)
    nums = [(NUM_WORDS.get(w.lower().strip("'"), None) or (int(w) if re.fullmatch(r"\d{1,2}", w) else None), t)
            for w, t in wt]
    nums = [(n, t) for n, t in nums if n]
    if nums and is_counting(text):
        for i, (n, t) in enumerate(nums[:10]):
            ev.append(dict(kind="number", n=n, t=t, until=end + 0.8, slot=i, of=min(10, len(nums))))
    # letters: "A for Apple", "letter B", or a line of single capitals "A B C D"
    letters = []
    for m in LETTER_RX.finditer(text):
        L = (m.group(1) or m.group(3)).upper()
        word = m.group(2)
        t = next((tt for w, tt in wt if w == (m.group(1) or m.group(3))), start)
        letters.append((L, word, t))
    caps = [(w, t) for w, t in wt if re.fullmatch(r"[A-Z]", w)]
    if not letters and len(caps) >= 3:
        letters = [(w, None, t) for w, t in caps]
    paired = any(l[1] for l in letters)          # "A for Apple, B for Ball": one letter at a time, with its picture
    for i, (L, word, t) in enumerate(letters[:8]):
        if paired:
            nxt = letters[i + 1][2] if i + 1 < len(letters[:8]) else end + 0.6
            ev.append(dict(kind="letter", L=L, word=word, t=t, until=max(t + 0.8, nxt), slot=0, of=1))
        else:
            ev.append(dict(kind="letter", L=L, word=word, t=t, until=end + 0.6, slot=i, of=min(8, len(letters))))
    # objects named in the line (and the animal sound if one is said)
    shown = []
    for w, t in wt:
        lw = w.lower()
        for name, rx in OBJECTS:
            if name in shown:
                continue
            if re.fullmatch(rx.replace(r"\b", ""), lw):
                shown.append(name)
                e = dict(kind="object", name=name, t=t, until=end, slot=len(shown) - 1)
                snd = re.search(SOUND_WORDS, low)
                if name in SOUNDS and (snd or re.search(r"\b(says?|said|goes|go)\b|बोल", low)):
                    e["sound"] = (snd.group(0).capitalize() + "!") if snd else SOUNDS[name]
                ev.append(e)
                break
        if len(shown) >= max_objects:
            break
    if letters:                                   # "A for Apple": the apple belongs to the letter, not a slot
        ev = [e for e in ev if e["kind"] != "object" or not any(
            l[1] and re.fullmatch(dict(OBJECTS).get(e["name"], "x^").replace(r"\b", ""), l[1].lower())
            for l in letters)]
    objs = [e for e in ev if e["kind"] == "object"]
    for e in objs:
        e["of"] = len(objs)
    if objs and re.search(POINT_WORDS, low):
        ev.append(dict(kind="arrow", t=objs[0]["t"] + 0.25, until=end, target=0))
    return ev


# --------------------------------------------------------------------------- layout
def _slot_pos(e, W, H, n_objects, crowded=False):
    """Where an object pops up: upper area, spread across. With characters on stage: at the sides."""
    vertical = H > W
    if crowded:
        if vertical:                    # above the characters' heads, left and right
            return W * (0.24, 0.76, 0.5)[e["slot"] % 3], H * (0.22 if e["slot"] < 2 else 0.12)
        side = (0.1, 0.9, 0.1)[e["slot"] % 3]
        return W * side, H * (0.3 if e["slot"] < 2 else 0.55)
    n = max(1, e.get("of", n_objects))
    i = e["slot"]
    if vertical:
        xs = [W * (i + 1) / (n + 1)] if n <= 3 else [W * ((i % 3) + 1) / 4]
        y = H * (0.36 if n <= 3 or i < 3 else 0.46)
        return xs[0], y
    x = W * (0.5 + (i - (n - 1) / 2) * 0.2)
    return x, H * 0.36


def draw_events(img, events, t, W, H, u=None, crowded=False):
    """Draw the educational events active at time t on img (RGB, in place)."""
    act = [e for e in events if e["t"] - 0.05 <= t < e["until"]]
    if not act:
        return
    d = ImageDraw.Draw(img, "RGBA")
    s = min(W, H)
    n_obj = sum(1 for e in act if e["kind"] == "object")
    obj_pos = {}
    for e in act:
        k = t - e["t"]
        out = fx.clamp((e["until"] - t) / 0.35)          # shrink away at the end
        if e["kind"] == "number":
            n = e["of"]
            size = s * (0.13 if n <= 5 else 0.09) * (0.65 if crowded else 1)
            gap = W / (n + 1)
            x = gap * (e["slot"] + 1)
            y = H * (0.3 if W >= H else 0.32) * (0.85 if crowded else 1)
            sc = fx.ease_out_back(k / 0.35) * out
            y -= abs(math.sin(min(k, 0.9) * math.pi / 0.9 * 2)) * size * 0.15 * (k < 0.9)
            _bubble_text(d, str(e["n"]), x, y, size * sc, BRIGHT[e["n"] % len(BRIGHT)], PASTELS[e["n"] % len(PASTELS)])
            if e["n"] <= 10:                                 # dots to count
                r = size * 0.06 * sc
                cols = 5
                for j in range(e["n"]):
                    cx = x + ((j % cols) - (min(e["n"], cols) - 1) / 2) * r * 2.8
                    cy = y + size * 0.72 + (j // cols) * r * 2.8
                    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=BRIGHT[e["n"] % len(BRIGHT)] + (255,),
                              outline=OUTLINE + (255,))
        elif e["kind"] == "letter":
            n = e["of"]
            size = s * (0.2 if n <= 2 else 0.12)
            x = W * (e["slot"] + 1) / (n + 1) if n > 1 else W * (0.3 if e.get("word") else 0.5)
            y = H * 0.3
            sc = fx.ease_out_back(k / 0.45) * out
            bounce = abs(math.sin(k * 5)) * math.exp(-k * 2.5) * size * 0.35
            col = BRIGHT[(ord(e["L"]) - 65) % len(BRIGHT)]
            _bubble_text(d, e["L"] + e["L"].lower() if n <= 2 else e["L"], x, y - bounce, size * sc, col,
                         PASTELS[(ord(e["L"]) - 65) % len(PASTELS)])
            if e.get("word") and n <= 2:
                name = next((nm for nm, rx in OBJECTS if re.fullmatch(rx.replace(r"\b", ""), e["word"].lower())), None)
                ox = W * 0.7
                if name and k > 0.35:
                    draw_object(d, name, ox, y, size * 0.9 * fx.ease_out_back((k - 0.35) / 0.4) * out)
                f = fx._fx_font(int(size * 0.32))
                word = e["word"].capitalize()
                tw = d.textbbox((0, 0), word, font=f)
                if k > 0.5:
                    d.text((ox - (tw[2] - tw[0]) / 2, y + size * 0.62), word, font=f, fill=col + (255,),
                           stroke_width=max(2, int(size * 0.03)), stroke_fill=(255, 255, 255, 255))
        elif e["kind"] == "object":
            x, y = _slot_pos(e, W, H, n_obj, crowded)
            size = s * (0.15 if n_obj <= 2 else 0.12) * ((0.75 if W >= H else 1.5) if crowded else 1)
            sc = fx.ease_out_back(k / 0.4) * out
            y += math.sin(k * 3) * size * 0.04                 # gentle float
            draw_object(d, e["name"], x, y, size * sc, t=k)
            obj_pos[e["slot"]] = (x, y, size)
            if e.get("sound") and k > 0.3:
                f = fx._fx_font(int(size * 0.3))
                txt = e["sound"]
                tw = d.textbbox((0, 0), txt, font=f)
                bx, by = x + size * 0.45, y - size * 0.75
                pw, ph = tw[2] - tw[0] + size * 0.25, tw[3] - tw[1] + size * 0.2
                pop = fx.ease_out_back((k - 0.3) / 0.3)
                d.rounded_rectangle([bx - pw / 2 * pop, by - ph / 2 * pop, bx + pw / 2 * pop, by + ph / 2 * pop],
                                    radius=int(ph / 2), fill=(255, 255, 255, 240), outline=OUTLINE + (255,), width=3)
                if pop > 0.8:
                    d.text((bx - (tw[2] - tw[0]) / 2 - tw[0], by - (tw[3] - tw[1]) / 2 - tw[1]), txt, font=f,
                           fill=(230, 80, 60, 255))
        elif e["kind"] == "arrow" and e["target"] in obj_pos:
            x, y, size = obj_pos[e["target"]]
            wig = math.sin(k * 7) * size * 0.08
            ax, ay = x - size * 0.75 - wig, y + size * 0.1
            arrow(d, ax - size * 0.6, ay + size * 0.35, ax, ay, size * 0.16, (255, 120, 80))


def arrow(d, x0, y0, x1, y1, w, col):
    ang = math.atan2(y1 - y0, x1 - x0)
    hx, hy = x1 - math.cos(ang) * w * 1.6, y1 - math.sin(ang) * w * 1.6
    d.line([(x0, y0), (hx, hy)], fill=OUTLINE + (255,), width=int(w * 0.9) + 4)
    d.line([(x0, y0), (hx, hy)], fill=col + (255,), width=int(w * 0.9))
    pts = [(x1, y1), (hx + math.cos(ang + 1.57) * w * 1.1, hy + math.sin(ang + 1.57) * w * 1.1),
           (hx + math.cos(ang - 1.57) * w * 1.1, hy + math.sin(ang - 1.57) * w * 1.1)]
    d.polygon(pts, fill=col + (255,), outline=OUTLINE + (255,))


def _bubble_text(d, txt, x, y, size, col, pastel):
    if size < 4:
        return
    r = size * 0.62
    d.ellipse([x - r, y - r, x + r, y + r], fill=pastel + (235,), outline=(255, 255, 255, 255), width=max(2, int(size * 0.04)))
    f = fx._fx_font(int(size * (0.78 if len(txt) == 1 else 0.6)))
    tb = d.textbbox((0, 0), txt, font=f)
    d.text((x - (tb[2] - tb[0]) / 2 - tb[0], y - (tb[3] - tb[1]) / 2 - tb[1]), txt, font=f, fill=col + (255,),
           stroke_width=max(2, int(size * 0.05)), stroke_fill=(255, 255, 255, 255))


# --------------------------------------------------------------------------- object pictures
def draw_object(d, name, x, y, s, t=0.0):
    """A simple, friendly picture of `name` centred at (x, y), about s pixels tall."""
    if s < 6:
        return
    ow = max(2, int(s * 0.035))
    O = OUTLINE + (255,)

    def E(cx, cy, rx, ry, fill, outline=O):
        d.ellipse([x + cx * s - rx * s, y + cy * s - ry * s, x + cx * s + rx * s, y + cy * s + ry * s],
                  fill=fill + (255,) if len(fill) == 3 else fill, outline=outline, width=ow)

    def R(x0, y0, x1, y1, fill, r=0.05):
        d.rounded_rectangle([x + x0 * s, y + y0 * s, x + x1 * s, y + y1 * s], radius=int(r * s), fill=fill + (255,),
                            outline=O, width=ow)

    def Poly(pts, fill):
        d.polygon([(x + a * s, y + b * s) for a, b in pts], fill=fill + (255,), outline=O)

    def eyes(cx, cy, r=0.045, gap=0.12):
        for sx in (-1, 1):
            E(cx + sx * gap / 2, cy, r, r * 1.15, (255, 255, 255), outline=O)
            E(cx + sx * gap / 2, cy + r * 0.2, r * 0.55, r * 0.6, (40, 35, 45), outline=None)

    if name == "apple":
        E(0, 0.05, 0.4, 0.38, (240, 80, 90))
        d.line([(x, y - 0.3 * s), (x + 0.05 * s, y - 0.48 * s)], fill=(110, 70, 40, 255), width=ow * 2)
        E(0.15, -0.38, 0.13, 0.06, (90, 190, 100))
        E(-0.15, -0.08, 0.07, 0.1, (255, 170, 175), outline=None)
    elif name == "ball":
        E(0, 0, 0.42, 0.42, (255, 255, 255))
        d.pieslice([x - 0.42 * s, y - 0.42 * s, x + 0.42 * s, y + 0.42 * s], 200 + t * 120, 260 + t * 120,
                   fill=(240, 90, 110, 255))
        d.pieslice([x - 0.42 * s, y - 0.42 * s, x + 0.42 * s, y + 0.42 * s], 20 + t * 120, 80 + t * 120,
                   fill=(70, 150, 240, 255))
        E(0, 0, 0.42, 0.42, (0, 0, 0, 0))
    elif name in ("star",):
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            rr = 0.48 if i % 2 == 0 else 0.2
            pts.append((math.cos(a) * rr, math.sin(a) * rr + 0.04))
        Poly(pts, (255, 215, 70))
        eyes(0, 0.02)
    elif name == "sun":
        for i in range(12):
            a = i * math.pi / 6 + t * 0.6
            d.line([(x + math.cos(a) * 0.32 * s, y + math.sin(a) * 0.32 * s),
                    (x + math.cos(a) * 0.5 * s, y + math.sin(a) * 0.5 * s)], fill=(255, 190, 50, 255), width=ow * 2)
        E(0, 0, 0.3, 0.3, (255, 215, 70))
        eyes(0, -0.03)
        d.arc([x - 0.1 * s, y - 0.02 * s, x + 0.1 * s, y + 0.14 * s], 20, 160, fill=O, width=ow)
    elif name == "moon":
        E(0, 0, 0.36, 0.36, (255, 240, 170))
        for cx, cy, r in ((-0.15, -0.14, 0.06), (0.16, 0.12, 0.05), (0.12, -0.18, 0.035)):
            E(cx, cy, r, r, (240, 220, 150), outline=None)
        for sx in (-1, 1):
            d.arc([x + (sx * 0.1 - 0.05) * s, y - 0.06 * s, x + (sx * 0.1 + 0.05) * s, y + 0.02 * s], 200, 340,
                  fill=O, width=ow)
        d.arc([x - 0.08 * s, y + 0.02 * s, x + 0.08 * s, y + 0.14 * s], 20, 160, fill=O, width=ow)
    elif name == "flower":
        d.line([(x, y + 0.05 * s), (x, y + 0.5 * s)], fill=(80, 160, 80, 255), width=ow * 2)
        E(0.1, 0.35, 0.12, 0.05, (110, 190, 100))
        for i in range(6):
            a = i * math.pi / 3 + t * 0.4
            E(math.cos(a) * 0.17, -0.12 + math.sin(a) * 0.17, 0.12, 0.12, (255, 150, 190))
        E(0, -0.12, 0.1, 0.1, (255, 215, 80))
    elif name == "tree":
        R(-0.07, 0.05, 0.07, 0.5, (150, 100, 60), 0.02)
        for cx, cy, r in ((0, -0.2, 0.28), (-0.2, -0.02, 0.2), (0.2, -0.02, 0.2)):
            E(cx, cy, r, r, (110, 200, 110))
    elif name in ("car", "bus"):
        col = (240, 100, 100) if name == "car" else (250, 200, 60)
        if name == "car":
            R(-0.48, -0.08, 0.48, 0.2, col, 0.08)
            R(-0.26, -0.3, 0.26, -0.06, col, 0.1)
            R(-0.2, -0.25, 0.2, -0.1, (190, 230, 250), 0.04)
        else:
            R(-0.5, -0.35, 0.5, 0.22, col, 0.08)
            for wx in (-0.38, -0.12, 0.14):
                R(wx, -0.27, wx + 0.2, -0.08, (190, 230, 250), 0.03)
        for wx in (-0.28, 0.28):
            E(wx, 0.22, 0.11, 0.11, (60, 60, 70))
            E(wx, 0.22, 0.04, 0.04, (200, 200, 210), outline=None)
    elif name == "fish":
        Poly([(0.25, 0), (0.48, -0.2), (0.48, 0.2)], (255, 160, 80))
        E(-0.05, 0, 0.33, 0.22, (255, 180, 90))
        E(-0.22, -0.04, 0.05, 0.05, (255, 255, 255))
        E(-0.21, -0.035, 0.025, 0.025, (40, 35, 45), outline=None)
    elif name in ("bird", "duck"):
        col = (120, 190, 250) if name == "bird" else (255, 225, 90)
        E(0.05, 0.1, 0.3, 0.22, col)
        E(-0.18, -0.15, 0.17, 0.17, col)
        wing = math.sin(t * 10) * 0.08
        E(0.1, 0.02 - wing, 0.17, 0.1, tuple(max(0, v - 30) for v in col))
        Poly([(-0.33, -0.15), (-0.46, -0.1 if name == "bird" else -0.12), (-0.33, -0.08)], (250, 150, 50))
        E(-0.22, -0.18, 0.035, 0.04, (40, 35, 45), outline=None)
    elif name in ("cow", "sheep", "lion", "frog", "cat", "dog", "elephant"):
        col = {"cow": (255, 255, 255), "sheep": (245, 245, 240), "lion": (250, 200, 90), "frog": (120, 210, 110),
               "cat": (250, 170, 80), "dog": (210, 160, 100), "elephant": (180, 185, 205)}[name]
        if name == "lion":
            for i in range(12):
                a = i * math.pi / 6
                E(math.cos(a) * 0.3, math.sin(a) * 0.3, 0.14, 0.14, (220, 130, 50))
        if name == "sheep":
            for i in range(10):
                a = i * math.pi / 5
                E(math.cos(a) * 0.3, math.sin(a) * 0.28, 0.13, 0.13, (250, 250, 248))
        if name in ("cow",):
            for sx in (-1, 1):
                Poly([(sx * 0.22, -0.28), (sx * 0.34, -0.48), (sx * 0.3, -0.24)], (240, 230, 200))
                E(sx * 0.36, -0.1, 0.12, 0.07, (240, 240, 240))
        if name in ("cat",):
            for sx in (-1, 1):
                Poly([(sx * 0.1, -0.28), (sx * 0.32, -0.45), (sx * 0.3, -0.12)], col)
        if name == "dog":
            for sx in (-1, 1):
                E(sx * 0.33, -0.05, 0.11, 0.24, (150, 100, 60))
        if name == "elephant":
            for sx in (-1, 1):
                E(sx * 0.36, -0.02, 0.2, 0.26, (160, 165, 190))
        E(0, 0, 0.32, 0.3, col)
        if name == "cow":
            E(-0.12, -0.12, 0.1, 0.08, (60, 55, 60), outline=None)
            E(0, 0.14, 0.2, 0.12, (255, 190, 200))
            for sx in (-1, 1):
                E(sx * 0.07, 0.14, 0.025, 0.03, (120, 70, 80), outline=None)
        if name == "frog":
            for sx in (-1, 1):
                E(sx * 0.15, -0.27, 0.1, 0.1, col)
            eyes(0, -0.27, 0.05, 0.3)
            d.arc([x - 0.18 * s, y - 0.05 * s, x + 0.18 * s, y + 0.15 * s], 20, 160, fill=O, width=ow)
        else:
            eyes(0, -0.06)
            if name == "elephant":
                sw = math.sin(t * 3) * 0.06
                d.line([(x, y + 0.05 * s), (x + sw * s, y + 0.3 * s), (x + (0.12 + sw) * s, y + 0.42 * s)],
                       fill=(150, 155, 180, 255), width=int(0.1 * s), joint="curve")
            else:
                E(0, 0.07, 0.05 if name != "cow" else 0.0001, 0.035, (60, 50, 60), outline=None)
    elif name == "house":
        R(-0.35, -0.05, 0.35, 0.42, (255, 220, 170), 0.02)
        Poly([(-0.45, -0.02), (0, -0.42), (0.45, -0.02)], (230, 100, 90))
        R(-0.08, 0.15, 0.08, 0.42, (160, 110, 70), 0.02)
        R(0.14, 0.05, 0.28, 0.18, (180, 220, 250), 0.01)
    elif name == "book":
        Poly([(-0.45, -0.25), (0, -0.18), (0, 0.32), (-0.45, 0.25)], (120, 170, 250))
        Poly([(0.45, -0.25), (0, -0.18), (0, 0.32), (0.45, 0.25)], (150, 190, 255))
        for k in range(3):
            d.line([(x - 0.36 * s, y + (-0.1 + k * 0.1) * s), (x - 0.08 * s, y + (-0.05 + k * 0.1) * s)],
                   fill=(255, 255, 255, 255), width=ow)
    elif name == "balloon":
        d.line([(x, y + 0.3 * s), (x + 0.05 * s, y + 0.55 * s)], fill=O, width=ow)
        E(0, -0.05, 0.28, 0.35, (240, 110, 140))
        E(-0.1, -0.18, 0.06, 0.1, (255, 190, 210), outline=None)
    elif name == "heart":
        E(-0.15, -0.1, 0.19, 0.19, (240, 90, 120), outline=None)
        E(0.15, -0.1, 0.19, 0.19, (240, 90, 120), outline=None)
        Poly([(-0.33, -0.03), (0.33, -0.03), (0, 0.38)], (240, 90, 120))
    elif name == "cloud":
        for cx, cy, r in ((-0.22, 0.05, 0.2), (0, -0.08, 0.26), (0.24, 0.05, 0.19)):
            E(cx, cy, r, r * 0.9, (255, 255, 255))
    elif name == "butterfly":
        f = abs(math.sin(t * 9)) * 0.7 + 0.3
        for sx in (-1, 1):
            E(sx * 0.2 * f, -0.1, 0.2 * f, 0.18, (200, 150, 255))
            E(sx * 0.15 * f, 0.13, 0.13 * f, 0.12, (255, 170, 210))
        R(-0.03, -0.2, 0.03, 0.25, (80, 60, 70), 0.03)
    elif name == "egg":
        E(0, 0.02, 0.27, 0.36, (255, 250, 235))
    elif name == "banana":
        d.arc([x - 0.45 * s, y - 0.5 * s, x + 0.35 * s, y + 0.3 * s], 20, 150, fill=(250, 220, 70, 255),
              width=int(0.16 * s))
    elif name == "umbrella":
        d.pieslice([x - 0.45 * s, y - 0.4 * s, x + 0.45 * s, y + 0.3 * s], 180, 360, fill=(120, 160, 250, 255),
                   outline=O, width=ow)
        d.line([(x, y - 0.05 * s), (x, y + 0.4 * s)], fill=O, width=ow * 2)
        d.arc([x - 0.12 * s, y + 0.3 * s, x, y + 0.48 * s], 0, 180, fill=O, width=ow * 2)
    elif name == "rainbow":
        rainbow(d, x, y + 0.3 * s, s * 0.6, 1.0)
    elif name == "hat":
        R(-0.4, 0.1, 0.4, 0.2, (240, 100, 100), 0.04)
        R(-0.22, -0.3, 0.22, 0.12, (240, 100, 100), 0.08)
        R(-0.22, -0.02, 0.22, 0.06, (255, 220, 90), 0.01)


RAINBOW = [(255, 120, 120), (255, 180, 110), (255, 235, 120), (140, 220, 140), (120, 190, 255), (170, 150, 240)]


def rainbow(d, cx, base, r, k, alpha=230):
    """Rainbow arc centred at (cx, base); k 0..1 grows it from left to right."""
    if k <= 0:
        return
    band = r * 0.09
    for i, col in enumerate(RAINBOW):
        rr = r - i * band
        d.arc([cx - rr, base - rr, cx + rr, base + rr], 180, 180 + 180 * fx.clamp(k), fill=col + (alpha,),
              width=int(band) + 1)
