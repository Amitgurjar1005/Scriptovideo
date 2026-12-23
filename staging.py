"""
staging - characters that live *in* the scene instead of standing in a row in front of a picture.

A scene gets a small 2.5D stage:
  * depth: every character and prop has a depth z (0 = front of the stage, 1 = back wall). Further back is
    smaller and higher up (perspective) and is drawn earlier, so nearer things cover it (occlusion).
  * set pieces the characters use, drawn in the same cartoon style and lit like the background:
    bed (pillow, blanket), door, chair, desk, blackboard, sofa, bench.
  * actions from the script, timed with the lines (see understand.py / "stage:" lines):
        sleep / lie   - lies on the bed, head on the pillow, blanket over the body, "Zzz"
        wake          - sits up in bed
        sit / stand   - on a chair, sofa, bench, the bed or at a desk
        enter / exit  - through the door (or from the side when there is none)
        walkto X      - walks to a person or a prop
        bend X        - leans over to someone (to wake them, talk to them, help them)
        run / walk    - runs or walks across the place
        write         - writes on the blackboard (chalk lines appear)
        hold X        - holds a cup, book, phone, ball, bag, flower, pillow, glass, letter, plate, umbrella
        plant / water - bends to a soil patch; a seedling grows after planting and watering
Nothing here knows any story: it only follows the actions in the script.
"""
import math
from bisect import bisect_right

from PIL import Image, ImageDraw, ImageFilter

OUTLINE = (45, 38, 45)
SS = 2
HORIZON = 0.68           # where the floor meets the back wall (fraction of the height) for depth
PROP_WORDS = ("bed", "door", "chair", "desk", "board", "sofa", "bench", "plant")
HOLDABLE = ("cup", "book", "phone", "ball", "bag", "flower", "pillow", "glass", "letter", "plate", "umbrella")
# drawn (non-AI) backgrounds that already show one of the set pieces: put ours exactly over it, so there is
# one board / sofa / bench (x and width as a fraction of the width, z = depth)
ANCHORS = {
    ("classroom", "board"): dict(x=0.50, w=0.645, top=0.10, h=0.35),
    ("home", "sofa"): dict(x=0.75, z=0.86, w=0.41, color=(92, 128, 196)),
    ("park", "bench"): dict(x=0.59, z=0.80, w=0.20),
}
WALK_SPEED = 0.30        # screen widths per second
RUN_SPEED = 0.62


def _ease(x):
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return x * x * (3 - 2 * x)


def scale_at(z):
    return 1.0 - 0.42 * z


def centripetal_catmull_rom(p0, p1, p2, p3, u, alpha=0.5):
    """Evaluate one non-uniform Catmull-Rom segment (centripetal knots by default)."""
    u = max(0.0, min(1.0, float(u)))

    def interval(a, b):
        return max(1e-4, math.hypot(b[0] - a[0], (b[1] - a[1]) * 0.35) ** alpha)

    t0 = 0.0
    t1 = t0 + interval(p0, p1)
    t2 = t1 + interval(p1, p2)
    t3 = t2 + interval(p2, p3)
    t = t1 + (t2 - t1) * u

    def add(a, b, wa, wb):
        return tuple(wa * a[i] + wb * b[i] for i in range(2))

    a1 = add(p0, p1, (t1 - t) / (t1 - t0), (t - t0) / (t1 - t0))
    a2 = add(p1, p2, (t2 - t) / (t2 - t1), (t - t1) / (t2 - t1))
    a3 = add(p2, p3, (t3 - t) / (t3 - t2), (t - t2) / (t3 - t2))
    b1 = add(a1, a2, (t2 - t) / (t2 - t0), (t - t0) / (t2 - t0))
    b2 = add(a2, a3, (t3 - t) / (t3 - t1), (t - t1) / (t3 - t1))
    return add(b1, b2, (t2 - t) / (t2 - t1), (t - t1) / (t2 - t1))


def centripetal_arc_table(p0, p1, p2, p3, samples=32):
    """Sample cumulative distance for an approximately constant-speed spline traversal."""
    us = [i / float(max(2, samples)) for i in range(max(2, samples) + 1)]
    points = [centripetal_catmull_rom(p0, p1, p2, p3, u) for u in us]
    distances = [0.0]
    for a, b in zip(points, points[1:]):
        distances.append(distances[-1] + math.hypot(b[0] - a[0], (b[1] - a[1]) * 0.35))
    return us, distances


def arc_length_parameter(table, fraction):
    """Map linear time fraction to spline parameter using its cumulative-distance table."""
    us, distances = table
    fraction = max(0.0, min(1.0, float(fraction)))
    total = distances[-1]
    if total <= 1e-9:
        return fraction
    target = total * fraction
    hi = min(len(distances) - 1, bisect_right(distances, target))
    lo = max(0, hi - 1)
    span = distances[hi] - distances[lo]
    mix = 0.0 if span <= 1e-9 else (target - distances[lo]) / span
    return us[lo] + (us[hi] - us[lo]) * mix


# =========================================================================== props
class Prop:
    def __init__(self, kind, x, z, size, stage):
        self.kind, self.x, self.z, self.size, self.stage = kind, x, z, size, stage
        self.anchor = None                 # fixed place/size over the background's own furniture
        self.user = None                 # who sleeps / sits / writes here
        self.open_t = []                 # door: times it opens
        self.write = []                  # board: (t0, t1) writing
        self.planted_at = None
        self.watered_at = []
        self._cache = {}

    # geometry in screen pixels --------------------------------------------
    @property
    def feet(self):
        return self.stage.feet_y(self.z)

    @property
    def s(self):
        return scale_at(self.z)

    def ref(self):
        return self.stage.H * 0.60 * self.s * self.size

    def seat_y(self):
        """Hip height of someone sitting here."""
        r = self.ref()
        if self.anchor and self.kind in ("sofa", "bench"):
            r = r * self.stage.W * self.anchor["w"] / (r * (0.95 if self.kind == "sofa" else 0.85))
        if self.kind == "bed":
            return self.feet - r * 0.30
        if self.kind in ("sofa", "bench"):
            return self.feet - r * 0.26
        return self.feet - r * 0.27                     # chair (desk sitters use their chair)

    def bed_box(self):
        r = self.ref()
        L = r * 1.12
        return self.x - L / 2, self.x + L / 2, self.feet - r * 0.30    # left, right, mattress top

    def spot(self, who_w=0):
        """Where a person stands to use this prop: (x, z)."""
        W = self.stage.W
        if self.kind == "door":
            return self.x, self.z
        if self.kind == "plant":
            return self.x, self.z
        if self.kind == "board":
            half = W * self.anchor["w"] / 2 if self.anchor else self.ref() * 0.58
            return min(W * 0.92, self.x + half * 0.55), min(0.95, self.z - 0.14)
        if self.kind == "bed":
            l, r, _ = self.bed_box()
            return l + (r - l) * 0.12, self.z + 0.10                  # behind the bed, near the pillow
        return self.x, self.z

    # drawing ----------------------------------------------------------------
    def layers(self, t):
        """[(depth, image, x, y)] - back parts sort just behind the user, front parts just in front."""
        if self.kind == "plant":
            return self._plant(t)
        if self.kind == "bed":
            return self._bed()
        if self.kind == "door":
            return self._door(t)
        if self.kind == "chair":
            return self._chair()
        if self.kind == "desk":
            return self._desk()
        if self.kind == "board":
            return self._board(t)
        if self.kind in ("sofa", "bench"):
            return self._sofa()
        return []

    def _plant(self, t):
        """Small offline soil/seedling prop that grows after script plant and water actions."""
        if self.planted_at is None or t < self.planted_at:
            return []
        r = max(12.0, self.stage.H * 0.075 * self.s * self.size)
        elapsed = max(0.0, t - self.planted_at)
        waters = [wt for wt in self.watered_at if wt <= t]
        time_part = min(0.72, elapsed / max(8.0, (self.stage.end - self.planted_at) * 0.85) * 0.72)
        growth = min(1.0, 0.16 + time_part + min(0.30, len(waters) * 0.14))
        wet = bool(waters and t - waters[-1] < 1.3)
        key = ("plant", round(growth * 20), wet, int(t * 7) % 5 if wet else 0)
        if key not in self._cache:
            w, h = r * 1.8, r * 1.35
            img, d = self._canvas(w + 4, h + 4)
            cx, floor = w / 2 + 2, h - r * 0.18
            # soil clump and a little seed mound
            d.ellipse([(cx - r * 0.70) * SS, (floor - r * 0.25) * SS,
                       (cx + r * 0.70) * SS, (floor + r * 0.12) * SS],
                      fill=(112, 73, 48), outline=(71, 51, 39), width=max(1, int(r * 0.035 * SS)))
            d.ellipse([(cx - r * 0.20) * SS, (floor - r * 0.23) * SS,
                       (cx + r * 0.20) * SS, (floor - r * 0.02) * SS], fill=(161, 111, 70))
            stem_h = r * (0.10 + 0.78 * growth)
            stem_x, stem_y = cx, floor - r * 0.10
            tip_y = stem_y - stem_h
            d.line([(stem_x * SS, stem_y * SS), ((stem_x + r * 0.04) * SS, tip_y * SS)],
                   fill=(48, 117, 57), width=max(2, int(r * 0.075 * SS)))
            for frac, side in ((0.48, -1), (0.72, 1)):
                if growth > frac * 0.60:
                    ly = stem_y - stem_h * frac
                    leaf = [(stem_x * SS, ly * SS), ((stem_x + side * r * 0.46) * SS, (ly - r * 0.13) * SS),
                            ((stem_x + side * r * 0.12) * SS, (ly - r * 0.32) * SS)]
                    d.polygon(leaf, fill=(75, 165, 70), outline=(38, 104, 48))
                    d.line([leaf[0], leaf[2]], fill=(44, 126, 57), width=max(1, int(r * 0.025 * SS)))
            if growth > 0.82:
                fx, fy = stem_x + r * 0.04, tip_y - r * 0.10
                for a in range(0, 360, 72):
                    rr = math.radians(a)
                    ex, ey = (fx + math.cos(rr) * r * 0.13) * SS, (fy + math.sin(rr) * r * 0.13) * SS
                    d.ellipse([ex - r * 0.07 * SS, ey - r * 0.07 * SS, ex + r * 0.07 * SS, ey + r * 0.07 * SS],
                              fill=(245, 142, 176), outline=(165, 70, 104))
                d.ellipse([(fx - r * 0.06) * SS, (fy - r * 0.06) * SS,
                           (fx + r * 0.06) * SS, (fy + r * 0.06) * SS], fill=(250, 208, 60))
            if wet:
                phase = (int(t * 7) % 5) * 0.12
                for i in range(3):
                    dx = (i - 1) * r * 0.18
                    yy = tip_y + r * (0.20 + phase + i * 0.10)
                    d.ellipse([(cx + dx - r * 0.035) * SS, yy * SS,
                               (cx + dx + r * 0.035) * SS, (yy + r * 0.09) * SS], fill=(95, 190, 245))
            self._cache[key] = self._finish(self._small(img))
        img = self._cache[key]
        return [(self.z - 0.01, img, int(self.x - img.width / 2), int(self.feet - img.height))]

    def _finish(self, img):
        try:
            import cartoon
            if cartoon.LOOK3D:
                import effects
                img = effects.toon3d(img)
        except Exception:
            pass
        return img

    def _canvas(self, w, h):
        img = Image.new("RGBA", (int(w * SS) + 4, int(h * SS) + 4), (0, 0, 0, 0))
        return img, ImageDraw.Draw(img, "RGBA")

    def _small(self, img):
        return img.resize((max(1, img.width // SS), max(1, img.height // SS)), Image.LANCZOS)

    def _bed(self):
        if "bed" not in self._cache:
            r = self.ref()
            l, rr, top = self.bed_box()
            L = rr - l
            ow = max(2, int(r * 0.012 * SS))
            wood, wood_d = (176, 112, 70), (140, 84, 52)
            sheet, pillow = (246, 244, 236), (255, 255, 255)
            blanket = self.stage.blanket_color
            hb_h = r * 0.62                                  # headboard height above the floor
            # back layer: headboard, footboard, frame, mattress, pillow
            W_, H_ = L + r * 0.1, hb_h + 4
            img, d = self._canvas(W_, H_)
            ox, base = r * 0.05, hb_h                       # local origin: bed left edge, floor

            def R(x0, y0, x1, y1, fill, rad=0.0):
                d.rounded_rectangle([(ox + x0) * SS, (base - y1) * SS, (ox + x1) * SS, (base - y0) * SS],
                                    radius=int(rad * SS), fill=fill, outline=OUTLINE, width=ow)
            R(-r * 0.03, 0, r * 0.06, hb_h, wood, r * 0.03)                          # headboard post
            R(-r * 0.03, r * 0.28, r * 0.06, hb_h * 0.97, wood_d, r * 0.05)          # headboard panel
            R(L - r * 0.05, 0, L + r * 0.03, r * 0.44, wood, r * 0.03)               # footboard
            R(0, r * 0.06, L, r * 0.20, wood, r * 0.02)                               # frame
            R(r * 0.02, r * 0.18, L - r * 0.03, r * 0.31, sheet, r * 0.05)           # mattress
            R(r * 0.07, r * 0.27, r * 0.33, r * 0.40, pillow, r * 0.07)              # pillow
            back = self._finish(self._small(img))
            # front layer: blanket + frame front: hides the legs / body of the one in bed
            img2, d2 = self._canvas(W_, r * 0.34 + 4)
            base2 = r * 0.34
            k = r * 0.30                                      # blanket starts here (chest of a sleeper)

            def R2(x0, y0, x1, y1, fill, rad=0.0):
                d2.rounded_rectangle([(ox + x0) * SS, (base2 - y1) * SS, (ox + x1) * SS, (base2 - y0) * SS],
                                     radius=int(rad * SS), fill=fill, outline=OUTLINE, width=ow)
            R2(0, r * 0.03, L, r * 0.16, wood, r * 0.02)                              # front rail
            R2(k, r * 0.10, L - r * 0.01, r * 0.335, blanket, r * 0.06)              # blanket
            fold = tuple(min(255, v + 35) for v in blanket)
            R2(k, r * 0.27, k + r * 0.13, r * 0.335, fold, r * 0.05)                 # folded edge
            for i in range(1, 4):                                                     # a few soft creases
                x = k + (L - k) * i / 4.0
                d2.line([((ox + x) * SS, (base2 - r * 0.30) * SS), ((ox + x - r * 0.03) * SS,
                                                                     (base2 - r * 0.14) * SS)],
                        fill=tuple(max(0, v - 30) for v in blanket), width=max(1, ow // 2))
            R2(L - r * 0.05, 0, L + r * 0.03, r * 0.24, wood, r * 0.03)               # foot post in front
            front = self._finish(self._small(img2))
            self._cache["bed"] = (back, front, l - r * 0.05, top)
        back, front, x0, top = self._cache["bed"]
        r = self.ref()
        yb = int(self.feet - back.height)
        yf = int(self.feet - front.height)
        return [(self.z + 0.02, back, int(x0), yb), (self.z - 0.02, front, int(x0), yf)]

    def _door(self, t):
        r = self.ref()
        w, h = r * 0.48, r * 1.22
        # how open the door is: opens over 0.4 s at each open time, closes 1.6 s later
        op = 0.0
        for t0 in self.open_t:
            if t0 - 0.05 <= t <= t0 + 2.4:
                op = max(op, min(1.0, (t - t0 + 0.05) / 0.4, max(0.0, (t0 + 2.4 - t) / 0.5)))
        key = ("door", round(op, 1))
        if key not in self._cache:
            img, d = self._canvas(w + r * 0.1, h + 4)
            ow = max(2, int(r * 0.012 * SS))
            m = r * 0.05
            frame = (150, 100, 65)
            d.rectangle([0, 0, (w + m * 2) * SS, h * SS], fill=frame, outline=OUTLINE, width=ow)
            d.rectangle([m * SS, m * SS, (w + m) * SS, h * SS], fill=(40, 34, 40))          # dark inside
            d.rectangle([m * SS, (h - r * 0.25) * SS, (w + m) * SS, h * SS], fill=(60, 52, 58))
            pw = w * max(0.12, math.cos(op * math.pi * 0.42))                               # panel swings
            panel = (205, 150, 95)
            d.rectangle([m * SS, m * SS, (m + pw) * SS, h * SS], fill=panel, outline=OUTLINE, width=ow)
            if pw > w * 0.4:
                for y0, y1 in ((0.10, 0.45), (0.55, 0.92)):
                    d.rectangle([(m + pw * 0.15) * SS, (h * y0) * SS, (m + pw * 0.85) * SS, (h * y1) * SS],
                                outline=(150, 100, 65), width=ow)
                d.ellipse([(m + pw * 0.82) * SS, (h * 0.5) * SS, (m + pw * 0.92) * SS, (h * 0.55) * SS],
                          fill=(240, 200, 70), outline=OUTLINE)
            self._cache[key] = self._finish(self._small(img))
        img = self._cache[key]
        return [(self.z + 0.03, img, int(self.x - img.width / 2), int(self.feet - img.height))]

    def doorway(self):
        """Inside of the doorway (for someone coming through it): x0, x1, top, bottom in pixels."""
        r = self.ref()
        w, h = r * 0.48, r * 1.22
        x0 = self.x - (w + r * 0.1) / 2 + r * 0.05
        return x0, x0 + w, self.feet - h + r * 0.05, self.feet

    def _chair(self):
        if "chair" not in self._cache:
            r = self.ref()
            sh = r * 0.27                                     # seat height
            w = r * 0.36
            img, d = self._canvas(w + 4, r * 0.62 + 4)
            ow = max(2, int(r * 0.012 * SS))
            H_ = r * 0.62
            col, dark = self.stage.chair_color, tuple(max(0, v - 40) for v in self.stage.chair_color)
            d.rounded_rectangle([w * 0.08 * SS, 0, w * 0.92 * SS, (H_ - sh - r * 0.02) * SS], radius=int(r * 0.04 * SS),
                                fill=col, outline=OUTLINE, width=ow)                           # back rest
            for x in (0.1, 0.84):
                d.rectangle([w * x * SS, (H_ - sh) * SS, w * (x + 0.06) * SS, H_ * SS], fill=dark, outline=OUTLINE,
                            width=ow)                                                           # legs
            d.rounded_rectangle([0, (H_ - sh - r * 0.03) * SS, w * SS, (H_ - sh + r * 0.03) * SS],
                                radius=int(r * 0.02 * SS), fill=col, outline=OUTLINE, width=ow)  # seat
            self._cache["chair"] = self._finish(self._small(img))
        img = self._cache["chair"]
        return [(self.z + 0.02, img, int(self.x - img.width / 2), int(self.feet - img.height))]

    def _desk(self):
        if "desk" not in self._cache:
            r = self.ref()
            w, h = r * 0.62, r * 0.42
            img, d = self._canvas(w + 4, h + 4)
            ow = max(2, int(r * 0.012 * SS))
            top, side = (196, 140, 90), (165, 112, 70)
            d.rectangle([w * 0.06 * SS, r * 0.04 * SS, w * 0.94 * SS, h * SS], fill=side, outline=OUTLINE, width=ow)
            d.rounded_rectangle([0, 0, w * SS, r * 0.07 * SS], radius=int(r * 0.02 * SS), fill=top, outline=OUTLINE,
                                width=ow)
            d.rectangle([w * 0.25 * SS, r * 0.12 * SS, w * 0.75 * SS, r * 0.2 * SS], outline=OUTLINE, width=ow)
            # a book and a pencil on the desk
            d.rectangle([w * 0.62 * SS, -r * 0.0, w * 0.85 * SS, r * 0.02 * SS], fill=(70, 120, 200))
            self._cache["desk"] = self._finish(self._small(img))
        img = self._cache["desk"]
        return [(self.z - 0.05, img, int(self.x - img.width / 2), int(self.feet - img.height))]

    def _board(self, t):
        r = self.ref()
        w, h = r * 1.15, r * 0.62
        if self.anchor:
            w, h = self.stage.W * self.anchor["w"], self.stage.H * self.anchor["h"]
            r = h / 0.62
        # chalk written so far (0..1)
        done = 0.0
        for t0, t1 in self.write:
            if t >= t0:
                done += min(1.0, (t - t0) / max(0.5, t1 - t0))
        done = min(1.0, done / max(1, len(self.write)) * len(self.write)) if self.write else 0.0
        key = ("board", round(done, 2))
        if key not in self._cache:
            img, d = self._canvas(w + 4, h + 4)
            ow = max(2, int(r * 0.014 * SS))
            d.rectangle([0, 0, w * SS, h * SS], fill=(150, 100, 60), outline=OUTLINE, width=ow)
            m = r * 0.04
            d.rectangle([m * SS, m * SS, (w - m) * SS, (h - m * 1.6) * SS], fill=(44, 96, 72))
            d.rectangle([m * SS, (h - m * 1.4) * SS, (w - m) * SS, (h - m * 0.6) * SS], fill=(120, 80, 50))
            # chalk lines: wavy "handwriting", revealed left to right, line by line
            rows = 3
            total = done * rows
            for i in range(rows):
                frac = max(0.0, min(1.0, total - i))
                if frac <= 0:
                    break
                y = (m + (h - m * 3) * (i + 0.7) / rows)
                x0, x1 = m * 2.2, m * 2.2 + (w - m * 4.4) * frac * (0.95 - 0.18 * (i % 2))
                pts = []
                x = x0
                while x < x1:
                    pts.append((x * SS, (y + math.sin(x * 0.35) * r * 0.012) * SS))
                    x += r * 0.01
                if len(pts) > 1:
                    d.line(pts, fill=(240, 240, 230), width=max(1, int(r * 0.008 * SS)))
            self._cache[key] = self._finish(self._small(img))
        img = self._cache[key]
        y = self.stage.H * self.anchor["top"] if self.anchor else self.feet - r * 1.25
        return [(self.z + 0.05, img, int(self.x - img.width / 2), int(y))]

    def _sofa(self):
        if "sofa" not in self._cache:
            r = self.ref()
            bench = self.kind == "bench"
            w, h = r * (0.95 if not bench else 0.85), r * 0.55
            if self.anchor:
                k = self.stage.W * self.anchor["w"] / w
                w, h, r = w * k, h * k, r * k
            img, d = self._canvas(w + 4, h + 4)
            ow = max(2, int(r * 0.012 * SS))
            col = self.stage.sofa_color if not bench else (150, 100, 60)
            if self.anchor and self.anchor.get("color"):
                col = self.anchor["color"]
            dark = tuple(max(0, v - 40) for v in col)
            seat = r * 0.26
            if bench:
                d.rectangle([0, (h - seat - r * 0.04) * SS, w * SS, (h - seat + r * 0.03) * SS], fill=col,
                            outline=OUTLINE, width=ow)
                d.rectangle([0, (h - r * 0.5) * SS, w * SS, (h - r * 0.42) * SS], fill=col, outline=OUTLINE, width=ow)
                for x in (0.06, 0.9):
                    d.rectangle([w * x * SS, (h - seat) * SS, w * (x + 0.04) * SS, h * SS], fill=dark,
                                outline=OUTLINE, width=ow)
            else:
                d.rounded_rectangle([0, 0, w * SS, (h - seat * 0.6) * SS], radius=int(r * 0.08 * SS), fill=col,
                                    outline=OUTLINE, width=ow)
                d.rounded_rectangle([0, (h - seat - r * 0.05) * SS, w * SS, (h - r * 0.05) * SS],
                                    radius=int(r * 0.05 * SS), fill=tuple(min(255, v + 18) for v in col),
                                    outline=OUTLINE, width=ow)
                for x in (0, w - r * 0.12):
                    d.rounded_rectangle([x * SS, (h - seat - r * 0.16) * SS, (x + r * 0.12) * SS, (h - r * 0.04) * SS],
                                        radius=int(r * 0.05 * SS), fill=col, outline=OUTLINE, width=ow)
            self._cache["sofa"] = self._finish(self._small(img))
        img = self._cache["sofa"]
        return [(self.z + 0.02, img, int(self.x - img.width / 2), int(self.feet - img.height))]


# =========================================================================== the stage
class SceneStage:
    """Everything that moves in one scene: tracks for each character and the props."""

    def __init__(self, W, H, floor_y, base, events, scene_start, scene_end, indoor=True, chars=None, bg=None):
        self.bg = bg                         # name of a drawn background (None for AI pictures)
        self.W, self.H, self.floor = W, H, floor_y
        self.base = base                     # name -> {"x", "h", "side"} from the normal layout
        self.start, self.end = scene_start, scene_end
        self.indoor = indoor
        self.chars = chars or {}
        self.props = {}
        self.blanket_color = (90, 140, 220)
        self.chair_color = (70, 150, 200)
        self.sofa_color = (200, 90, 90)
        self.tracks = {}                     # name -> list of keyframes
        self.curve_cache = {}                # movement segment -> arc-length lookup table
        self.hold = {}                       # name -> [(t, item)]
        self.transfers = []
        self.zzz = {}                        # name -> [(t0, t1)] sleeping
        self._build(events)

    # perspective ------------------------------------------------------------
    def feet_y(self, z):
        return self.floor - z * (self.floor - self.H * HORIZON)

    # planning ---------------------------------------------------------------
    def _need_props(self, events):
        need = []
        for e in events:
            act, tg = e["act"], e.get("target") or ""
            if act in ("sleep", "lie", "wake") or tg == "bed":
                need.append("bed")
            if act in ("enter", "exit") and (tg == "door" or (not tg and self.indoor)):
                need.append("door")
            if act == "sit":
                need.append(tg if tg in ("chair", "sofa", "bench", "bed", "desk") else
                            ("chair" if self.indoor else "bench"))
            if act == "write" or tg == "board":
                need.append("board")
            if act in ("plant", "water"):
                need.append("plant")
            if tg in ("chair", "desk", "sofa", "bench", "door"):
                need.append(tg)
        if "desk" in need:
            need.append("chair")
        return list(dict.fromkeys(need))

    def _place_props(self, need, events):
        W = self.W
        sizes = {}
        for e in events:                     # props fit the one who uses them (a kid's bed is smaller)
            c = self.chars.get(e["who"])
            if c is not None:
                k = 0.78 if c.get("kid") else 1.0
                for p in ("bed", "chair", "desk", "sofa", "bench"):
                    if (e.get("target") == p or (p == "bed" and e["act"] in ("sleep", "lie", "wake"))
                            or (p == "chair" and e["act"] == "sit" and not e.get("target"))):
                        sizes.setdefault(p, k)
        if "bed" in need:
            self.props["bed"] = Prop("bed", W * 0.34, 0.30, sizes.get("bed", 1.0), self)
        if "board" in need:
            self.props["board"] = Prop("board", W * 0.24, 0.92, 1.0, self)
        if "plant" in need:
            self.props["plant"] = Prop("plant", W * 0.50, 0.16, 1.0, self)
        if "door" in need:
            self.props["door"] = Prop("door", W * 0.86, 0.80, 1.0, self)
        if "sofa" in need:
            self.props["sofa"] = Prop("sofa", W * (0.66 if "bed" in need else 0.40), 0.36, 1.0, self)
        if "bench" in need:
            self.props["bench"] = Prop("bench", W * 0.40, 0.30, 1.0, self)
        if "chair" in need:
            cx = W * (0.62 if ("bed" in need or "sofa" in need) else 0.42)
            self.props["chair"] = Prop("chair", cx, 0.26, sizes.get("chair", 1.0), self)
        if "desk" in need:
            ch = self.props["chair"]
            self.props["desk"] = Prop("desk", ch.x, ch.z - 0.04, ch.size, self)
        for kind, p in self.props.items():
            a = ANCHORS.get((self.bg, kind))
            if a:
                p.anchor = a
                p.x = W * a["x"]
                p.z = a.get("z", p.z)
        if "chair" in self.props and "sofa" in self.props and abs(self.props["chair"].x - self.props["sofa"].x) < W * 0.2:
            self.props["chair"].x = W * 0.40
        door = self.props.get("door")
        if door:                              # the door goes where nothing else stands against the wall
            def clash(x):
                for k, p in self.props.items():
                    if k == "door":
                        continue
                    half = (W * p.anchor["w"] / 2) if p.anchor and "w" in p.anchor else p.ref() * 0.6
                    if abs(p.x - x) < half + door.ref() * 0.3:
                        return True
                return False
            for x in (0.86, 0.12, 0.70, 0.28):
                if not clash(W * x):
                    door.x = W * x
                    break

    def _free_spots(self, names):
        """Standing places for people without a prop: spread over the space the props leave free."""
        W = self.W
        blocked = []
        for p in self.props.values():
            if p.kind == "bed":
                l, r, _ = p.bed_box()
                blocked.append((l - W * 0.03, r + W * 0.03))
            elif p.kind in ("chair", "desk", "sofa", "bench"):
                half = p.ref() * 0.35
                blocked.append((p.x - half, p.x + half))
            elif p.kind == "plant":
                blocked.append((p.x - W * 0.08, p.x + W * 0.08))
        xs = [W * (0.07 + 0.86 * i / 60.0) for i in range(61)]
        free = [x for x in xs if not any(a <= x <= b for a, b in blocked)] or xs
        out = {}
        n = len(names)
        for i, nm in enumerate(names):
            out[nm] = free[int((i + 0.5) * len(free) / max(1, n))]
        return out

    def _build(self, events):
        events = sorted(events, key=lambda e: e["t"])
        self._place_props(self._need_props(events), events)
        names = list(self.base)
        for e in events:
            if e["who"] not in names and e["who"] in self.chars:
                names.append(e["who"])
        users = {}
        for e in events:                      # who uses the bed / board / sofa ...
            if e["act"] in ("sleep", "lie", "wake") and "bed" in self.props:
                users.setdefault("bed", e["who"])
            if e["act"] == "write" and "board" in self.props:
                users.setdefault("board", e["who"])
        free_names = [n for n in names if n not in users.values()]
        spots = self._free_spots(free_names)
        by = {}
        for e in events:
            by.setdefault(e["who"], []).append(e)
        # someone woken by another person wakes when that person has reached them: plan the wakers first
        self.bend_at = {}
        wakers = [e["who"] for e in events if e["act"] == "bend"]
        names = sorted(names, key=lambda n: 0 if n in wakers else 1)
        for nm in names:
            evs = by.get(nm, [])
            base = self.base.get(nm, {})
            home = (spots.get(nm, base.get("x", self.W / 2)), base.get("z", 0.0))
            self.tracks[nm] = self._track(nm, evs, home)
        ownership = [(t, 0, who, item) for who, track in self.hold.items() for t, item in track]
        ownership += [(t, 1, who, recipient) for t, who, recipient in self.transfers]
        self.hold = {}
        current = {}
        resolved = []
        for t, kind, who, value in sorted(ownership, key=lambda event: (event[0], event[1])):
            if kind == 0:
                if value in self.chars and self.chars[value].get("animal"):
                    for owner, item in list(current.items()):
                        if owner != who and item == value:
                            current[owner] = None
                            self.hold.setdefault(owner, []).append((t, None))
                current[who] = value
                self.hold.setdefault(who, []).append((t, value))
            elif who != value and current.get(who) and not current.get(value):
                item = current[who]
                current[who], current[value] = None, item
                self.hold.setdefault(who, []).append((t, None))
                self.hold.setdefault(value, []).append((t, item))
                resolved.append((t, who, value))
        self.transfers = resolved

    def _dur_to(self, a, b, speed):
        dx = abs(a[0] - b[0]) + abs(a[1] - b[1]) * self.W * 0.35
        return max(0.6, dx / (self.W * speed))

    def _target_spot(self, who, target, pos_now, t):
        """Where `who` goes for `target` (a prop or a person)."""
        if target in self.props:
            p = self.props[target]
            if target in ("chair", "sofa", "bench") or target == "desk":
                pp = self.props.get("chair") if target == "desk" else p
                return (pp.x, pp.z)
            return p.spot()
        if target in self.tracks or target in self.base:
            other = self.position(target, t) if target in self.tracks else (
                self.base[target]["x"], self.base[target].get("z", 0.0))
            ox, oz = other[0], other[1]
            if self._pose_at(target, t) in ("lie", "situp", "sit_bed") and "bed" in self.props:
                return self.props["bed"].spot()
            side = 1 if pos_now[0] > ox else -1
            return (min(self.W * 0.93, max(self.W * 0.07, ox + side * self.W * 0.13)), max(0.0, oz))
        return None

    def _track(self, nm, evs, home):
        """Keyframes: dict(t, dur, pose, x0, z0, x1, z1, ...) - each holds until the next one."""
        kf = []
        bed = self.props.get("bed")
        first = evs[0] if evs else None
        t0 = self.start
        if first and first["act"] in ("sleep", "lie") and first["t"] - self.start < 8 and bed:
            kf.append(dict(t=t0, dur=0, pose="lie", x0=0, z0=bed.z, x1=0, z1=bed.z, prop="bed"))
            evs = evs[1:]
        elif first and first["act"] == "sit" and first["t"] - self.start < 8:
            prop = first.get("target") if first.get("target") in self.props else next(
                (k for k in ("chair", "sofa", "bench") if k in self.props), None)
            if prop == "desk":
                prop = "chair"
            if prop == "bed" and bed:
                kf.append(dict(t=t0, dur=0, pose="sit_bed", x0=0, z0=bed.z, x1=0, z1=bed.z, prop="bed"))
                evs = evs[1:]
            elif prop:
                p = self.props[prop]
                kf.append(dict(t=t0, dur=0, pose="sit", x0=p.x, z0=p.z - 0.01, x1=p.x, z1=p.z - 0.01, prop=prop))
                evs = evs[1:]
            else:
                kf.append(dict(t=t0, dur=0, pose="stand", x0=home[0], z0=home[1], x1=home[0], z1=home[1]))
        elif first and first["act"] == "enter":
            kf.append(dict(t=t0, dur=0, pose="hidden", x0=home[0], z0=home[1], x1=home[0], z1=home[1]))
        else:
            kf.append(dict(t=t0, dur=0, pose="stand", x0=home[0], z0=home[1], x1=home[0], z1=home[1]))
        self.tracks[nm] = kf
        for e in evs:
            t, act, tg = e["t"], e["act"], e.get("target") or ""
            last = kf[-1]
            # never start before the last movement ended
            t = max(t, last["t"] + last["dur"])
            cur = (last["x1"], last["z1"])
            pose = last["pose"]

            def move(to, speed=WALK_SPEED, kind="walk", at=None):
                tt = at if at is not None else kf[-1]["t"] + kf[-1]["dur"]
                tt = max(tt, t)
                frm = (kf[-1]["x1"], kf[-1]["z1"])
                if abs(frm[0] - to[0]) < 2 and abs(frm[1] - to[1]) < 0.01:
                    return tt
                d = self._dur_to(frm, to, speed)
                kf.append(dict(t=tt, dur=d, pose=kind, x0=frm[0], z0=frm[1], x1=to[0], z1=to[1]))
                return tt + d

            def get_up(at):
                """From lying / sitting to standing next to where they were."""
                lk = kf[-1]
                if lk["pose"] in ("lie", "situp", "sit_bed") and bed:
                    l, r, top = bed.bed_box()
                    sx = r + self.W * 0.06
                    kf.append(dict(t=at, dur=0.6, pose="stand", x0=sx, z0=bed.z - 0.05, x1=sx, z1=bed.z - 0.05))
                    return at + 0.6
                if lk["pose"] == "sit":
                    kf.append(dict(t=at, dur=0.4, pose="stand", x0=lk["x1"], z0=lk["z1"] - 0.02,
                                   x1=lk["x1"], z1=lk["z1"] - 0.02))
                    return at + 0.4
                return at

            if act == "enter":
                door = self.props.get("door")
                if door:
                    door.open_t.append(t)
                    kf.append(dict(t=t, dur=0.45, pose="emerge", x0=door.x, z0=door.z, x1=door.x, z1=door.z))
                    move(home if home[1] < 0.5 else (home[0], 0.0), at=t + 0.45)
                else:
                    edge = -0.1 * self.W if home[0] < self.W / 2 else 1.1 * self.W
                    kf.append(dict(t=t, dur=0, pose="stand", x0=edge, z0=home[1], x1=edge, z1=home[1]))
                    move(home, at=t)
            elif act == "exit":
                at = get_up(t)
                door = self.props.get("door")
                if door:
                    end = move((door.x, door.z), at=at)
                    door.open_t.append(end - 0.2)
                    kf.append(dict(t=end, dur=0.4, pose="vanish", x0=door.x, z0=door.z, x1=door.x, z1=door.z))
                else:
                    edge = -0.12 * self.W if cur[0] < self.W / 2 else 1.12 * self.W
                    end = move((edge, cur[1]), at=at)
                    kf.append(dict(t=end, dur=0, pose="hidden", x0=edge, z0=cur[1], x1=edge, z1=cur[1]))
            elif act in ("sleep", "lie") and bed:
                at = get_up(t)
                end = move(bed.spot(), at=at)
                kf.append(dict(t=end, dur=0.7, pose="liedown", x0=0, z0=bed.z, x1=0, z1=bed.z, prop="bed"))
                kf.append(dict(t=end + 0.7, dur=0, pose="lie", x0=0, z0=bed.z, x1=0, z1=bed.z, prop="bed"))
            elif act == "wake":
                if nm in self.bend_at:                   # woken by someone: after they bend over
                    t = max(t, self.bend_at[nm] + 1.0)
                if pose in ("lie", "liedown"):
                    kf.append(dict(t=t, dur=0.9, pose="situp", x0=0, z0=bed.z, x1=0, z1=bed.z, prop="bed"))
                    kf.append(dict(t=t + 0.9, dur=0, pose="sit_bed", x0=0, z0=bed.z, x1=0, z1=bed.z, prop="bed"))
            elif act == "sit":
                prop = tg if tg in self.props else ("chair" if "chair" in self.props else
                                                     "sofa" if "sofa" in self.props else
                                                     "bench" if "bench" in self.props else None)
                if prop == "desk":
                    prop = "chair"
                if prop == "bed" and bed:
                    at = move(bed.spot(), at=t)
                    kf.append(dict(t=at, dur=0, pose="sit_bed", x0=0, z0=bed.z, x1=0, z1=bed.z, prop="bed"))
                elif prop:
                    p = self.props[prop]
                    at = get_up(t)
                    at = move((p.x, p.z - 0.01), at=at)
                    kf.append(dict(t=at, dur=0.35, pose="sit", x0=p.x, z0=p.z - 0.01, x1=p.x, z1=p.z - 0.01,
                                   prop=prop))
            elif act == "stand":
                get_up(t)
            elif act in ("walkto", "bend", "write", "give"):
                target = "board" if act == "write" else tg
                at = get_up(t)
                spot = self._target_spot(nm, target, cur, at) if target else None
                if spot:
                    at = move(spot, at=at)
                if act == "give" and tg in self.chars and tg != nm:
                    self.transfers.append((at + 0.4, nm, tg))
                elif act == "bend":
                    if tg:
                        self.bend_at.setdefault(tg, at)
                    kf.append(dict(t=at, dur=2.2, pose="bend", x0=kf[-1]["x1"], z0=kf[-1]["z1"], x1=kf[-1]["x1"],
                                   z1=kf[-1]["z1"], target=tg))
                    kf.append(dict(t=at + 2.2, dur=0, pose="stand", x0=kf[-1]["x1"], z0=kf[-1]["z1"],
                                   x1=kf[-1]["x1"], z1=kf[-1]["z1"]))
                elif act == "write" and "board" in self.props:
                    dur = max(3.0, e.get("dur", 3.0))
                    self.props["board"].write.append((at, at + dur))
                    kf.append(dict(t=at, dur=dur, pose="write", x0=kf[-1]["x1"], z0=kf[-1]["z1"], x1=kf[-1]["x1"],
                                   z1=kf[-1]["z1"]))
                    kf.append(dict(t=at + dur, dur=0, pose="stand", x0=kf[-1]["x1"], z0=kf[-1]["z1"],
                                   x1=kf[-1]["x1"], z1=kf[-1]["z1"]))
            elif act in ("plant", "water") and "plant" in self.props:
                at = get_up(t)
                plant = self.props["plant"]
                # Keep each person on their original side of the shared prop.
                # Recomputing from the moving position makes two characters
                # swap sides on later planting/watering events and collide.
                home_x = self.base.get(nm, {}).get("x", cur[0])
                side = -1.0 if home_x <= plant.x else 1.0
                # Leave enough shoulder room for two full-size cartoon sprites
                # to work at the same plant without merging into one figure.
                spot = (plant.x + side * self.W * 0.10, max(0.0, plant.z - 0.02))
                at = move(spot, at=at)
                if act == "plant" and plant.planted_at is None:
                    plant.planted_at = at + 0.35
                elif act == "water":
                    plant.watered_at.append(at + 0.45)
                dur = 1.8
                kf.append(dict(t=at, dur=dur, pose=act, x0=spot[0], z0=spot[1],
                               x1=spot[0], z1=spot[1], target="plant"))
                kf.append(dict(t=at + dur, dur=0, pose="stand", x0=spot[0], z0=spot[1],
                               x1=spot[0], z1=spot[1]))
            elif act in ("run", "walk"):
                at = get_up(t)
                speed = RUN_SPEED if act == "run" else WALK_SPEED
                spot = self._target_spot(nm, tg, cur, at) if tg else None
                if spot:
                    move(spot, speed=speed, kind=act, at=at)
                else:                             # back and forth across the place while the line lasts
                    until = at + max(2.0, e.get("dur", 3.0))
                    x = kf[-1]["x1"]
                    start = (x, kf[-1]["z1"])
                    zz = [0.0, 0.22, 0.08, 0.3][len(kf) % 4] if act == "run" else kf[-1]["z1"]
                    go_right = x < self.W / 2
                    end = at
                    for _ in range(6):
                        tx = self.W * (0.86 if go_right else 0.14)
                        end = move((tx, zz), speed=speed, kind=act, at=end)
                        go_right = not go_right
                        zz = 0.18 - zz * 0.5 if act == "run" else zz
                        if end >= until:
                            break
                    # then back to where they were: the turning points (14% / 86%) are where the people at
                    # the ends of the row stand, so stopping there would leave the runner hidden behind them
                    move(start, speed=speed, kind=act, at=end)
            elif act == "hold" and (tg in HOLDABLE or
                                     (tg in self.chars and self.chars[tg].get("animal"))):
                self.hold.setdefault(nm, []).append((t, tg))
            elif act in ("release", "drop"):
                self.hold.setdefault(nm, []).append((t, None))
        # sleeping time (for the Zzz)
        for i, k in enumerate(kf):
            if k["pose"] == "lie":
                end = kf[i + 1]["t"] if i + 1 < len(kf) else self.end
                self.zzz.setdefault(nm, []).append((k["t"], end))
        return kf

    # evaluation -------------------------------------------------------------
    def _kf(self, nm, t):
        kf = self.tracks.get(nm) or []
        cur = None
        for k in kf:
            if k["t"] <= t:
                cur = k
            else:
                break
        return cur or (kf[0] if kf else None)

    def _pose_at(self, nm, t):
        k = self._kf(nm, t)
        return k["pose"] if k else "stand"

    def position(self, nm, t):
        k = self._kf(nm, t)
        if not k:
            base = self.base.get(nm, {})
            return (base.get("x", self.W / 2), base.get("z", 0.0))
        p = 1.0 if k["dur"] <= 0 else _ease((t - k["t"]) / k["dur"]) if k["pose"] not in ("walk", "run") else \
            max(0.0, min(1.0, (t - k["t"]) / k["dur"]))
        if k["pose"] in ("walk", "run"):
            kf = self.tracks.get(nm) or []
            idx = next((i for i, item in enumerate(kf) if item is k), -1)
            p1, p2 = (k["x0"], k["z0"]), (k["x1"], k["z1"])
            p0 = (p1[0] - (p2[0] - p1[0]), p1[1] - (p2[1] - p1[1]))
            p3 = (p2[0] + (p2[0] - p1[0]), p2[1] + (p2[1] - p1[1]))
            if idx >= 0:
                for prev in reversed(kf[:idx]):
                    candidate = (prev["x0"], prev["z0"])
                    if math.dist(candidate, p1) > 1e-3:
                        p0 = candidate
                        break
                for nxt in kf[idx + 1:]:
                    candidate = (nxt["x1"], nxt["z1"])
                    if math.dist(candidate, p2) > 1e-3:
                        p3 = candidate
                        break
            key = (nm, idx, p0, p1, p2, p3)
            table = self.curve_cache.get(key)
            if table is None:
                table = centripetal_arc_table(p0, p1, p2, p3)
                self.curve_cache[key] = table
            return centripetal_catmull_rom(p0, p1, p2, p3, arc_length_parameter(table, p))
        return (k["x0"] + (k["x1"] - k["x0"]) * p, k["z0"] + (k["z1"] - k["z0"]) * p)

    def controls(self, nm):
        return nm in self.tracks

    def state(self, nm, t):
        """What a character is doing at time t: dict(hidden, x, z, pose, rot, lean, legs, arm, look, alpha,
        sleeping, hold, moving)."""
        k = self._kf(nm, t)
        x, z = self.position(nm, t)
        st = dict(hidden=False, x=x, z=z, pose="stand", rot=0.0, lean=0.0, legs=0, arm=None, look=None,
                  alpha=1.0, sleeping=False, hold=None, moving=False, prop=None)
        if not k:
            return st
        lt = t - k["t"]
        pose = k["pose"]
        prog = 1.0 if k["dur"] <= 0 else max(0.0, min(1.0, lt / k["dur"]))
        if pose == "hidden":
            st["hidden"] = True
        elif pose == "emerge":
            st["alpha"] = prog
            st["z"] = k["z0"]
        elif pose == "vanish":
            st["alpha"] = 1 - prog
            if prog >= 1:
                st["hidden"] = True
        elif pose in ("walk", "run") and prog < 1:
            run = pose == "run"
            st["moving"] = True
            cyc = 14 if run else 10
            st["legs"] = (-2, -1, 0, 1, 2, 1, 0, -1)[int(t * cyc) % 8] * (2 if run else 1)
            st["look"] = 1 if k["x1"] > k["x0"] else -1
            if run:
                st["lean"] = 9.0 * st["look"]
        elif pose in ("lie", "liedown", "situp", "sit_bed"):
            bed = self.props.get("bed")
            st["prop"] = "bed"
            if pose == "lie":
                st.update(pose="lie", rot=90.0, sleeping=True)
            elif pose == "liedown":
                st.update(pose="sit", rot=90.0 * _ease(prog))
            elif pose == "situp":
                st.update(pose="sit", rot=90.0 * (1 - _ease(prog)))
            else:
                st.update(pose="sit", rot=0.0)
            if bed:
                st["z"] = bed.z
        elif pose == "sit":
            st["pose"] = "sit"
            st["prop"] = k.get("prop")
        elif pose == "bend":
            a = math.sin(math.pi * min(1.0, lt / 2.2)) if lt < 2.2 else 0
            tgt = k.get("target")
            side = 1
            if tgt and tgt in self.tracks:
                tx = self.bed_head_x(tgt, t) if self._pose_at(tgt, t) in ("lie", "situp", "sit_bed") else \
                    self.position(tgt, t)[0]
                side = 1 if tx > x else -1
            st["lean"] = 24.0 * min(1.0, a * 1.6) * side
            st["arm"] = "reach"
            st["look"] = side
        elif pose in ("plant", "water"):
            st["lean"] = 20.0 * math.sin(math.pi * min(1.0, lt / max(0.1, k["dur"])))
            plant = self.props.get("plant")
            st["look"] = 1 if plant and plant.x > x else -1
            st["arm"] = "reach"
        elif pose == "write":
            st["arm"] = ("write", int(t * 6) % 4)
            st["look"] = -1
        for t0, item in self.hold.get(nm, []):
            if t >= t0:
                st["hold"] = item
                held = self.chars.get(item, {})
                if held.get("animal"):
                    st["arm"] = "carry"
                elif item is None:
                    st["arm"] = "rest"
        for at, giver, recipient in self.transfers:
            if at - 0.4 <= t < at + 0.4 and nm in (giver, recipient):
                other = recipient if nm == giver else giver
                st["look"] = 1 if self.position(other, t)[0] > x else -1
                st["arm"] = "reach" if not self.chars.get(st["hold"], {}).get("animal") else "carry"
        return st

    def held_item(self, who, t):
        item = None
        for start, value in self.hold.get(who, []):
            if start > t:
                break
            item = value
        return item

    def is_held(self, name, t):
        """Whether this animal entity is currently attached to a character's hold action."""
        return any(self.held_item(who, t) == name for who in self.hold)

    def bed_head_x(self, nm, t):
        bed = self.props.get("bed")
        if not bed:
            return self.W / 2
        l, r, _ = bed.bed_box()
        return l + (r - l) * 0.15

    def is_zzz(self, nm, t):
        return any(a <= t < b for a, b in self.zzz.get(nm, []))

    def prop_layers(self, t):
        out = []
        for p in self.props.values():
            out += p.layers(t)
        return out


# =========================================================================== placing a posed sprite
def rotate_about(sprite, ax, ay, angle):
    """Rotate a sprite by `angle` degrees (counter-clockwise) about the point (ax, ay).
    Returns (image, new_ax, new_ay)."""
    if abs(angle) < 0.5:
        return sprite, ax, ay
    R = int(math.ceil(max(math.hypot(ax - cx, ay - cy) for cx in (0, sprite.width) for cy in (0, sprite.height)))) + 2
    canvas = Image.new("RGBA", (2 * R, 2 * R), (0, 0, 0, 0))
    canvas.paste(sprite, (R - int(ax), R - int(ay)), sprite)
    rot = canvas.rotate(angle, resample=Image.BICUBIC)
    bb = rot.getbbox()
    if not bb:
        return rot, R, R
    rot = rot.crop(bb)
    return rot, R - bb[0], R - bb[1]


def hip_y(c, h_px):
    """Hip height inside a character sprite (pixels from the top), same units as draw_character."""
    tb = 64 if c.get("kid") else 62
    return (tb - 2 + 12) * h_px / 100.0


def head_offset(c, h_px):
    """Distance from the hip up to the middle of the head, in pixels."""
    hy = 16 if c.get("kid") else 13
    return hip_y(c, h_px) - (hy + 12) * h_px / 100.0


def zzz(d, x, y, s, t):
    """Floating 'z Z z' of a sleeper."""
    from PIL import ImageFont
    try:
        import script2video as s2v
        font_path = s2v._font_for_text("bold", "Z")
    except Exception:
        font_path = None
    for i in range(3):
        k = ((t * 0.6 + i / 3.0) % 1.0)
        size = max(8, int(s * (0.10 + 0.05 * i)))
        try:
            font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default()
        except Exception:
            font = ImageFont.load_default()
        a = int(255 * math.sin(math.pi * k))
        d.text((x + s * (0.05 + 0.18 * k + 0.06 * i), y - s * (0.1 + 0.45 * k)), "z" if i != 1 else "Z",
               font=font, fill=(90, 110, 200, a))
