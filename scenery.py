"""
scenery - backgrounds made to match the script.

Two ways (chosen in the app):
  * "ai" / "ai-3d" / "ai-storybook" / "ai-flat" : a cartoon background picture (3D cartoon style by default) drawn by a free online AI (Pollinations.ai) from the scene's
              description in the script. Pictures are cached in .cache/bg/. If the AI fails, the drawing is used.
              The scene description is sent to Pollinations; the free service adds a small logo.
  * "drawn" : built-in drawings (16 places), plus objects the script mentions (dog, cat, car, ball, ...).
"""
import hashlib
import io
import threading
import time
import urllib.error
import os
import random
import re
import urllib.parse
import urllib.request
import zlib
import tempfile

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
BG_CACHE = os.path.join(HERE, ".cache", "bg")
OUTLINE = (45, 38, 45)
SS = 2
_ai_lock = threading.Lock()      # one request at a time (the free service allows 1 picture per 45 s)

EXTRA_BACKGROUNDS = ("hospital", "shop", "kitchen", "restaurant", "village", "beach", "forest", "busstop",
                     "bedroom")

PLACE_TEXT = {
    "park": "a sunny public park with green grass, trees and a bench",
    "street": "a city street with shops, buildings and a sidewalk",
    "parking": "an outdoor parking lot with parked cars and a parking sign",
    "city": "a city plaza with tall buildings",
    "office": "an office room, desks with computers and a window along the back wall, open floor in front",
    "home": "a cozy family living room, sofa and window against the back wall, open floor and rug in front",
    "classroom": "a school classroom seen from the teacher's side: green chalkboard on the wall, rows of desks further back, wide empty floor in front",
    "night": "a quiet city street at night with a moon and stars",
    "hospital": "a clean hospital room, bed and medical equipment against the back wall, open floor in front",
    "shop": "a small grocery shop, shelves of products and a counter at the back, open floor in front",
    "kitchen": "a home kitchen, cabinets, stove and fridge along the back wall, open floor in front",
    "restaurant": "a friendly restaurant, tables and chairs further back, open floor in front",
    "village": "an Indian village with small huts, fields and a well",
    "beach": "a sunny beach with sand, sea waves and palm trees",
    "forest": "a green forest with tall trees and bushes",
    "busstop": "a bus stop on a city road with a bus shelter",
    "bedroom": "a cozy child's bedroom, window with curtains, a shelf and a lamp on the back wall, soft rug, "
               "wide open wooden floor",
}
STAGE_PROP_TEXT = {"bed": "bed", "door": "door", "chair": "chair", "desk": "desk or table",
                   "board": "blackboard", "sofa": "sofa", "bench": "bench"}

PROPS = [
    ("dog", r"\b(dog|dogs|puppy|puppies)\b|कुत्त|पिल्ल"),
    ("cat", r"\b(cat|cats|kitten|kittens|kitty)\b|बिल्ली"),
    ("car", r"\b(car|cars|taxi|jeep)\b|गाड़ी|गाडी|कार\b"),
    ("bicycle", r"\b(bicycle|cycle|bike)\b|साइकिल"),
    ("ball", r"\b(ball|football|cricket)\b|गेंद"),
    ("bench", r"\bbench\b|बेंच"),
    ("tree", r"\b(tree|trees)\b|पेड़|पेड"),
    ("flowers", r"\b(flower|flowers|garden)\b|फूल"),
    ("balloon", r"\b(balloon|balloons|birthday)\b|गुब्बार"),
    ("kite", r"\b(kite|kites)\b|पतंग"),
]


def find_props(text):
    low = (text or "").lower()
    return [n for n, p in PROPS if re.search(p, low)][:4]


# =========================================================================== AI pictures
# picture styles for AI backgrounds ("ai" alone = the default, 3d)
AI_STYLES = {
    # Keep this as a specific visual art direction: the old generic "3D cartoon" wording produced
    # simple, toy-like plates that did not match the user's cinematic animated-film reference.
    "3d": "premium cinematic stylized 3D animated feature film environment, richly detailed handcrafted world, "
          "believable dimensional materials with soft tactile texture, rounded appealing shapes, lush layered set "
          "dressing, expressive color design, warm golden-hour key light, soft global illumination, subtle rim light, "
          "atmospheric depth, gentle volumetric sun rays, filmic color grading, polished high-end CGI render, "
          "beautifully composed and emotionally warm",
    "storybook": "children's storybook illustration background, soft painted textures, warm pastel colors, "
                 "dreamy gentle lighting, detailed and whimsical, picture book art",
    "flat": "flat 2D cartoon background illustration, children's animated TV show style, bright clean colors, "
            "simple shapes",
}
DEFAULT_STYLE = "3d"


def style_of(mode):
    """'ai' -> '3d', 'ai-storybook' -> 'storybook'; None for drawn backgrounds."""
    if not mode or not mode.startswith("ai"):
        return None
    s = mode.split("-", 1)[1] if "-" in mode else DEFAULT_STYLE
    return s if s in AI_STYLES else DEFAULT_STYLE


PEOPLE = re.compile(r"\b(people|persons?|man|men|woman|women|boys?|girls?|child|children|kids?|baby|"
                    r"queen|king|rani|raja|soldiers?|army|crowd|students?|teachers?|family|friends?|daughters?|sons?|"
                    r"father|mother|papa|mama|mom|dad|grand\w*|uncle|aunt|brother|sister|officer|doctor|"
                    r"dog|dogs|cat|cats|kitten|puppy|animals?|bird|cow|"
                    r"he|she|they|someone|sitting|standing|riding|holding|speaking|reading|giving)\b", re.I)


def _no_people(desc):
    """Our cartoon characters stand in front of the picture, so the picture itself must be an empty place:
    keep only the parts of the description that talk about the place."""
    parts = [p.strip() for p in re.split(r"[.,;!?।]", desc) if p.strip()]
    keep = [p for p in parts if not PEOPLE.search(p)]
    return ", ".join(keep)


def ai_prompt(bg, desc, props, night, style=DEFAULT_STYLE, stage_props=()):
    desc = _no_people(desc or "")
    base = PLACE_TEXT.get(bg, bg)
    place = (base + ", " + desc.strip()) if desc and len(desc.strip()) > 3 else base
    # animals and small things are drawn by the app in front of the picture - the picture is only the place
    things = [p for p in props if p not in ("ball", "balloon", "kite", "dog", "cat")]
    extra = (", with " + ", ".join(things)) if things else ""
    indoor = bg in ("home", "bedroom", "classroom", "office", "hospital", "shop", "kitchen", "restaurant")
    tod = ""
    if night and "night" not in place.lower():
        tod = (", dark at night, dim moody light, deep blue shadows, only a little warm light" if indoor else
               ", at night, moonlight, glowing stars, dark blue sky")
    look = AI_STYLES.get(style, AI_STYLES[DEFAULT_STYLE])
    if tod:                                   # a dark scene: not "sunny daylight"
        look = re.sub(r"warm sunny daylight|sunny|bright daylight|daylight", "night-time lighting", look)
    no_props = ""
    if stage_props:                 # the app draws the bed / door / chair the characters use: not in the picture
        names = [STAGE_PROP_TEXT[p] for p in stage_props if p in STAGE_PROP_TEXT]
        place = re.sub(r"\b(%s)s?\b,?" % "|".join(re.escape(n) for n in names), "", place) if names else place
        no_props = " No %s anywhere in the picture." % ", no ".join(names) if names else ""
    return ("%s. The place: %s%s%s. Create a polished cinematic establishing frame with rich foreground, middle "
            "ground and background depth. Landscape only: empty scene with nobody in it, no people, no animals, "
            "no creatures, no characters, no lettering, no logos, no watermark. Wide shot at child eye level. "
            "Keep the central lower third open and readable for separately animated characters; place detailed "
            "environment dressing around the sides and in the middle distance. Strong but natural composition, "
            "soft cinematic depth of field.%s" %
            (look, place[:300], extra, tod, no_props))


def _no_logo(img, W, H):
    """The free service prints a small "pollinations.ai" logo in the bottom-right corner (within the bottom 7%).
    Trim a thin edge (keeping the shape of the picture) so it is gone."""
    w, h = img.size
    cut = 0.075
    return img.crop((int(w * cut / 2), 0, int(w * (1 - cut / 2)), int(h * (1 - cut)))).resize((W, H), Image.LANCZOS)


def _read_bg_cache(path, W, H):
    """Return a fully decoded background from cache, discarding corrupt files."""
    if not os.path.isfile(path):
        return None
    try:
        with Image.open(path) as cached:
            img = cached.convert("RGB")
            img.load()
        return _no_logo(img, W, H)
    except (OSError, ValueError):
        try:
            os.unlink(path)
        except OSError:
            pass
        return None


def ai_background(prompt, W, H, progress=print):
    """Return a PIL image (W x H) from Pollinations, or None if it fails. Cached by prompt."""
    os.makedirs(BG_CACHE, exist_ok=True)
    key = hashlib.sha1(("%s|%dx%d" % (prompt, W, H)).encode("utf-8")).hexdigest()[:20]
    path = os.path.join(BG_CACHE, key + ".jpg")
    with _ai_lock:
        cached = _read_bg_cache(path, W, H)
    if cached is not None:
        return cached
    rw, rh = (1280, 720) if W >= H else (720, 1280)
    url = "https://image.pollinations.ai/prompt/%s?%s" % (
        urllib.parse.quote(prompt), urllib.parse.urlencode(
            {"width": rw, "height": rh, "seed": zlib.crc32(prompt.encode()) % 100000, "model": "flux", "nologo": "true"}))
    last = None
    headers = {"User-Agent": "Mozilla/5.0"}
    if os.environ.get("POLLINATIONS_KEY"):          # optional key from enter.pollinations.ai: no waiting
        headers["Authorization"] = "Bearer " + os.environ["POLLINATIONS_KEY"]
    waited = 0
    for attempt in range(8):
        try:
            with _ai_lock:
                cached = _read_bg_cache(path, W, H)  # made meanwhile by another job (e.g. started at Preview)
                if cached is not None:
                    return cached
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = r.read()
            img = Image.open(io.BytesIO(data)).convert("RGB")
            if img.width < 200:
                raise ValueError("picture too small")
            fd, tmp = tempfile.mkstemp(prefix="background-", suffix=".jpg.tmp", dir=BG_CACHE)
            os.close(fd)
            try:
                img.save(tmp, format="JPEG", quality=92)
                with _ai_lock:
                    os.replace(tmp, path)
            finally:
                try:
                    os.unlink(tmp)
                except FileNotFoundError:
                    pass
            return _no_logo(img, W, H)
        except urllib.error.HTTPError as e:
            last = e
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                pass
            m = re.search(r"[Rr]etry after (\d+)\s*s", body)
            if e.code in (402, 429) and m and waited < 300:
                wait = int(m.group(1)) + 2
                progress("  Free AI allows 1 picture every 45 seconds - waiting %ds..." % wait)
                time.sleep(wait)
                waited += wait
                continue
            if e.code in (402, 429, 500, 502, 503, 504) and waited < 300:
                w = 46 if e.code in (402, 429) else 20
                progress("  Free AI is busy - waiting %ds and trying again..." % w)
                time.sleep(w)
                waited += w
                continue
            break
        except Exception as e:
            last = e
            time.sleep(3)
    progress("  AI background failed (%s) - using a drawing instead" % last)
    return None


# =========================================================================== extra drawings
def _g(d, W, y0, y1, top, bot):
    for y in range(int(y0), int(y1)):
        t = (y - y0) / max(1, (y1 - y0))
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))


def _tree(d, x, base, s, col=(70, 160, 70)):
    d.rectangle([x - 0.08 * s, base - s, x + 0.08 * s, base], fill=(120, 80, 45), outline=OUTLINE)
    for dx, dy, r in ((0, -1.25, 0.5), (-0.35, -0.95, 0.4), (0.35, -0.95, 0.4), (0, -0.8, 0.38)):
        d.ellipse([x + dx * s - r * s, base + dy * s - r * s, x + dx * s + r * s, base + dy * s + r * s],
                  fill=col, outline=tuple(max(0, c - 35) for c in col), width=max(1, int(s * 0.02)))


def _palm(d, x, base, s):
    d.polygon([(x - 0.05 * s, base), (x + 0.05 * s, base), (x + 0.12 * s, base - s), (x + 0.04 * s, base - s)],
              fill=(150, 105, 60), outline=OUTLINE)
    tx, ty = x + 0.08 * s, base - s
    for ang in (-160, -120, -60, -20, -90):
        import math
        a = math.radians(ang)
        d.polygon([(tx, ty), (tx + 0.55 * s * math.cos(a - 0.15), ty + 0.55 * s * math.sin(a - 0.15) + 0.15 * s),
                   (tx + 0.6 * s * math.cos(a), ty + 0.6 * s * math.sin(a) + 0.2 * s)],
                  fill=(60, 150, 70), outline=(40, 110, 50))


def _indoor(d, W, H, wall, floor=(196, 150, 105), hz=0.66):
    _g(d, W, 0, hz * H, wall, tuple(max(0, v - 18) for v in wall))
    _g(d, W, hz * H, H, floor, tuple(max(0, v - 30) for v in floor))
    d.rectangle([0, hz * H - 10, W, hz * H + 4], fill=tuple(max(0, v - 45) for v in floor))
    return hz * H


def draw_extra(name, W, H):
    """Draw one of EXTRA_BACKGROUNDS. Returns (RGB image W x H, has_sky)."""
    W2, H2 = W * SS, H * SS
    img = Image.new("RGB", (W2, H2))
    d = ImageDraw.Draw(img, "RGBA")
    rng = random.Random(name)
    sky = ((110, 185, 245), (215, 238, 255))
    has_sky = name in ("village", "beach", "forest", "busstop")
    if name == "hospital":
        hz = _indoor(d, W2, H2, (225, 240, 245), (205, 215, 220))
        for y in range(int(hz), H2, int(0.06 * H2)):
            d.line([(0, y), (W2, y)], fill=(185, 195, 200), width=2)
        cx, cy, r = 0.5 * W2, 0.2 * H2, 0.06 * H2
        d.rounded_rectangle([cx - r * 1.4, cy - r * 1.4, cx + r * 1.4, cy + r * 1.4], radius=12, fill=(255, 255, 255),
                            outline=OUTLINE, width=4)
        d.rectangle([cx - r * 0.3, cy - r, cx + r * 0.3, cy + r], fill=(225, 50, 60))
        d.rectangle([cx - r, cy - r * 0.3, cx + r, cy + r * 0.3], fill=(225, 50, 60))
        d.rounded_rectangle([0.65 * W2, 0.42 * H2, 0.97 * W2, 0.58 * H2], radius=14, fill=(250, 250, 250),
                            outline=OUTLINE, width=4)
        d.rounded_rectangle([0.66 * W2, 0.38 * H2, 0.75 * W2, 0.45 * H2], radius=14, fill=(255, 255, 255),
                            outline=OUTLINE, width=3)
        d.rectangle([0.65 * W2, 0.48 * H2, 0.97 * W2, 0.58 * H2], fill=(120, 180, 230), outline=OUTLINE, width=3)
        for x in (0.67, 0.95):
            d.rectangle([x * W2, 0.58 * H2, x * W2 + 12, hz + 0.02 * H2], fill=(150, 150, 160))
        d.rectangle([0.05 * W2, 0.1 * H2, 0.25 * W2, 0.4 * H2], fill=(170, 215, 245), outline=(240, 240, 240),
                    width=int(0.012 * H2))
        d.line([(0.15 * W2, 0.1 * H2), (0.15 * W2, 0.4 * H2)], fill=(240, 240, 240), width=int(0.008 * H2))
        d.rectangle([0.3 * W2, 0.36 * H2, 0.33 * W2, hz], fill=(160, 160, 170))
        d.rounded_rectangle([0.28 * W2, 0.3 * H2, 0.35 * W2, 0.37 * H2], radius=6, fill=(60, 70, 80), outline=OUTLINE,
                            width=3)
        d.line([(0.285 * W2, 0.335 * H2), (0.3 * W2, 0.335 * H2), (0.31 * W2, 0.31 * H2), (0.32 * W2, 0.355 * H2),
                (0.345 * W2, 0.335 * H2)], fill=(90, 230, 120), width=4)
    elif name == "shop":
        hz = _indoor(d, W2, H2, (250, 236, 200), (200, 170, 130))
        cols = [(230, 80, 80), (80, 160, 230), (250, 200, 60), (120, 200, 110), (240, 140, 60), (180, 110, 200)]
        for sx in (0.03, 0.55):
            x0, x1 = sx * W2, (sx + 0.42) * W2
            d.rectangle([x0, 0.08 * H2, x1, hz - 0.02 * H2], fill=(170, 120, 75), outline=OUTLINE, width=4)
            for k in range(4):
                y = 0.08 * H2 + (k + 1) * (hz - 0.1 * H2) / 4
                d.rectangle([x0, y - 8, x1, y], fill=(130, 90, 55))
                x = x0 + 12
                while x < x1 - 40:
                    bw, bh = rng.uniform(26, 50), rng.uniform(40, 0.11 * H2)
                    d.rectangle([x, y - 8 - bh, x + bw, y - 8], fill=rng.choice(cols), outline=OUTLINE, width=2)
                    x += bw + 6
        d.rounded_rectangle([0.3 * W2, 0.5 * H2, 0.7 * W2, hz + 0.04 * H2], radius=10, fill=(140, 95, 60),
                            outline=OUTLINE, width=4)
        d.rectangle([0.33 * W2, 0.44 * H2, 0.43 * W2, 0.5 * H2], fill=(60, 60, 70), outline=OUTLINE, width=3)
    elif name == "bedroom":
        hz = _indoor(d, W2, H2, (190, 215, 240), (200, 160, 115))
        for x in range(0, W2, 90):                                    # soft wallpaper stripes
            d.rectangle([x, 0, x + 40, hz - 10], fill=(200, 224, 246))
        d.rectangle([0.46 * W2, 0.10 * H2, 0.66 * W2, 0.40 * H2], fill=(150, 205, 250), outline=OUTLINE, width=4)
        d.line([(0.56 * W2, 0.10 * H2), (0.56 * W2, 0.40 * H2)], fill=OUTLINE, width=3)
        d.line([(0.46 * W2, 0.25 * H2), (0.66 * W2, 0.25 * H2)], fill=OUTLINE, width=3)
        for x0, x1 in ((0.42, 0.48), (0.64, 0.70)):                  # curtains
            d.rounded_rectangle([x0 * W2, 0.07 * H2, x1 * W2, 0.46 * H2], radius=12, fill=(240, 150, 120),
                                outline=OUTLINE, width=3)
        d.rectangle([0.40 * W2, 0.06 * H2, 0.72 * W2, 0.08 * H2], fill=(130, 90, 60))
        d.rectangle([0.06 * W2, 0.24 * H2, 0.22 * W2, 0.26 * H2], fill=(160, 110, 70), outline=OUTLINE, width=3)
        for i, col in enumerate(((230, 80, 80), (80, 150, 230), (250, 200, 60), (120, 200, 120))):
            d.rectangle([(0.075 + i * 0.03) * W2, 0.17 * H2, (0.098 + i * 0.03) * W2, 0.24 * H2], fill=col,
                        outline=OUTLINE, width=2)
        d.ellipse([0.30 * W2, hz + 0.08 * H2, 0.70 * W2, hz + 0.24 * H2], fill=(150, 200, 170), outline=OUTLINE,
                  width=3)                                             # rug
        d.ellipse([0.82 * W2, 0.12 * H2, 0.9 * W2, 0.2 * H2], fill=(255, 255, 255), outline=OUTLINE, width=3)
        d.line([(0.86 * W2, 0.12 * H2), (0.86 * W2, 0.16 * H2)], fill=OUTLINE, width=3)  # clock
        d.line([(0.86 * W2, 0.16 * H2), (0.88 * W2, 0.16 * H2)], fill=OUTLINE, width=3)
    elif name == "kitchen":
        hz = _indoor(d, W2, H2, (245, 245, 235), (210, 190, 160))
        for x in range(0, W2, 60):
            d.line([(x, 0.3 * H2), (x, 0.5 * H2)], fill=(225, 225, 215), width=2)
        d.rectangle([0, 0.04 * H2, 0.62 * W2, 0.24 * H2], fill=(120, 170, 200), outline=OUTLINE, width=4)
        for x in (0.155, 0.31, 0.465):
            d.line([(x * W2, 0.04 * H2), (x * W2, 0.24 * H2)], fill=OUTLINE, width=3)
        d.rectangle([0, 0.5 * H2, 0.62 * W2, hz], fill=(120, 170, 200), outline=OUTLINE, width=4)
        d.rectangle([0, 0.48 * H2, 0.62 * W2, 0.52 * H2], fill=(230, 230, 230), outline=OUTLINE, width=3)
        d.rectangle([0.32 * W2, 0.44 * H2, 0.48 * W2, 0.48 * H2], fill=(60, 60, 65))
        d.rounded_rectangle([0.35 * W2, 0.38 * H2, 0.44 * W2, 0.44 * H2], radius=8, fill=(170, 170, 180),
                            outline=OUTLINE, width=3)
        d.rounded_rectangle([0.75 * W2, 0.12 * H2, 0.92 * W2, hz], radius=14, fill=(235, 240, 245), outline=OUTLINE,
                            width=4)
        d.line([(0.75 * W2, 0.35 * H2), (0.92 * W2, 0.35 * H2)], fill=OUTLINE, width=3)
        d.rectangle([0.88 * W2, 0.2 * H2, 0.895 * W2, 0.3 * H2], fill=(150, 150, 160))
    elif name == "restaurant":
        hz = _indoor(d, W2, H2, (240, 210, 170), (150, 95, 60))
        for x in (0.15, 0.5, 0.85):
            d.line([(x * W2, 0), (x * W2, 0.12 * H2)], fill=(60, 60, 60), width=3)
            d.polygon([(x * W2 - 40, 0.16 * H2), (x * W2 + 40, 0.16 * H2), (x * W2, 0.11 * H2)], fill=(240, 180, 60),
                      outline=OUTLINE)
            d.ellipse([x * W2 - 50, 0.15 * H2, x * W2 + 50, 0.22 * H2], fill=(255, 230, 150, 70))
        for x in (0.1, 0.45, 0.8):
            d.rectangle([x * W2, 0.5 * H2, (x + 0.16) * W2, 0.53 * H2], fill=(250, 250, 250), outline=OUTLINE, width=3)
            d.polygon([(x * W2, 0.53 * H2), ((x + 0.16) * W2, 0.53 * H2), ((x + 0.15) * W2, 0.6 * H2),
                       ((x + 0.01) * W2, 0.6 * H2)], fill=(220, 70, 70), outline=OUTLINE)
            d.rectangle([(x + 0.075) * W2, 0.6 * H2, (x + 0.085) * W2, hz], fill=(90, 60, 40))
        d.rectangle([0.35 * W2, 0.08 * H2, 0.65 * W2, 0.3 * H2], fill=(40, 40, 40), outline=(120, 80, 50), width=10)
        d.text((0.38 * W2, 0.12 * H2), "MENU", fill=(255, 255, 255))
    elif name == "village":
        hz = 0.58 * H2
        _g(d, W2, 0, hz, *sky)
        d.ellipse([0.8 * W2, 0.06 * H2, 0.8 * W2 + 0.12 * H2, 0.18 * H2], fill=(255, 215, 80))
        _g(d, W2, hz, H2, (170, 200, 90), (130, 170, 70))
        for i in range(0, 8):
            y = hz + 0.03 * H2 + i * 0.018 * H2
            d.line([(0.45 * W2, y), (W2, y)], fill=(120, 160, 60), width=3)
        for x in (0.05, 0.28):
            d.rectangle([x * W2, hz - 0.14 * H2, (x + 0.16) * W2, hz + 0.04 * H2], fill=(205, 150, 100), outline=OUTLINE,
                        width=4)
            d.polygon([((x - 0.02) * W2, hz - 0.14 * H2), ((x + 0.18) * W2, hz - 0.14 * H2), ((x + 0.08) * W2, hz - 0.3 * H2)],
                      fill=(190, 160, 80), outline=OUTLINE)
            d.rectangle([(x + 0.06) * W2, hz - 0.06 * H2, (x + 0.1) * W2, hz + 0.04 * H2], fill=(110, 70, 40))
        d.ellipse([0.62 * W2, hz + 0.02 * H2, 0.76 * W2, hz + 0.08 * H2], fill=(150, 150, 150), outline=OUTLINE, width=4)
        d.rectangle([0.62 * W2, hz - 0.02 * H2, 0.76 * W2, hz + 0.05 * H2], fill=(160, 160, 160), outline=OUTLINE, width=4)
        _tree(d, 0.92 * W2, hz + 0.02 * H2, 0.25 * H2)
    elif name == "beach":
        hz = 0.5 * H2
        _g(d, W2, 0, hz, (100, 190, 250), (200, 235, 255))
        d.ellipse([0.75 * W2, 0.06 * H2, 0.75 * W2 + 0.13 * H2, 0.19 * H2], fill=(255, 210, 70))
        _g(d, W2, hz, hz + 0.16 * H2, (40, 140, 210), (80, 180, 225))
        for i in range(6):
            y = hz + 0.03 * H2 + i * 0.022 * H2
            for x in range(-40, W2, 120):
                d.arc([x, y, x + 80, y + 18], 200, 340, fill=(230, 245, 255), width=3)
        _g(d, W2, hz + 0.16 * H2, H2, (245, 225, 170), (230, 200, 140))
        d.polygon([(0, hz + 0.16 * H2), (W2, hz + 0.16 * H2), (W2, hz + 0.18 * H2), (0, hz + 0.2 * H2)],
                  fill=(250, 250, 250, 160))
        _palm(d, 0.07 * W2, hz + 0.3 * H2, 0.35 * H2)
        _palm(d, 0.9 * W2, hz + 0.28 * H2, 0.3 * H2)
    elif name == "forest":
        hz = 0.62 * H2
        _g(d, W2, 0, hz, (150, 205, 235), (210, 235, 220))
        for k in range(18):
            x = rng.uniform(-0.05, 1.05) * W2
            _tree(d, x, hz + rng.uniform(-0.02, 0.04) * H2, rng.uniform(0.25, 0.42) * H2,
                  col=rng.choice([(55, 130, 60), (70, 150, 70), (45, 115, 55)]))
        _g(d, W2, hz, H2, (90, 150, 70), (65, 120, 55))
        for _ in range(30):
            x, y = rng.uniform(0, W2), rng.uniform(hz + 0.05 * H2, H2)
            d.ellipse([x, y, x + 60, y + 30], fill=(60, 130, 60), outline=(40, 100, 45), width=2)
    elif name == "busstop":
        hz = 0.55 * H2
        _g(d, W2, 0, hz, *sky)
        x = -20
        while x < W2:
            bw = rng.uniform(0.1, 0.16) * W2
            top = rng.uniform(0.18, 0.34) * H2
            d.rectangle([x, top, x + bw, hz], fill=rng.choice([(196, 160, 140), (170, 185, 205), (220, 200, 160)]),
                        outline=OUTLINE, width=2)
            x += bw + 10
        d.rectangle([0, hz, W2, hz + 0.13 * H2], fill=(75, 78, 85))
        bx = 0.45 * W2
        d.rounded_rectangle([bx, hz - 0.05 * H2, bx + 0.42 * W2, hz + 0.11 * H2], radius=18, fill=(240, 180, 40),
                            outline=OUTLINE, width=4)
        for k in range(5):
            d.rectangle([bx + (0.02 + k * 0.08) * W2, hz - 0.03 * H2, bx + (0.08 + k * 0.08) * W2, hz + 0.03 * H2],
                        fill=(190, 225, 245), outline=OUTLINE, width=2)
        for wx in (0.08, 0.34):
            d.ellipse([bx + wx * W2 - 30, hz + 0.09 * H2, bx + wx * W2 + 30, hz + 0.09 * H2 + 60], fill=(35, 35, 40))
        _g(d, W2, hz + 0.13 * H2, H2, (205, 205, 200), (180, 180, 175))
        d.rectangle([0.04 * W2, hz + 0.02 * H2, 0.3 * W2, hz + 0.05 * H2], fill=(60, 120, 200), outline=OUTLINE, width=3)
        for x in (0.05, 0.29):
            d.rectangle([x * W2, hz + 0.05 * H2, x * W2 + 12, hz + 0.25 * H2], fill=(120, 120, 130))
        d.rectangle([0.06 * W2, hz + 0.05 * H2, 0.28 * W2, hz + 0.2 * H2], fill=(200, 230, 250, 110))
    return img.resize((W, H), Image.LANCZOS), has_sky


# =========================================================================== objects
def draw_props(bg_img, props, W, H, floor_frac=0.94):
    """Draw small objects the script mentions near the left/right edges, behind the characters."""
    if not props:
        return bg_img
    layer = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    spots = [(0.07, 0.93), (0.93, 0.93), (0.2, 0.97), (0.8, 0.97)]
    s = 0.17 * H * SS
    for (fx, fy), prop in zip(spots, props):
        x, y = fx * W * SS, fy * H * SS
        _prop(d, prop, x, y, s)
    out = bg_img.convert("RGBA")
    out.alpha_composite(layer.resize((W, H), Image.LANCZOS))
    return out.convert("RGB")


def _prop(d, kind, x, y, s):
    ow = max(2, int(s * 0.03))
    if kind == "dog":
        d.ellipse([x - 0.5 * s, y - 0.55 * s, x + 0.4 * s, y - 0.15 * s], fill=(200, 140, 80), outline=OUTLINE, width=ow)
        for lx in (-0.35, -0.15, 0.1, 0.28):
            d.rectangle([x + lx * s, y - 0.25 * s, x + (lx + 0.09) * s, y], fill=(200, 140, 80), outline=OUTLINE, width=ow)
        d.ellipse([x + 0.25 * s, y - 0.85 * s, x + 0.65 * s, y - 0.45 * s], fill=(200, 140, 80), outline=OUTLINE, width=ow)
        d.ellipse([x + 0.27 * s, y - 0.8 * s, x + 0.38 * s, y - 0.5 * s], fill=(140, 90, 50))
        d.ellipse([x + 0.5 * s, y - 0.72 * s, x + 0.56 * s, y - 0.66 * s], fill=OUTLINE)
        d.ellipse([x + 0.6 * s, y - 0.62 * s, x + 0.68 * s, y - 0.55 * s], fill=OUTLINE)
        d.line([(x - 0.48 * s, y - 0.45 * s), (x - 0.7 * s, y - 0.7 * s)], fill=OUTLINE, width=ow * 2)
    elif kind == "cat":
        d.ellipse([x - 0.35 * s, y - 0.45 * s, x + 0.25 * s, y], fill=(240, 160, 70), outline=OUTLINE, width=ow)
        d.ellipse([x + 0.05 * s, y - 0.75 * s, x + 0.4 * s, y - 0.4 * s], fill=(240, 160, 70), outline=OUTLINE, width=ow)
        for ex in (0.08, 0.28):
            d.polygon([(x + ex * s, y - 0.68 * s), (x + (ex + 0.06) * s, y - 0.86 * s), (x + (ex + 0.12) * s, y - 0.66 * s)],
                      fill=(240, 160, 70), outline=OUTLINE)
        for ex in (0.15, 0.29):
            d.ellipse([x + ex * s, y - 0.62 * s, x + (ex + 0.05) * s, y - 0.56 * s], fill=OUTLINE)
        d.arc([x - 0.6 * s, y - 0.5 * s, x - 0.2 * s, y], 90, 270, fill=OUTLINE, width=ow * 2)
    elif kind == "car":
        w, h = 1.8 * s, 0.55 * s
        x0 = x - w / 2
        d.rounded_rectangle([x0, y - h * 0.65, x0 + w, y - 0.08 * s], radius=int(h * 0.25), fill=(60, 120, 220),
                            outline=OUTLINE, width=ow)
        d.rounded_rectangle([x0 + w * 0.2, y - h * 1.15, x0 + w * 0.75, y - h * 0.55], radius=int(h * 0.3),
                            fill=(60, 120, 220), outline=OUTLINE, width=ow)
        d.rectangle([x0 + w * 0.27, y - h * 1.0, x0 + w * 0.68, y - h * 0.65], fill=(190, 225, 245))
        for wx in (0.22, 0.78):
            r = h * 0.28
            d.ellipse([x0 + w * wx - r, y - 0.08 * s - r, x0 + w * wx + r, y - 0.08 * s + r], fill=(35, 35, 40))
    elif kind == "bicycle":
        r = 0.32 * s
        for cx in (x - 0.42 * s, x + 0.42 * s):
            d.ellipse([cx - r, y - 2 * r, cx + r, y], outline=OUTLINE, width=ow * 2)
        d.line([(x - 0.42 * s, y - r), (x, y - r), (x + 0.2 * s, y - 2.1 * r), (x - 0.2 * s, y - 2.1 * r), (x - 0.42 * s, y - r)],
               fill=(220, 60, 60), width=ow * 2)
        d.line([(x + 0.42 * s, y - r), (x + 0.28 * s, y - 2.5 * r)], fill=(220, 60, 60), width=ow * 2)
    elif kind == "ball":
        r = 0.18 * s
        d.ellipse([x - r, y - 2 * r, x + r, y], fill=(240, 60, 60), outline=OUTLINE, width=ow)
        d.arc([x - r * 0.6, y - 2 * r, x + r * 0.6, y], 270, 90, fill=(255, 255, 255), width=ow)
    elif kind == "bench":
        d.rectangle([x - 0.7 * s, y - 0.45 * s, x + 0.7 * s, y - 0.35 * s], fill=(150, 100, 60), outline=OUTLINE, width=ow)
        d.rectangle([x - 0.7 * s, y - 0.75 * s, x + 0.7 * s, y - 0.62 * s], fill=(150, 100, 60), outline=OUTLINE, width=ow)
        for lx in (-0.6, 0.55):
            d.rectangle([x + lx * s, y - 0.75 * s, x + (lx + 0.06) * s, y], fill=(90, 60, 40))
    elif kind == "tree":
        _tree(d, x, y, 1.6 * s)
    elif kind == "flowers":
        d.polygon([(x - 0.2 * s, y - 0.35 * s), (x + 0.2 * s, y - 0.35 * s), (x + 0.14 * s, y), (x - 0.14 * s, y)],
                  fill=(190, 100, 60), outline=OUTLINE)
        for fx, fy, c in ((-0.12, -0.6, (255, 90, 120)), (0.1, -0.7, (255, 210, 60)), (0, -0.85, (180, 110, 240))):
            d.line([(x, y - 0.35 * s), (x + fx * s, y + fy * s)], fill=(60, 140, 60), width=ow)
            d.ellipse([x + (fx - 0.08) * s, y + (fy - 0.08) * s, x + (fx + 0.08) * s, y + (fy + 0.08) * s], fill=c,
                      outline=OUTLINE)
    elif kind == "balloon":
        for bx, c in ((-0.15, (240, 70, 90)), (0.12, (70, 150, 240)), (0, (250, 200, 60))):
            cy = y - 1.6 * s - (0.15 * s if bx == 0 else 0)
            d.line([(x, y - 0.2 * s), (x + bx * s, cy + 0.2 * s)], fill=OUTLINE, width=max(1, ow // 2))
            d.ellipse([x + (bx - 0.14) * s, cy - 0.2 * s, x + (bx + 0.14) * s, cy + 0.2 * s], fill=c, outline=OUTLINE)
    elif kind == "kite":
        cx, cy = x, y - 2.4 * s
        d.polygon([(cx, cy - 0.3 * s), (cx + 0.22 * s, cy), (cx, cy + 0.35 * s), (cx - 0.22 * s, cy)], fill=(240, 80, 120),
                  outline=OUTLINE)
        d.line([(cx, cy + 0.35 * s), (cx - 0.3 * s, y)], fill=(80, 80, 80), width=max(1, ow // 2))


# =========================================================================== main entry
def prefetch(scenes, W, H, progress=print, mode="ai"):
    """Fetch all AI backgrounds in a background thread (they are cached), while voices are recorded."""
    def run():
        for sc in scenes:
            try:
                scene_background(sc, W, H, mode, progress)
            except Exception as e:
                progress("  background prefetch: %s" % e)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def scene_background(scene, W, H, mode, progress=print):
    """scene: dict with bg, desc, text. Returns (RGB image, clouds list or None).
    None clouds means: caller should use its own drawing (built-in 8 places)."""
    import cartoon
    props = find_props((scene.get("desc") or "") + " " + (scene.get("text") or ""))
    # Animals represented by persistent stage sprites should never be replaced
    # with a small decorative sticker in the scenery layer.
    represented_animals = set(scene.get("animal_entities") or ())
    props = [prop for prop in props if prop not in represented_animals]
    night = scene["bg"] == "night" or bool(re.search(r"\bnight\b|(?<![ऀ-ॿ])रात(?![ऀ-ॿ])|moonlight|moonlit|\bdark\b|"
                                                       r"spooky|flashlight|torchlight|candle ?light|अँधेरा|अंधेरा",
                                                       (scene.get("desc") or "").lower()))
    style = style_of(mode)
    if style:
        desc = scene.get("desc") or ""
        if re.search(r"[^\x00-\u024F\s\d\W]", desc):      # not English: the AI understands English best
            try:
                import translate
                desc = translate.translate_text(desc, translate.detect_lang(desc), "en")
            except Exception:
                desc = ""
        prompt = ai_prompt(scene["bg"], desc, props, night, style, scene.get("stage_props") or ())
        img = ai_background(prompt, W, H, progress)
        if img is not None:
            img = img.filter(ImageFilter.GaussianBlur(0.6))
            img.info["ai"] = True               # already a 3D picture: no extra shading
            return img, []
    if scene["bg"] in EXTRA_BACKGROUNDS:
        img, has_sky = draw_extra(scene["bg"], W, H)
        clouds = cartoon.make_background("park", W, H)[1] if has_sky else []
    else:
        img, clouds = cartoon.make_background(scene["bg"], W, H)
    return draw_props(img, props, W, H), clouds
