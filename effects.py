"""
effects - extra animation drawn on top of the cartoon frames.

  * ambient particles that follow the scene: birds, butterflies, falling leaves, flower petals, rain, snow,
    fireflies and twinkling stars
  * emotion effects next to a character's head: sparkles (happy), tears (sad), anger mark and steam (angry),
    "!" (surprised), "?" and dots (think), "ha ha" (laugh), music notes (dance)
  * scene transitions: fade and iris (circle) wipe
  * easing helpers for pop-in speech bubbles, bouncing title cards and the camera
  * the poem panel: verse lines shown as written, the line being read highlighted with a moving underline
"""
import math
import random
import re

from PIL import Image, ImageDraw

OUTLINE = (45, 38, 45)


# =========================================================================== easing
def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def ease_in_out(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def ease_out_back(x, k=1.70158):
    x = clamp(x) - 1
    return 1 + (k + 1) * x * x * x + k * x * x


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


# =========================================================================== ambient particles
RAIN = re.compile(r"\b(rain|raining|rainy|rained|storm|monsoon|drizzl\w*|umbrella)\b|बारिश|बरसात|वर्षा", re.I)
SNOW = re.compile(r"\b(snow|snowing|snowy|winter|christmas|ice)\b|बर्फ", re.I)
AUTUMN = re.compile(r"\b(autumn|fall season|falling leaves|dry leaves|leaves fall\w*|windy|strong wind|storm)\b|"
                    r"पत्ते|पतझड़|तेज़ हवा|तेज हवा|आँधी|आंधी", re.I)
FLOWER = re.compile(r"\b(flower|flowers|spring|garden|bloom\w*|petal\w*|rose)\b|फूल|बगीचा|बसंत", re.I)


BIRDS = re.compile(r"\b(birds?|fly|flying|flew|sky|chirp\w*|sparrow|parrot|crow|pigeon|tweet)\b|चिड़िया|पक्षी|उड़", re.I)
BUTTERFLY = re.compile(r"\b(butterfl\w*|flowers?|garden|meadow)\b|तितली|फूल|बगीचा", re.I)
NIGHT = re.compile(r"\b(night|moon|stars?|twinkl\w*|bed ?time|sleep)\b|रात|चाँद|चांद|तारे|सितारे", re.I)
FIREFLY = re.compile(r"\b(firefl\w*|glow ?worm|lantern)\b|जुगनू", re.I)
BUBBLES = re.compile(r"\b(bubbles?|bath|soap|underwater|fish)\b|बुलबुले|मछली", re.I)
SUNRISE = re.compile(r"\b(sunrise|sun rises|sun rose|dawn|wake up|woke up|good morning|morning)\b|सुबह|सूर्योदय", re.I)
SUNSET = re.compile(r"\b(sunset|sun sets|sun set|dusk|evening|goes down)\b|शाम|सूर्यास्त", re.I)
SUN = re.compile(r"\b(sun|sunny|sunshine)\b|सूरज|धूप", re.I)
WATER = re.compile(r"\b(river|stream|lake|pond|sea|ocean|waves?|water|beach|boat|swim\w*)\b|नदी|तालाब|समुद्र|पानी|लहर", re.I)
CLOUDS = re.compile(r"\b(clouds?|cloudy|sky|wind|breeze)\b|बादल|आसमान", re.I)
OUTDOOR = ("park", "street", "parking", "city", "night", "village", "beach", "forest", "busstop")


def scene_particles(bg, text, poem=False):
    """Which effects fit a scene. Only what the place or the words call for - never at random."""
    text = text or ""
    kinds = []
    outdoor = bg in OUTDOOR
    if RAIN.search(text):
        kinds.append("rain")
    elif SNOW.search(text):
        kinds.append("snow")
    night = bg == "night" or bool(NIGHT.search(text))
    if night and (outdoor or re.search(r"\bstars?\b|तारे", text, re.I)):
        kinds.append("stars")
    if FIREFLY.search(text) or (night and bg in ("forest", "village", "park")):
        kinds.append("fireflies")
    if BIRDS.search(text) and "rain" not in kinds and not night:
        kinds.append("birds")
    if BUTTERFLY.search(text) and "rain" not in kinds and not night and outdoor:
        kinds.append("butterflies")
    if FLOWER.search(text) and outdoor:
        kinds.append("bloom")
        if poem and "rain" not in kinds and "snow" not in kinds:
            kinds.append("petals")
    if AUTUMN.search(text) and "rain" not in kinds and outdoor:
        kinds.append("leaves")
    if BUBBLES.search(text):
        kinds.append("bubbles")
    if outdoor and not night:
        if SUNRISE.search(text):
            kinds.append("sunrise")
        elif SUNSET.search(text):
            kinds.append("sunset")
    if WATER.search(text) and (outdoor or bg == "beach"):
        kinds.append("water")
    if poem and not kinds:
        kinds.append("sparkles")      # a recited poem always gets a soft sparkle
    return kinds


class Ambient:
    """Particles for one scene. draw(img, t) draws them on an RGB image in place."""

    def __init__(self, kinds, W, H, seed=0):
        self.W, self.H, self.kinds = W, H, kinds
        rng = random.Random(seed)
        s = min(W, H)
        self.items = {}
        for k in kinds:
            if k == "birds":
                self.items[k] = [dict(y=rng.uniform(0.06, 0.3) * H, v=rng.uniform(0.05, 0.09) * W,
                                      x0=rng.uniform(0, 1.6) * W, size=rng.uniform(0.012, 0.02) * s,
                                      ph=rng.uniform(0, 6.28), dir=rng.choice((1, -1))) for _ in range(4)]
            elif k == "butterflies":
                self.items[k] = [dict(x0=rng.uniform(0.1, 0.9) * W, y0=rng.uniform(0.45, 0.75) * H,
                                      ax=rng.uniform(0.05, 0.12) * W, ay=rng.uniform(0.03, 0.06) * H,
                                      f=rng.uniform(0.08, 0.15), ph=rng.uniform(0, 6.28), size=0.012 * s,
                                      col=rng.choice([(255, 150, 60), (250, 210, 60), (180, 120, 255), (90, 170, 255)]))
                                 for _ in range(3)]
            elif k in ("leaves", "petals", "snow", "sparkles"):
                n = {"leaves": 14, "petals": 18, "snow": 60, "sparkles": 22}[k]
                self.items[k] = [dict(x0=rng.uniform(0, W), y0=rng.uniform(0, H), v=rng.uniform(0.04, 0.09) * H
                                      if k != "sparkles" else rng.uniform(0.01, 0.03) * H,
                                      sway=rng.uniform(0.01, 0.03) * W, f=rng.uniform(0.3, 0.7),
                                      ph=rng.uniform(0, 6.28), size=rng.uniform(0.006, 0.012) * s
                                      if k != "snow" else rng.uniform(0.003, 0.007) * s,
                                      col=rng.choice({"leaves": [(214, 120, 40), (190, 80, 40), (230, 170, 50)],
                                                      "petals": [(255, 170, 200), (255, 200, 220), (250, 140, 180)],
                                                      "snow": [(255, 255, 255)],
                                                      "sparkles": [(255, 240, 180), (255, 255, 255)]}[k]))
                                 for _ in range(n)]
            elif k == "rain":
                self.items[k] = [dict(x0=rng.uniform(0, W * 1.2), y0=rng.uniform(0, H), v=rng.uniform(1.1, 1.5) * H,
                                      l=rng.uniform(0.025, 0.045) * H) for _ in range(140)]
            elif k == "fireflies":
                self.items[k] = [dict(x0=rng.uniform(0.05, 0.95) * W, y0=rng.uniform(0.45, 0.9) * H,
                                      ax=rng.uniform(0.01, 0.04) * W, ay=rng.uniform(0.01, 0.03) * H,
                                      f=rng.uniform(0.1, 0.3), ph=rng.uniform(0, 6.28)) for _ in range(16)]
            elif k == "bubbles":
                self.items[k] = [dict(x0=rng.uniform(0.05, 0.95) * W, y0=rng.uniform(0, H), v=rng.uniform(0.05, 0.1) * H,
                                      sway=rng.uniform(0.01, 0.025) * W, f=rng.uniform(0.5, 1.0), ph=rng.uniform(0, 6.28),
                                      r=rng.uniform(0.012, 0.03) * s) for _ in range(12)]
            elif k == "bloom":
                ground = 0.97 * H
                xs = [0.04, 0.12, 0.88, 0.96] if W >= H else [0.06, 0.18, 0.82, 0.94]
                self.items[k] = [dict(x=x * W, y=ground - rng.uniform(0, 0.02) * H, h=rng.uniform(0.07, 0.11) * H,
                                      delay=0.3 + i * 0.35, col=[(255, 160, 190), (255, 210, 90), (190, 150, 255),
                                                                  (255, 140, 120)][i % 4]) for i, x in enumerate(xs)]
            elif k in ("sunrise", "sunset", "water"):
                self.items[k] = [dict()]
            elif k == "stars":
                self.items[k] = [dict(x=rng.uniform(0, W), y=rng.uniform(0, 0.4) * H, ph=rng.uniform(0, 6.28),
                                      f=rng.uniform(0.5, 1.5), size=rng.uniform(0.002, 0.005) * s) for _ in range(30)]

    def set_span(self, t0, t1):
        """The scene's start and end, for effects that move over the whole scene (sun rising, flowers opening)."""
        self.t0, self.t1 = t0, t1

    def draw(self, img, t):
        if not self.kinds:
            return
        t0, t1 = getattr(self, "t0", 0.0), getattr(self, "t1", 10.0)
        prog = clamp((t - t0) / max(0.5, t1 - t0))
        lt = t - t0
        d = ImageDraw.Draw(img, "RGBA")
        W, H = self.W, self.H
        for k, items in self.items.items():
            if k == "birds":
                for b in items:
                    span = W * 1.6
                    x = (b["x0"] + b["v"] * t) % span - 0.3 * W
                    if b["dir"] < 0:
                        x = W - x
                    y = b["y"] + math.sin(t * 0.8 + b["ph"]) * 0.01 * H
                    fl = math.sin(t * 9 + b["ph"])
                    s = b["size"]
                    d.line([(x - s, y - s * 0.6 * fl), (x, y), (x + s, y - s * 0.6 * fl)], fill=(40, 40, 50, 220),
                           width=max(2, int(s * 0.22)))
            elif k == "butterflies":
                for b in items:
                    x = b["x0"] + math.sin(t * b["f"] * 6.28 + b["ph"]) * b["ax"]
                    y = b["y0"] + math.sin(t * b["f"] * 12.5 + b["ph"]) * b["ay"]
                    w = abs(math.sin(t * 14 + b["ph"])) * b["size"] + b["size"] * 0.25
                    s = b["size"]
                    for sx in (-1, 1):
                        d.ellipse([x + sx * w * 0.1 - w if sx < 0 else x, y - s, x if sx < 0 else x + w, y + s * 0.2],
                                  fill=b["col"] + (230,))
                    d.line([(x, y - s * 0.6), (x, y + s * 0.5)], fill=(50, 40, 40, 255), width=max(1, int(s * 0.2)))
            elif k in ("leaves", "petals", "snow"):
                for p in items:
                    y = (p["y0"] + p["v"] * t) % (H * 1.1) - 0.05 * H
                    x = (p["x0"] + math.sin(t * p["f"] * 3 + p["ph"]) * p["sway"]) % W
                    s = p["size"]
                    if k == "snow":
                        d.ellipse([x - s, y - s, x + s, y + s], fill=(255, 255, 255, 220))
                    else:
                        a = t * p["f"] * 4 + p["ph"]
                        dx, dy = math.cos(a) * s * 1.3, math.sin(a) * s * 0.6
                        d.ellipse([x - abs(dx) - s * 0.3, y - abs(dy) - s * 0.3, x + abs(dx) + s * 0.3,
                                   y + abs(dy) + s * 0.3], fill=p["col"] + (215,))
            elif k == "sparkles":
                for p in items:
                    y = (p["y0"] - p["v"] * t) % H
                    x = (p["x0"] + math.sin(t * p["f"] + p["ph"]) * p["sway"]) % W
                    tw = 0.5 + 0.5 * math.sin(t * 3 * p["f"] + p["ph"])
                    star(d, x, y, p["size"] * (0.6 + tw), p["col"] + (int(90 + 140 * tw),))
            elif k == "rain":
                for p in items:
                    y = (p["y0"] + p["v"] * t) % (H * 1.1) - 0.05 * H
                    x = (p["x0"] - 0.25 * (p["v"] * t) % (W * 1.2)) % (W * 1.2) - 0.1 * W
                    d.line([(x, y), (x - p["l"] * 0.25, y + p["l"])], fill=(200, 215, 240, 150), width=2)
            elif k == "fireflies":
                for p in items:
                    x = p["x0"] + math.sin(t * p["f"] * 6.28 + p["ph"]) * p["ax"]
                    y = p["y0"] + math.cos(t * p["f"] * 5 + p["ph"]) * p["ay"]
                    glow = 0.5 + 0.5 * math.sin(t * 2.5 + p["ph"] * 3)
                    r = 0.004 * min(W, H)
                    d.ellipse([x - r * 3, y - r * 3, x + r * 3, y + r * 3], fill=(255, 240, 120, int(50 * glow)))
                    d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 250, 170, int(120 + 135 * glow)))
            elif k == "bubbles":
                for p in items:
                    y = H - ((H - p["y0"] + p["v"] * t) % (H * 1.1))
                    x = p["x0"] + math.sin(t * p["f"] * 2 + p["ph"]) * p["sway"]
                    r = p["r"]
                    d.ellipse([x - r, y - r, x + r, y + r], fill=(200, 235, 255, 60), outline=(255, 255, 255, 200),
                              width=max(1, int(r * 0.12)))
                    d.ellipse([x - r * 0.5, y - r * 0.6, x - r * 0.15, y - r * 0.25], fill=(255, 255, 255, 200))
            elif k == "bloom":
                for p in items:
                    g = ease_out((lt - p["delay"]) / 1.2)
                    if g <= 0:
                        continue
                    x, y, h = p["x"], p["y"], p["h"] * g
                    sway = math.sin(t * 1.3 + p["x"]) * h * 0.05
                    d.line([(x, y), (x + sway, y - h)], fill=(80, 160, 80, 255), width=max(2, int(p["h"] * 0.06)))
                    d.ellipse([x - h * 0.22, y - h * 0.45, x, y - h * 0.35], fill=(110, 190, 100, 255))
                    o = ease_out_back((lt - p["delay"] - 0.8) / 0.7)
                    if o > 0:
                        pr = p["h"] * 0.17 * o
                        cx, cy = x + sway, y - h
                        for i in range(6):
                            a = i * math.pi / 3 + t * 0.2
                            px, py = cx + math.cos(a) * pr, cy + math.sin(a) * pr
                            d.ellipse([px - pr * 0.75, py - pr * 0.75, px + pr * 0.75, py + pr * 0.75],
                                      fill=p["col"] + (255,), outline=OUTLINE + (200,))
                        d.ellipse([cx - pr * 0.6, cy - pr * 0.6, cx + pr * 0.6, cy + pr * 0.6], fill=(255, 220, 80, 255),
                                  outline=OUTLINE + (200,))
            elif k in ("sunrise", "sunset"):
                k2 = ease_in_out(prog)
                up = k2 if k == "sunrise" else 1 - k2
                cx = W * (0.78 if k == "sunrise" else 0.22) + (W * 0.08 * (k2 if k == "sunrise" else -k2))
                cy = H * (0.62 - 0.45 * up)
                r = min(W, H) * 0.07
                warm = 1 - up
                tint = Image.new("RGB", img.size, (255, 150, 90))
                img.paste(tint, (0, 0), Image.new("L", img.size, int(70 * warm)))
                d = ImageDraw.Draw(img, "RGBA")
                if getattr(self, "sun_disc", True):      # off when the background already has its own sun
                    d.ellipse([cx - r * 1.8, cy - r * 1.8, cx + r * 1.8, cy + r * 1.8], fill=(255, 230, 150, 60))
                    d.ellipse([cx - r, cy - r, cx + r, cy + r],
                              fill=(255, int(215 - 60 * warm), int(90 - 40 * warm), 255))
            elif k == "water":
                y0 = H * 0.66
                n = 7
                for i in range(n):
                    yy = y0 + (H * 0.28) * i / n
                    off = (t * W * 0.04 * (1 + i * 0.3)) % (W * 0.18)
                    xx = -W * 0.18 + off
                    while xx < W:
                        seg = W * 0.05
                        d.arc([xx, yy - seg * 0.15, xx + seg, yy + seg * 0.15], 200, 340, fill=(255, 255, 255, 90),
                              width=max(2, int(H * 0.003)))
                        xx += W * 0.18
            elif k == "stars":
                for p in items:
                    tw = 0.5 + 0.5 * math.sin(t * p["f"] * 3 + p["ph"])
                    star(d, p["x"], p["y"], p["size"] * (1 + 1.2 * tw), (255, 255, 230, int(120 + 135 * tw)))
        if "rain" in self.items:
            d = None
            img.paste(Image.new("RGB", img.size, (60, 70, 90)), (0, 0), Image.new("L", img.size, 40))


def star(d, x, y, r, fill):
    """A 4-point twinkle."""
    d.polygon([(x, y - r * 2), (x + r * 0.45, y - r * 0.45), (x + r * 2, y), (x + r * 0.45, y + r * 0.45),
               (x, y + r * 2), (x - r * 0.45, y + r * 0.45), (x - r * 2, y), (x - r * 0.45, y - r * 0.45)], fill=fill)


# =========================================================================== emotion effects
def emotion(d, kind, x, top, u, t, side=1):
    """Draw a small animated effect by a character's head. x: head centre, top: top of the head, u: size unit
    (character height / 100), t: seconds since the line started."""
    if t < 0:
        return
    pop = ease_out_back(t / 0.3)
    if kind in ("happy",):
        for i, (dx, dy) in enumerate(((-16, 2), (15, -2), (11, 12), (-13, 14))):
            tw = 0.5 + 0.5 * math.sin(t * 6 + i * 1.7)
            star(d, x + dx * u, top + dy * u, u * (1.0 + 0.9 * tw) * pop, (255, 215, 60, int(150 + 100 * tw)))
    elif kind == "laugh":
        f = _fx_font(int(7 * u))
        for i, word in enumerate(("Ha", "ha!")):
            ph = t * 2.5 + i * 0.8
            yy = top - 4 * u - (ph % 1.6) * 6 * u
            al = int(255 * clamp(1 - (ph % 1.6) / 1.6))
            d.text((x + (12 + i * 9) * u * side, yy), word, font=f, fill=(230, 80, 60, al),
                   stroke_width=max(1, int(u * 0.5)), stroke_fill=(255, 255, 255, al))
    elif kind == "sad":
        for i, ex in enumerate((-4.6, 4.6)):
            ph = (t * 0.9 + i * 0.45) % 1.0
            ty = top + (13 + ph * 14) * u
            r = u * 1.4
            al = int(230 * (1 - ph))
            d.ellipse([x + ex * u - r, ty - r, x + ex * u + r, ty + r * 1.3], fill=(90, 170, 245, al),
                      outline=(40, 100, 180, al))
    elif kind == "angry":
        cx, cy = x + 11 * u * side, top + 1 * u
        s = u * (3.2 + 0.6 * math.sin(t * 10)) * pop
        for a in range(4):
            ang = math.pi / 4 + a * math.pi / 2
            px, py = cx + math.cos(ang) * s * 0.55, cy + math.sin(ang) * s * 0.55
            d.arc([px - s * 0.6, py - s * 0.6, px + s * 0.6, py + s * 0.6],
                  math.degrees(ang) + 100, math.degrees(ang) + 260, fill=(225, 40, 40, 255), width=max(2, int(u * 0.9)))
        for i in range(2):
            ph = (t * 1.2 + i * 0.5) % 1.0
            sx = x + (-9 + 18 * i) * u
            sy = top - ph * 12 * u
            r = u * (2 + ph * 3)
            d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(235, 235, 240, int(170 * (1 - ph))))
    elif kind == "surprised":
        f = _fx_font(int(14 * u * pop))
        d.text((x + 13 * u * side, top - 10 * u), "!", font=f, fill=(240, 60, 60, 255),
               stroke_width=max(1, int(u * 0.7)), stroke_fill=(255, 255, 255, 255))
    elif kind == "think":
        bx, by = x + 15 * u * side, top - 6 * u
        for i, (dx, dy, r) in enumerate(((-5, 8, 1.2), (-2, 4, 1.8))):
            if t > 0.2 * i:
                d.ellipse([bx + dx * u * side - r * u, by + dy * u - r * u, bx + dx * u * side + r * u,
                           by + dy * u + r * u], fill=(255, 255, 255, 235), outline=OUTLINE + (255,))
        if t > 0.4:
            r = 5.5 * u
            d.ellipse([bx + 2 * u * side - r, by - 6 * u - r * 0.8, bx + 2 * u * side + r, by - 6 * u + r * 0.8],
                      fill=(255, 255, 255, 240), outline=OUTLINE + (255,), width=max(1, int(u * 0.4)))
            f = _fx_font(int(7 * u))
            n = 1 + int(t * 2.5) % 3
            txt = "?" if int(t) % 2 == 0 else "." * n
            tw = d.textbbox((0, 0), txt, font=f)
            d.text((bx + 2 * u * side - (tw[2] - tw[0]) / 2 - tw[0], by - 6 * u - (tw[3] - tw[1]) / 2 - tw[1]), txt,
                   font=f, fill=(60, 60, 80, 255))
    elif kind == "dance":
        for i in range(3):
            ph = (t * 0.7 + i * 0.33) % 1.0
            nx = x + (-14 + 14 * i) * u + math.sin(ph * 6.28) * 3 * u
            ny = top - ph * 18 * u
            note(d, nx, ny, u * 2.2, (120, 70, 200, int(255 * (1 - ph))))


def beat_notes(img, t, bpm, W, H, strength=1.0):
    """Music notes that float up on every beat from the bottom corners."""
    d = ImageDraw.Draw(img, "RGBA")
    beat = 60.0 / bpm
    cols = [(255, 140, 170), (130, 180, 255), (170, 130, 240), (110, 200, 150)]
    for k in range(4):
        b = math.floor(t / beat) - k
        if b < 0:
            continue
        age = t - b * beat
        life = beat * 4
        if age > life:
            continue
        side = 1 if b % 2 else -1
        x = W * (0.5 + side * 0.4) + math.sin(age * 2.5 + b) * W * 0.02
        y = H * 0.9 - age / life * H * 0.35
        al = int(220 * strength * clamp(1 - age / life) * clamp(age / 0.15))
        note(d, x, y, min(W, H) * 0.012, cols[b % 4] + (al,))


def note(d, x, y, s, fill):
    d.ellipse([x - s, y - s * 0.7, x + s * 0.6, y + s * 0.7], fill=fill)
    d.line([(x + s * 0.5, y), (x + s * 0.5, y - s * 3.2)], fill=fill, width=max(1, int(s * 0.35)))
    d.line([(x + s * 0.5, y - s * 3.2), (x + s * 1.6, y - s * 2.6)], fill=fill, width=max(1, int(s * 0.35)))


_fx_fonts = {}


def _fx_font(size):
    import script2video as s2v
    size = max(8, size)
    if size not in _fx_fonts:
        _fx_fonts[size] = s2v._font("bold", size)
    return _fx_fonts[size]


# =========================================================================== transitions
def iris(img, k, black=None):
    """Circle wipe: k=1 full picture, k=0 all black."""
    if k >= 0.999:
        return img
    W, H = img.size
    r = math.hypot(W, H) / 2 * ease_in_out(k)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).ellipse([W / 2 - r, H / 2 - r, W / 2 + r, H / 2 + r], fill=255)
    out = black.copy() if black is not None else Image.new("RGB", (W, H), (0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


# =========================================================================== camera
def camera(img, zoom, fx, fy):
    """Zoom into (fx, fy) (pixels). Returns (image, mapper) where mapper(x, y) gives the new screen position."""
    if zoom <= 1.001:
        return img, (lambda x, y: (x, y))
    W, H = img.size
    cw, ch = W / zoom, H / zoom
    x0 = clamp(fx - cw / 2, 0, W - cw)
    y0 = clamp(fy - ch / 2, 0, H - ch)
    out = img.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
    return out, (lambda x, y: ((x - x0) * zoom, (y - y0) * zoom))


# =========================================================================== poem panel
class PoemPanel:
    """Verse lines shown as written. Lines already read stay, the current one is highlighted with an underline
    that runs along while it is read, the next ones are faint."""

    def __init__(self, W, H):
        self.W, self.H = W, H
        self.cache = {}

    def _layout(self, lines):
        import script2video as s2v
        key = tuple(lines)
        if key in self.cache:
            return self.cache[key]
        W, H = self.W, self.H
        vertical = H > W
        fs = int((W * 0.052) if vertical else (H * 0.056))
        tmp = ImageDraw.Draw(Image.new("RGB", (8, 8)))
        max_w = int(W * (0.84 if vertical else 0.7))
        while True:
            font = s2v._font("bold", fs, " ".join(lines))
            rows = []
            for i, ln in enumerate(lines):
                for part in s2v._wrap(tmp, ln, font, max_w):
                    rows.append((i, part))
            if len(rows) <= (9 if vertical else 6) or fs < 18:
                break
            fs = int(fs * 0.88)
        lh = int(fs * 1.45)
        tw = max(s2v._text_w(tmp, r[1], font) for r in rows)
        pad = int(fs * 0.9)
        bw, bh = tw + 2 * pad, lh * len(rows) + 2 * pad - int(fs * 0.3)
        x0 = (W - bw) // 2
        y0 = int(H * 0.5 - bh / 2) if vertical else int(H * 0.93 - bh)
        y0 = max(int(H * 0.04), y0)
        panel = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        ImageDraw.Draw(panel).rounded_rectangle([0, 0, bw - 1, bh - 1], radius=int(fs * 0.7), fill=(12, 16, 32, 150))
        self.cache[key] = (font, rows, lh, pad, x0, y0, bw, bh, panel)
        return self.cache[key]

    def draw(self, img, lines, cur, frac, appear=1.0, nwords=None, since=0.0):
        """cur: index of the line being read; frac: 0..1 of that line; nwords: words of it said so far (they
        appear one by one, the newest bouncing); since: seconds since the newest word started."""
        import script2video as s2v
        font, rows, lh, pad, x0, y0, bw, bh, panel = self._layout(lines)
        a = clamp(appear)
        if a <= 0:
            return
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        layer.paste(panel, (x0, y0))
        d = ImageDraw.Draw(layer, "RGBA")
        y = y0 + pad - int(font.size * 0.15)
        sw = max(1, font.size // 14)
        space = s2v._text_w(d, "a b", font) - s2v._text_w(d, "ab", font)
        done_words = 0                         # words of the current line on rows above
        for i, part in rows:
            w = s2v._text_w(d, part, font)
            x = x0 + (bw - w) / 2
            if i != cur or nwords is None:
                if i < cur:
                    fill, al = (255, 255, 255), 235
                elif i == cur:
                    fill, al = (255, 220, 90), 255
                else:
                    fill, al = (255, 255, 255), 80
                d.text((x, y), part, font=font, fill=fill + (al,), stroke_width=sw, stroke_fill=(20, 20, 30, min(al, 200)))
            else:
                for wd in part.split(" "):
                    k = done_words
                    done_words += 1
                    ww = s2v._text_w(d, wd, font)
                    if k < nwords:
                        lift = 0
                        if k == nwords - 1:
                            lift = int(math.sin(clamp(since / 0.35) * math.pi) * font.size * 0.22)
                        d.text((x, y - lift), wd, font=font, fill=(255, 220, 90, 255), stroke_width=sw,
                               stroke_fill=(20, 20, 30, 200))
                    else:
                        d.text((x, y), wd, font=font, fill=(255, 255, 255, 90), stroke_width=sw,
                               stroke_fill=(20, 20, 30, 60))
                    x += ww + space
            y += lh
        if a < 1:
            layer.putalpha(layer.getchannel("A").point(lambda v: int(v * a)))
        img.paste(layer, (0, 0), layer)


# ----------------------------------------------------------------------------------------------------------
# "3D cartoon" look for our own drawings: every part between the dark outlines (face, shirt, arm, tree, wall)
# is shaded as if it were round and lit from the top-left: bright top-left edge, soft shine, darker
# bottom-right edge and soft darkening at the edges (ambient occlusion). Works on sprites and backgrounds.
def _blur(a, r):
    """Smooth float blur (three box blurs ~ gaussian), no 8-bit steps."""
    import numpy as np
    k = max(1, int(r * 0.9))
    for axis in (0, 1):
        for _ in range(3):
            c = np.cumsum(np.pad(a, [(k + 1, k) if ax == axis else (0, 0) for ax in range(a.ndim)], mode="edge"),
                          axis=axis)
            if axis == 0:
                a = (c[2 * k + 1:] - c[:-2 * k - 1]) / (2 * k + 1)
            else:
                a = (c[:, 2 * k + 1:] - c[:, :-2 * k - 1]) / (2 * k + 1)
    return a


def toon3d(img, radius=None, strength=1.4, shine=True, soften_lines=True):
    import numpy as np
    rgba = img.convert("RGBA")
    a = np.asarray(rgba, dtype=np.float32) / 255.0
    rgb, alpha = a[..., :3], a[..., 3]
    lum = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    part = alpha * (lum > 0.22)                      # outlines (very dark) separate the parts
    w, h = rgba.size
    r = radius or max(2.0, min(w, h) * 0.045)
    b = _blur(part, r)
    gy, gx = np.gradient(b)
    light = np.clip((gx * 0.7 + gy * 0.7) * r * 1.8, -1, 1)   # light from the top-left
    inner = np.clip(b / np.maximum(part, 1e-3), 0, 1)        # 1 deep inside a part, lower near its edge
    ao = 0.26 * (1 - inner) * (lum < 0.9)                    # keep eye whites and teeth bright
    f = 1.0 + strength * (0.2 * light - ao)
    out = rgb * f[..., None]
    if shine:
        s_ = np.clip(light - 0.4, 0, 1) * 0.8 * strength
        out = out + (1 - out) * s_[..., None]
    out = np.where(part[..., None] > 0, np.clip(out, 0, 1), rgb)
    if soften_lines:
        # dark outlines -> a dark shade of the colour beside them (3D cartoons have no black lines).
        # Pupils, mouth and other dark details are kept: only pixels close to a coloured part change.
        lw = max(1.5, min(w, h) * 0.012)
        nw = _blur(part, lw)
        nb = np.dstack([_blur(out[..., i] * part, lw) for i in range(3)])
        dark = (alpha > 0.5) & (part == 0)
        core = _blur(dark.astype(np.float32), lw * 1.3) > 0.8          # thick dark blobs: pupils, mouth, hair
        keep = _blur(core.astype(np.float32), lw * 1.3) > 0.03
        bluish = rgb[..., 2] > rgb[..., 0] + 0.02                         # pupils are blue-black, lines are not
        line = dark & (nw > 0.12) & ~keep & ~bluish
        col = nb / np.maximum(nw, 1e-3)[..., None] * 0.6
        out = np.where(line[..., None], np.clip(col, 0, 1), out)
    res = (np.dstack([out, alpha]) * 255).astype(np.uint8)
    return Image.fromarray(res, "RGBA")


def light_scene(img, night=False):
    """Soft 3D-movie lighting for a drawn background: warm light from the top, gentle haze far away and
    darker corners (vignette)."""
    import numpy as np
    W, H = img.size
    a = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx, ny = xx / W - 0.5, yy / H - 0.5
    vig = 1 - 0.22 * np.clip((nx ** 2 + ny ** 2) * 2.2 - 0.15, 0, 1)
    if night:
        glow = np.array([0.75, 0.82, 1.0], dtype=np.float32)
        warm = 1 + 0.10 * np.exp(-((nx - 0.25) ** 2 + (ny + 0.35) ** 2) * 9)
        a = a * glow * warm[..., None]
    else:
        warm = np.exp(-((nx + 0.25) ** 2 + (ny + 0.45) ** 2) * 5)     # sun glow at the top-left
        lum = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        a = a + (np.array([1.0, 0.93, 0.75], dtype=np.float32) - a) * (0.16 * warm * (1 - lum * 0.8))[..., None]
        haze = np.clip(1 - abs(ny + 0.05) * 4, 0, 1) * 0.04            # light haze near the horizon
        a = a + (np.array([0.85, 0.92, 1.0], dtype=np.float32) - a) * haze[..., None]
    a = a * vig[..., None]
    out = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), "RGB")
    from PIL import ImageEnhance
    return ImageEnhance.Contrast(ImageEnhance.Color(out).enhance(1.18)).enhance(1.05)   # vivid, like a 3D film


# =========================================================================== characters in the scene's light
def scene_light(bg):
    """Light of a background picture: average colour, brightness, the colour of its brightest parts and
    which side the light comes from (-1 left, 1 right)."""
    import numpy as np
    small = np.asarray(bg.convert("RGB").resize((64, 36)), dtype=np.float32) / 255.0
    lum = small @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    amb = small.reshape(-1, 3).mean(0)
    thr = np.quantile(lum, 0.9)
    light = small[lum >= thr].mean(0)
    top = lum[:24]
    side = 1 if top[:, 32:].mean() > top[:, :32].mean() else -1
    ground = small[27:, :].reshape(-1, 3).mean(0)
    return {"amb": amb, "lum": float(lum.mean()), "light": light, "side": side, "ground": ground}


def grade_sprite(sprite, L, strength=1.0):
    """Put a character into the scene's light: its colour cast and brightness, a soft rim of light on the
    side the light comes from, and a touch of the scene's haze. Outlines and eyes keep their contrast."""
    import numpy as np
    a = np.asarray(sprite, dtype=np.float32) / 255.0
    rgb, al = a[..., :3], a[..., 3]
    amb, lum = L["amb"], L["lum"]
    src = 0.65 * np.asarray(L["light"]) + 0.35 * amb      # mostly the colour of the light, not of the grass
    tint = src / max(1e-3, float(src.mean()))
    tint = 1.0 + (np.clip(tint, 0.82, 1.18) - 1.0) * 0.22 * strength
    bright = float(np.clip(0.70 + 0.48 * lum, 0.66, 1.04))
    bright = 1.0 + (bright - 1.0) * strength
    out = rgb * tint * bright
    gray = out.mean(-1, keepdims=True)
    out = gray + (out - gray) * (1.0 - 0.08 * strength)                 # a little less candy-coloured
    # rim light: the edge of the figure that faces the light
    dx = max(1, int(sprite.width * 0.011))
    shifted = np.zeros_like(al)
    if L["side"] > 0:
        shifted[:, :-dx] = al[:, dx:]
    else:
        shifted[:, dx:] = al[:, :-dx]
    rim = np.clip(al - shifted, 0, 1)
    up = np.zeros_like(al)
    up[dx:, :] = al[:-dx, :]
    rim = np.clip(rim + np.clip(al - up, 0, 1) * 0.4, 0, 1)
    rim = rim * (al > 0.6)                                               # only on the figure, not its outer fringe
    out = out + (np.asarray(L["light"]) * 1.1 - out) * (rim[..., None] * 0.26 * strength)
    out = out + (amb - out) * (0.05 * strength)                          # same air as the picture
    res = np.dstack([np.clip(out, 0, 1), al]) * 255
    return Image.fromarray(res.astype(np.uint8), "RGBA")
