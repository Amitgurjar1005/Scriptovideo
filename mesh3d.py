"""Small CPU-only low-poly character renderer used by the experimental mesh style.

This is a software rasterizer, not a neural or GPU renderer. It builds reusable
ellipsoid/capsule primitives, uses a per-sprite z buffer and a quantized Lambert
light ramp, then paints simple facial details on the camera-facing surface.
"""
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter


LIGHT = np.asarray((-0.42, -0.58, 0.70), dtype=np.float32)
LIGHT /= np.linalg.norm(LIGHT)


class Mesh:
    def __init__(self):
        self.vertices = []
        self.faces = []

    def ellipsoid(self, center, radii, color, segments=10, rings=6):
        cx, cy, cz = center
        rx, ry, rz = radii
        start = len(self.vertices)
        for j in range(rings + 1):
            phi = -math.pi / 2 + math.pi * j / rings
            cp, sp = math.cos(phi), math.sin(phi)
            for i in range(segments):
                theta = 2 * math.pi * i / segments
                ct, st = math.cos(theta), math.sin(theta)
                nx, ny, nz = cp * ct, sp, cp * st
                self.vertices.append((cx + rx * nx, cy + ry * ny, cz + rz * nz,
                                      nx / rx, ny / ry, nz / rz, color))
        for j in range(rings):
            for i in range(segments):
                a = start + j * segments + i
                b = start + j * segments + (i + 1) % segments
                c = start + (j + 1) * segments + (i + 1) % segments
                d = start + (j + 1) * segments + i
                self.faces.extend(((a, b, c), (a, c, d)))

    def capsule(self, start, end, radius, color, segments=6):
        a, b = np.asarray(start, np.float32), np.asarray(end, np.float32)
        axis = b - a
        length = float(np.linalg.norm(axis))
        if length < 1e-4:
            self.ellipsoid(tuple(a), (radius, radius, radius), color, segments=segments, rings=6)
            return
        axis /= length
        guide = np.asarray((0, 0, 1), np.float32)
        if abs(float(np.dot(axis, guide))) > 0.92:
            guide = np.asarray((1, 0, 0), np.float32)
        u = np.cross(axis, guide)
        u /= np.linalg.norm(u)
        v = np.cross(axis, u)
        start_index = len(self.vertices)
        # rounded ends are separate small ellipsoids; the middle is a capped octagonal tube.
        for center, sign in ((a, -1), (b, 1)):
            for i in range(segments):
                theta = 2 * math.pi * i / segments
                radial = u * math.cos(theta) + v * math.sin(theta)
                point = center + radial * radius
                self.vertices.append((*point, *radial, color))
        for i in range(segments):
            j = (i + 1) % segments
            a0, a1 = start_index + i, start_index + j
            b0, b1 = start_index + segments + i, start_index + segments + j
            self.faces.extend(((a0, a1, b1), (a0, b1, b0)))

    def cone(self, base, tip, radius, color, segments=8):
        """Add a low-poly tapered tuft with vertex normals for toon shading."""
        base, tip = np.asarray(base, np.float32), np.asarray(tip, np.float32)
        axis = tip - base
        length = float(np.linalg.norm(axis))
        if length < 1e-4:
            return
        axis /= length
        guide = np.asarray((0, 0, 1), np.float32)
        if abs(float(np.dot(axis, guide))) > 0.92:
            guide = np.asarray((1, 0, 0), np.float32)
        u = np.cross(axis, guide)
        u /= np.linalg.norm(u)
        v = np.cross(axis, u)
        start = len(self.vertices)
        for i in range(segments):
            theta = 2 * math.pi * i / segments
            radial = u * math.cos(theta) + v * math.sin(theta)
            n = radial + axis * (radius / max(length, 1e-4))
            n /= np.linalg.norm(n)
            point = base + radial * radius
            self.vertices.append((*point, *n, color))
        tip_index = len(self.vertices)
        self.vertices.append((*tip, *axis, color))
        for i in range(segments):
            a, b = start + i, start + (i + 1) % segments
            self.faces.append((a, tip_index, b))


def draw_cradle_hands(image, skin, box):
    """Paint two small foreground hands around a carried pet, scaled to the pet sprite."""
    x, y, width, height = box
    if width < 20 or height < 20:
        return image
    light = tuple(min(255, int(v * 0.92 + 255 * 0.08)) for v in skin) + (255,)
    shade = tuple(max(0, int(v * 0.68)) for v in skin) + (255,)
    outline = (58, 45, 43, 230)
    d = ImageDraw.Draw(image, "RGBA")
    palm_w, palm_h = max(9, int(width * 0.21)), max(10, int(height * 0.18))
    for side in (-1, 1):
        cx = x + width * (0.20 if side < 0 else 0.80)
        cy = y + height * 0.70
        palm = (cx - palm_w / 2, cy - palm_h / 2, cx + palm_w / 2, cy + palm_h / 2)
        d.ellipse(palm, fill=light, outline=outline, width=max(1, int(width * 0.018)))
        # Three fingers curl across the pet's belly, with a short thumb tucked at
        # the inner edge. Their spacing scales with the held animal.
        for finger in range(4):
            sy = cy - palm_h * 0.39 + finger * palm_h * 0.26
            inward = -side
            start_x = cx + inward * palm_w * 0.22
            pts = [(cx, sy), (start_x + inward * width * 0.055, sy - height * 0.025),
                   (start_x + inward * width * 0.11, sy + height * 0.025)]
            width_px = max(3, int(width * 0.05))
            d.line(pts, fill=shade, width=width_px + 1, joint="curve")
            d.line(pts, fill=light, width=width_px, joint="curve")
        thumb_x = cx - side * palm_w * 0.30
        d.line([(cx, cy + palm_h * 0.1), (thumb_x - side * width * 0.04, cy + palm_h * 0.2),
                (thumb_x - side * width * 0.055, cy + palm_h * 0.34)],
               fill=shade, width=max(4, int(width * 0.06)), joint="curve")
    return image


def _transform(mesh, lean, pivot_y=62.0):
    if not lean:
        return mesh.vertices
    angle = math.radians(lean)
    co, si = math.cos(angle), math.sin(angle)
    out = []
    for x, y, z, nx, ny, nz, color in mesh.vertices:
        dy = y - pivot_y
        xx = x * co - dy * si
        yy = pivot_y + x * si + dy * co
        nnx = nx * co - ny * si
        nny = nx * si + ny * co
        out.append((xx, yy, z, nnx, nny, nz, color))
    return out


def fabrik_arm(root, target, elbow_hint, lengths=(10.4, 11.0), iterations=10):
    """Return a stable two-bone planar IK chain (shoulder, elbow, hand)."""
    dimension = max(len(root), len(target), len(elbow_hint))
    def padded(point):
        values = list(map(float, point))[:dimension]
        return np.asarray(values + [0.0] * (dimension - len(values)), np.float32)
    points = [padded(root), padded(elbow_hint), padded(target)]
    root = points[0].copy()
    lengths = [max(1e-4, float(length)) for length in lengths]
    delta = points[2] - root
    distance = float(np.linalg.norm(delta))
    total = sum(lengths)
    if distance >= total:
        direction = delta / max(distance, 1e-6)
        return (tuple(root), tuple(root + direction * lengths[0]), tuple(root + direction * total))
    for _ in range(max(1, int(iterations))):
        points[2] = padded(target)
        for index in (1, 0):
            delta = points[index] - points[index + 1]
            distance = max(1e-6, float(np.linalg.norm(delta)))
            points[index] = points[index + 1] + delta * (lengths[index] / distance)
        points[0] = root
        for index in (0, 1):
            delta = points[index + 1] - points[index]
            distance = max(1e-6, float(np.linalg.norm(delta)))
            points[index + 1] = points[index] + delta * (lengths[index] / distance)
    # One final backward placement makes the hand land exactly on the requested target.
    points[2] = padded(target)
    delta = points[1] - points[2]
    points[1] = points[2] + delta * (lengths[1] / max(1e-6, float(np.linalg.norm(delta))))
    return tuple(tuple(float(v) for v in point) for point in points)


def _project(x, y, z, width, unit):
    """Perspective about the sprite camera center, not the top-left corner."""
    perspective = 220.0 / max(1.0, 220.0 - z)
    return width * 0.5 + x * unit * perspective, (62.0 + (y - 50.0) * perspective) * unit


def _raster(vertices, faces, width, height, unit):
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    zbuf = np.full((height, width), np.inf, dtype=np.float32)
    for face in faces:
        vv = [vertices[i] for i in face]
        if (vv[0][5] + vv[1][5] + vv[2][5]) <= 0.0:  # back-face culling for this front camera
            continue
        pts = []
        colors = []
        depths = []
        for x, y, z, nx, ny, nz, color in vv:
            pts.append(_project(x, y, z, width, unit))
            normal = np.asarray((nx, ny, nz), dtype=np.float32)
            normal /= max(1e-6, float(np.linalg.norm(normal)))
            ndotl = max(0.0, float(np.dot(normal, LIGHT)))
            # A warm, three-band toon ramp keeps the output quick and readable.
            band = 0.60 if ndotl < 0.28 else 0.79 if ndotl < 0.62 else 1.06
            colors.append(np.clip(np.asarray(color, np.float32) * band, 0, 255))
            depths.append(-z)
        x0, y0 = pts[0]
        x1, y1 = pts[1]
        x2, y2 = pts[2]
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-5:
            continue
        left = max(0, int(math.floor(min(x0, x1, x2))))
        right = min(width, int(math.ceil(max(x0, x1, x2))) + 1)
        top = max(0, int(math.floor(min(y0, y1, y2))))
        bottom = min(height, int(math.ceil(max(y0, y1, y2))) + 1)
        if right <= left or bottom <= top:
            continue
        yy, xx = np.mgrid[top:bottom, left:right].astype(np.float32)
        w0 = ((y1 - y2) * (xx - x2) + (x2 - x1) * (yy - y2)) / den
        w1 = ((y2 - y0) * (xx - x2) + (x0 - x2) * (yy - y2)) / den
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-5) & (w1 >= -1e-5) & (w2 >= -1e-5)
        z = w0 * depths[0] + w1 * depths[1] + w2 * depths[2]
        old = zbuf[top:bottom, left:right]
        mask = inside & (z < old)
        if not np.any(mask):
            continue
        rgb = (w0[..., None] * colors[0] + w1[..., None] * colors[1] +
               w2[..., None] * colors[2]).astype(np.uint8)
        old[mask] = z[mask]
        target = rgba[top:bottom, left:right]
        target[mask, :3] = rgb[mask]
        target[mask, 3] = 255
    return Image.fromarray(rgba, "RGBA")


def _render_animal(c, h_px, mouth, blink, arm, look, legs, head_dy):
    base_unit = max(0.5, h_px / 100.0)
    width, height = max(36, int(120 * base_unit)), max(40, int(114 * base_unit))
    render_scale = min(1.0, 256.0 / max(width, height))
    unit = base_unit * render_scale
    mesh = Mesh()
    fur = c.get("shirt", (80, 165, 155))
    belly = tuple(min(255, int(v * 0.78 + 255 * 0.22)) for v in fur)
    # Round body, chest and oversized head form a toy-like creature with soft volume.
    mesh.ellipsoid((0, 62, -1), (22, 16, 14), fur, 10, 7)
    mesh.ellipsoid((0, 67, 8), (14, 11, 8), belly, 9, 6)
    mesh.ellipsoid((0, 43 + head_dy, 3), (17, 17, 15), fur, 12, 9)
    # Sculpted cheek tufts create a fluffy silhouette without a texture model.
    for sx in (-1, 1):
        for k in range(3):
            mesh.ellipsoid((sx * (14 + k * 1.0), 46 + k * 4 + head_dy, 1),
                           (4.0, 5.5, 6.0), fur, 6, 4)
        ear_y = 28 + head_dy
        mesh.ellipsoid((sx * 11, ear_y, 0), (5.5, 9.0, 6.5), fur, 7, 5)
        mesh.ellipsoid((sx * 11, ear_y + 1, 5.0), (3.0, 5.5, 1.8),
                       tuple(min(255, v + 28) for v in fur), 6, 4)
    # Emit each paw once. The earlier nested side loop duplicated every limb exactly.
    for paw_index, (dx, dy) in enumerate(((-13, 66), (13, 66), (-15, 75), (15, 75))):
        sx = -1 if dx < 0 else 1
        swing = sx * legs * (1.2 if paw_index < 2 else 0.8)
        mesh.capsule((dx, dy, 0), (dx + swing, 92, 1), 4.0, fur, 6)
        mesh.ellipsoid((dx + swing, 92, 2), (5.2, 4.0, 6.0), fur, 7, 5)
    tail_angle = arm[1] if isinstance(arm, tuple) and arm[0] == "tail" else 0
    ta = math.radians(tail_angle)
    tail_end = (-27 + 8 * math.sin(ta), 55 - 11 * math.cos(ta), -3)
    mesh.capsule((-18, 61, -2), tail_end, 4.5, fur, 7)
    mesh.ellipsoid(tail_end, (5.0, 5.0, 5.0), fur, 7, 5)

    raster_w, raster_h = max(18, int(width * render_scale)), max(20, int(height * render_scale))
    img = _raster(_transform(mesh, 0), mesh.faces, raster_w, raster_h, unit)
    if img.size != (width, height):
        img = img.resize((width, height), Image.Resampling.LANCZOS)
    unit = base_unit
    d = ImageDraw.Draw(img, "RGBA")
    def point(x, y):
        return _project(x, y, 14.0, width, unit)

    eye_y = 40 + head_dy
    for sx in (-1, 1):
        x, y = point(sx * 6.3, eye_y)
        er = (4.6 if c.get("type") == "dog" else 4.0) * unit
        if blink:
            d.arc((x - er, y - er * 0.2, x + er, y + er), 0, 180,
                  fill=(55, 44, 43, 255), width=max(1, int(unit * 0.6)))
            continue
        d.ellipse((x - er, y - er * 1.18, x + er, y + er * 1.18),
                  fill=(255, 252, 238, 255), outline=(53, 45, 47, 255), width=max(1, int(unit * 0.45)))
        if not blink:
            pr = 2.2 * unit
            d.ellipse((x - pr + look * unit, y - pr * 0.2, x + pr + look * unit, y + pr * 1.8),
                      fill=(42, 40, 43, 255))
            d.ellipse((x - 0.6 * unit, y - 1.4 * unit, x + 0.4 * unit, y - 0.4 * unit),
                      fill=(255, 255, 255, 255))
        else:
            d.arc((x - er, y - er * 0.2, x + er, y + er), 0, 180,
                  fill=(55, 44, 43, 255), width=max(1, int(unit * 0.6)))
    nx, ny = point(0, 47 + head_dy)
    d.ellipse((nx - 2.5 * unit, ny - 1.8 * unit, nx + 2.5 * unit, ny + 1.8 * unit),
              fill=(104, 75, 72, 255))
    mx, my = point(0, 53 + head_dy)
    if mouth:
        d.ellipse((mx - 4 * unit, my - (2 + mouth) * unit, mx + 4 * unit, my + (2 + mouth) * unit),
                  fill=(67, 31, 38, 255))
    else:
        d.arc((mx - 5 * unit, my - 3 * unit, mx + 5 * unit, my + 4 * unit), 5, 175,
              fill=(78, 38, 42, 255), width=max(1, int(unit * 0.65)))
    alpha = img.getchannel("A")
    edge = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(3)), alpha.filter(ImageFilter.MinFilter(3)))
    arr = np.asarray(img, dtype=np.uint8).copy()
    arr[..., :3] = np.clip(arr[..., :3].astype(np.float32) *
                           (1.0 - 0.32 * (np.asarray(edge, dtype=np.float32) / 255.0)[..., None]),
                           0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA"), width / 2.0, 112 * base_unit


def render_character(c, h_px, mouth=0, blink=False, expr=None, arm="rest", look=0,
                     side=1, legs=0, head_dy=0, pose="stand", lean=0.0, hold=None, viseme=None):
    """Render a generic stylized human as CPU-rasterized volume primitives.

    The silhouette is intentionally modest and low-poly. Character identity comes from
    stable palette, hair color, height and a small set of face/outfit cues.
    """
    if c.get("animal"):
        return _render_animal(c, h_px, mouth, blink, arm, look, legs, head_dy)
    # Match the existing vector sprite's final pixel scale (it is downsampled from SS=2).
    base_unit = max(0.5, h_px / 100.0)
    width, height = max(32, int(96 * base_unit)), max(40, int(114 * base_unit))
    # Preserve facial and clothing detail at 720p while bounding CPU work.
    render_scale = min(1.0, 256.0 / max(width, height))
    unit = base_unit * render_scale
    raster_width = max(16, int(width * render_scale))
    raster_height = max(20, int(height * render_scale))
    mesh = Mesh()
    skin, shirt, pants, hair = c["skin"], c["shirt"], c["pants"], c["hair_c"]
    lk = c.get("look") or {}
    accent = c.get("accent") or tuple(min(255, int(v * 0.76 + 255 * 0.24)) for v in shirt)
    kid = c.get("kid", False)
    hrx, hry = (14.0, 15.0) if kid else (12.5, 13.5)
    face_shape = lk.get("face")
    if face_shape == "wide":
        hrx, hry = hrx * 1.08, hry * 0.96
    elif face_shape == "oval":
        hrx, hry = hrx * 0.92, hry * 1.08
    action_pose = pose in ("plant", "water")
    body_shift = 17.0 if action_pose else 0.0
    hy = (16.0 if kid else 13.0) + head_dy + body_shift
    if pose == "sit":
        # The same low-poly torso is retained while the hip level drops; legs bend visibly.
        hip_y, shoulder_y = 62.0, 31.0
    elif action_pose:
        # Lower the upper body into a compact crouch so the hand can reach the soil.
        hip_y, shoulder_y = 68.0, 52.0
    else:
        hip_y, shoulder_y = 62.0, 35.0
    outfit = lk.get("outfit") or "shirt"
    female_dress = not c.get("male", True) and outfit in ("dress", "frock", "saree", "top_skirt", "kurti")
    build_width = lk.get("build")
    torso_width = 11.0 + {"slim": -1.0, "chubby": 3.2}.get(build_width, 1.1)
    mesh.ellipsoid((0, (shoulder_y + hip_y) / 2, 0), (torso_width, 17.0, 8.0), shirt, 12, 7)
    if female_dress:
        # Give dresses and long tops a distinct silhouette at small video sizes.
        skirt_color = pants if outfit == "top_skirt" else shirt
        flare = 17.0 if outfit in ("dress", "frock", "top_skirt", "saree") else 13.0
        mesh.ellipsoid((0, 58 + body_shift, 0), (flare, 11.0, 8.2), skirt_color, 12, 7)
    neck_start = hy + hry - 4.0
    mesh.capsule((0, neck_start, 0), (0, shoulder_y + 1, 0), 4.0, skin, 6)
    head_start = len(mesh.vertices)
    mesh.ellipsoid((0, hy, 0), (hrx, hry, 11.5), skin, 14, 9)
    beard = bool(lk.get("beard") or c.get("beard"))
    mustache = bool(lk.get("mustache") or c.get("mustache"))
    if beard:
        mesh.ellipsoid((0, hy + 10.0, 7.2), (8.7, 5.5, 5.4), hair, 10, 6)
    if mustache:
        for sx in (-1, 1):
            mesh.ellipsoid((sx * 2.7, hy + 6.8, 9.2), (3.6, 1.7, 2.3), hair, 8, 5)
    for sx in (-1, 1):
        mesh.ellipsoid((sx * (hrx - 0.6), hy + 1.5, 0.2), (3.0, 4.0, 4.0), skin, 7, 5)
    # Hair cap and side locks add a recognizable profile while keeping a true volume silhouette.
    hair_style = lk.get("hair") or ("spiky" if c.get("type") == "boy" else "pigtails" if c.get("type") == "girl" else "short")
    if hair_style not in ("balding", "grandpa"):
        mesh.ellipsoid((0, hy - hry * 0.72, -0.4), (hrx * 1.04, hry * 0.47, 11.0), hair, 10, 5)
    if hair_style == "spiky":
        for bx, tip_x, top_y, radius in ((-9, -11, hy - hry - 7, 5.2), (-3, -4, hy - hry - 9, 5.8),
                                         (4, 5, hy - hry - 8, 5.2), (10, 12, hy - hry - 5, 4.2)):
            mesh.cone((bx, hy - hry * 0.72 + 1.0, -0.2), (tip_x, top_y, -0.5), radius, hair, 7)
    elif hair_style in ("curly", "curly_long", "puff"):
        count = 9 if hair_style != "puff" else 11
        for i in range(count):
            x = -hrx * 0.92 + i * (hrx * 1.84 / max(1, count - 1))
            z = 2.0 + (1.6 if i % 2 else -0.3)
            y = hy - hry * 0.78 - (1.3 if i % 2 else 0.0)
            mesh.ellipsoid((x, y, z), (3.2, 3.5, 3.1), hair, 6, 4)
    if hair_style in ("long", "curly_long", "plaits", "pigtails", "ponytail", "bob"):
        mesh.ellipsoid((-hrx * 0.82, hy + 5, -0.2), (3.8, 12.0, 5.0), hair, 6, 4)
        mesh.ellipsoid((hrx * 0.82, hy + 5, -0.2), (3.8, 12.0, 5.0), hair, 6, 4)
    if hair_style in ("pigtails", "plaits"):
        for sx in (-1, 1):
            mesh.ellipsoid((sx * (hrx + 5.0), hy + 5.0, -1.0), (5.0, 5.0, 5.0), hair, 7, 5)
            if hair_style == "plaits":
                for j in range(3):
                    mesh.ellipsoid((sx * (hrx + 5.0), hy + 9.0 + j * 4.0, -0.5),
                                   (3.5, 4.2, 3.8), hair, 6, 4)
    elif hair_style == "ponytail":
        mesh.ellipsoid((0, hy + 6.5, -8.0), (5.0, 12.0, 5.0), hair, 7, 5)
    elif hair_style == "bun":
        mesh.ellipsoid((0, hy - hry * 0.78, -7.0), (7.0, 7.0, 6.0), hair, 8, 5)
    elif hair_style == "side":
        mesh.ellipsoid((-hrx * 0.48, hy - hry * 0.78, 7.0),
                       (hrx * 0.58, hry * 0.20, 4.0), hair, 9, 5)
    elif hair_style == "buzz":
        mesh.ellipsoid((0, hy - hry * 0.78, 1.0), (hrx * 1.02, hry * 0.43, 10.8), hair, 12, 7)
    elif hair_style in ("balding", "grandpa"):
        mesh.ellipsoid((-hrx * 0.76, hy - 0.5, -0.3), (3.5, 8.0, 7.0), hair, 7, 5)
        mesh.ellipsoid((hrx * 0.76, hy - 0.5, -0.3), (3.5, 8.0, 7.0), hair, 7, 5)
    if lk.get("headband"):
        mesh.capsule((-hrx * 0.86, hy - hry * 0.48, 8.0), (hrx * 0.86, hy - hry * 0.48, 8.0),
                     1.35, accent, 8)
    if c.get("hat"):
        mesh.ellipsoid((0, hy - hry * 0.82, 0), (hrx * 1.10, 6.0, 12.0), c["hat"], 12, 7)
        mesh.ellipsoid((0, hy - hry * 0.58, 10.5), (hrx * 1.15, 1.4, 7.0), c["hat"], 12, 5)
    # Turn the actual head geometry and its normals toward the conversation.
    # Facial marks below use the same rotation and projection.
    yaw = math.radians(max(-1.0, min(1.0, float(look))) * 22.0)
    yc, ys = math.cos(yaw), math.sin(yaw)
    for index in range(head_start, len(mesh.vertices)):
        x, y, z, nx, ny, nz, color = mesh.vertices[index]
        mesh.vertices[index] = (x * yc + z * ys, y, z * yc - x * ys,
                                nx * yc + nz * ys, ny, nz * yc - nx * ys, color)
    if outfit == "stripes":
        stripe = tuple(min(255, int(v * 0.55 + 255 * 0.45)) for v in shirt)
        for row in (0.38, 0.52, 0.66):
            yy = shoulder_y + (hip_y - shoulder_y) * row
            mesh.capsule((-torso_width * 0.72, yy, 8.3), (torso_width * 0.72, yy, 8.3),
                         0.68, stripe, 8)
    elif outfit in ("kurta", "kurti"):
        mesh.capsule((0, shoulder_y + 7, 8.4), (0, hip_y - 5, 8.4), 0.8, accent, 7)
        for yy in (shoulder_y + 11, shoulder_y + 17, shoulder_y + 23):
            mesh.ellipsoid((0, yy, 9.0), (0.9, 0.9, 0.7), (245, 226, 168), 6, 4)
    elif outfit == "saree":
        mesh.capsule((-torso_width * 0.78, shoulder_y + 5, 8.7),
                     (torso_width * 0.75, hip_y - 4, 8.7), 1.8, accent, 8)
    elif outfit in ("jacket", "hoodie"):
        mesh.capsule((0, shoulder_y + 5, 8.8), (0, hip_y - 3, 8.8), 0.9, accent, 7)
        mesh.capsule((-5.5, shoulder_y + 5, 8.8), (0, shoulder_y + 11, 9.0), 1.15, accent, 7)
        mesh.capsule((5.5, shoulder_y + 5, 8.8), (0, shoulder_y + 11, 9.0), 1.15, accent, 7)

    for sx in (-1, 1):
        hip_x = sx * 4.3
        if pose == "sit":
            knee_x, knee_y = hip_x + (8 if look >= 0 else -8), hip_y + 4
            ankle_x, ankle_y = knee_x + (3 if look >= 0 else -3), 94
        elif action_pose:
            knee_x, knee_y = hip_x + sx * 2.2, 82.0
            ankle_x, ankle_y = hip_x + sx * 3.4, 94.0
        else:
            step = sx * legs * 1.4
            lift = (1.5 + abs(legs) * 0.55) if legs and sx * legs > 0 else 0
            knee_x, knee_y = hip_x + step * 0.55, 80 - lift * 0.5
            ankle_x, ankle_y = hip_x + step, 94 - lift
        leg_col = skin if (female_dress and outfit != "kurti") or outfit == "shorts" else pants
        upper_leg_col = pants if outfit == "shorts" else leg_col
        mesh.capsule((hip_x, hip_y - 1, 0), (knee_x, knee_y, 0), 3.7, upper_leg_col, 6)
        mesh.capsule((knee_x, knee_y, 0), (ankle_x, ankle_y, 0), 3.2, leg_col, 6)
        mesh.ellipsoid((knee_x, knee_y, 0), (3.3, 3.5, 3.3), leg_col, 6, 4)
        shoe = lk.get("shoe") or (52, 48, 52)
        mesh.ellipsoid((ankle_x + sx * 1.2, ankle_y + 2.5, 2.0), (5.2, 2.8, 7.0), shoe, 8, 5)

    arm_pts = {}
    for sx in (-1, 1):
        shoulder = (sx * 9.0, shoulder_y + 1.0, 0.0)
        elbow = (sx * 12.0, shoulder_y + 11.0, 0.0)
        hand = (sx * 13.0, shoulder_y + 22.0, 0.0)
        kind = arm[0] if isinstance(arm, tuple) else arm
        acting = kind == "carry" or sx == (1 if side >= 0 else -1)
        if kind == "rest" and legs:
            # Counter-swing the arms against the legs for a readable walk cycle.
            # The phase is deterministic, so seeking to a frame stays stable.
            swing = -sx * legs
            elbow = (sx * 12.0 + swing * 1.5, shoulder_y + 11.0 + abs(legs) * 0.2, 0.0)
            hand = (sx * 13.0 + swing * 2.2, shoulder_y + 22.0 - swing * 0.7, 0.0)
        elif acting and kind == "carry":
            elbow, hand = fabrik_arm(shoulder, (sx * 3.0, shoulder_y + 19.0, 8.0),
                                     (sx * 8.0, shoulder_y + 10.0, 4.0))[1:]
        elif acting and kind == "wave":
            a = math.radians(arm[1])
            elbow = (sx * 15.0, shoulder_y - 3.0, 0.0)
            hand = (elbow[0] + sx * 10 * math.sin(a), elbow[1] - 13 * math.cos(a), 0.0)
        elif acting and kind == "point":
            elbow, hand = fabrik_arm(shoulder, (sx * 23, shoulder_y - 2),
                                     (sx * 12.0, shoulder_y + 9.0))[1:]
        elif acting and kind == "reach" and pose in ("plant", "water"):
            # Planting and watering happen near the ground, so keep the hand
            # low and slightly in front of the torso instead of at chest height.
            elbow, hand = fabrik_arm(shoulder, (sx * 16.0, shoulder_y + 16.0, 10.0),
                                     (sx * 12.0, shoulder_y + 9.0, 4.0))[1:]
        elif acting and kind in ("reach", "write"):
            elbow, hand = fabrik_arm(shoulder, (sx * 22, shoulder_y + 18),
                                     (sx * 14.0, shoulder_y + 10.0))[1:]
        elif acting and isinstance(arm, tuple) and kind in ("clap", "dance"):
            if kind == "clap":
                elbow, hand = fabrik_arm(shoulder, (sx * 2, shoulder_y + 9),
                                         (sx * 7.0, shoulder_y + 11.0))[1:]
            else:
                up = sx == arm[1]
                elbow, hand = fabrik_arm(
                    shoulder,
                    (sx * 18, shoulder_y - 22 if up else shoulder_y + 2),
                    (sx * 14.0, shoulder_y - 8 if up else shoulder_y + 7.0)) [1:]
        mesh.capsule(shoulder, elbow, 4.4, shirt, 6)
        mesh.capsule(elbow, hand, 3.2, skin, 6)
        mesh.ellipsoid(elbow, (3.3, 3.3, 3.3), skin, 6, 4)
        palm_r = (2.8, 2.6, 2.5) if kind == "carry" else (3.0, 3.0, 2.8)
        mesh.ellipsoid(hand, palm_r, skin, 8, 5)
        # Small articulated fingers read as hands at full video size; the
        # palm and finger direction follow the forearm rather than a flat icon.
        forearm = np.asarray(hand, np.float32) - np.asarray(elbow, np.float32)
        forearm /= max(1e-6, float(np.linalg.norm(forearm)))
        across = np.asarray((-forearm[1], forearm[0], 0.0), np.float32)
        across /= max(1e-6, float(np.linalg.norm(across)))
        for finger in range(4):
            spread = (finger - 1.5) * 1.15
            start = np.asarray(hand, np.float32) + across * spread + np.asarray((0, 1.2, 1.4))
            length = 2.4 + (0.35 if finger in (1, 2) else 0.0)
            end = start + forearm * length + across * spread * 0.12
            mesh.capsule(tuple(start), tuple(end), 0.72, skin, 5)
        thumb_start = np.asarray(hand, np.float32) + across * 2.3 + np.asarray((0, 0.6, 1.4))
        thumb_end = thumb_start - across * (3.2 if sx > 0 else -3.2) + forearm * 1.2
        mesh.capsule(tuple(thumb_start), tuple(thumb_end), 0.95, skin, 5)
        arm_pts[sx] = (shoulder, elbow, hand)

    # A few front-facing accessories use simple camera-facing features over the z-buffered head.
    vertices = _transform(mesh, lean)
    img = _raster(vertices, mesh.faces, raster_width, raster_height, unit)
    if img.size != (width, height):
        img = img.resize((width, height), Image.Resampling.LANCZOS)
    unit = base_unit
    d = ImageDraw.Draw(img, "RGBA")

    def garment_point(x, y, z=8.5):
        angle = math.radians(lean)
        dy = y - 62.0
        xx = x * math.cos(angle) - dy * math.sin(angle)
        yy = 62.0 + x * math.sin(angle) + dy * math.cos(angle)
        return _project(xx, yy, z, width, unit)

    def face_point(x, y):
        z = 11.5 * math.sqrt(max(0.0, 1.0 - (x / hrx) ** 2 - ((y - hy) / hry) ** 2)) + 0.6
        return garment_point(x * yc + z * ys, y, z * yc - x * ys)

    eye_style = lk.get("eyes") or "round"
    eye_scale = {"big": 1.18, "small": 0.78, "dot": 0.62, "sleepy": 0.88}.get(eye_style, 1.0)
    expression_eye_scale = {"surprised": 1.16, "angry": 0.88, "sad": 0.91,
                            "laugh": 0.92, "think": 0.96}.get(expr, 1.0)
    eye_scale *= expression_eye_scale
    eye_dx = (5.0 if kid else 4.5) * (1.04 if eye_style == "big" else 1.0)
    eye_y = hy - 1.0
    pupil_shift = max(-1.8, min(1.8, look * 1.2))
    for sx in (-1, 1):
        x, y = face_point(sx * eye_dx, eye_y)
        erx, ery = 3.0 * unit * eye_scale, 3.8 * unit * eye_scale
        if blink or expr == "sleep":
            d.arc((x - erx, y - ery * 0.2, x + erx, y + ery * 0.7), 0, 180,
                  fill=(58, 46, 44, 255), width=max(1, int(unit * 0.55)))
            continue
        if eye_style == "dot":
            d.ellipse((x - 2.0 * unit, y - 2.0 * unit, x + 2.0 * unit, y + 2.0 * unit),
                      fill=(45, 42, 40, 255))
            continue
        d.ellipse((x - erx, y - ery, x + erx, y + ery), fill=(250, 249, 242, 255),
                  outline=(60, 48, 48, 255), width=max(1, int(unit * 0.45)))
        if not blink:
            ir = 2.0 * unit * eye_scale
            shift = max(-erx + ir, min(erx - ir, pupil_shift * unit))
            ix, iy = x + shift, y + 0.2 * unit
            d.ellipse((ix - ir, iy - ir, ix + ir, iy + ir), fill=(119, 78, 43, 255))
            pr = 1.15 * unit * eye_scale
            cx, cy = ix, iy
            d.ellipse((cx - pr, cy - pr, cx + pr, cy + pr), fill=(42, 43, 48, 255))
            d.ellipse((cx - 0.55 * unit, cy - 0.7 * unit, cx + 0.25 * unit, cy + 0.1 * unit),
                      fill=(255, 255, 255, 255))
        else:
            d.arc((x - erx, y - ery * 0.2, x + erx, y + ery * 0.7), 0, 180,
                  fill=(58, 46, 44, 255), width=max(1, int(unit * 0.55)))
        if not blink and expr in ("sad", "angry", "think") and eye_style != "dot":
            # A skin-tone upper lid narrows the eye for concentration and sadness.
            lid_y = y - ery * (0.18 if expr == "think" else 0.34)
            d.rectangle((x - erx + 1, y - ery, x + erx - 1, lid_y), fill=skin + (255,))
            d.arc((x - erx, lid_y - unit, x + erx, y + ery * 0.5), 190, 350,
                  fill=(75, 54, 49, 255), width=max(1, int(unit * 0.42)))
    if c.get("glasses") or lk.get("glasses"):
        frame_color = tuple(max(0, int(v * 0.46)) for v in hair) + (255,)
        for sx in (-1, 1):
            x, y = face_point(sx * eye_dx, eye_y)
            rr = 4.8 * unit * eye_scale / expression_eye_scale
            d.rounded_rectangle((x - rr, y - rr, x + rr, y + rr), radius=max(2, int(unit * 1.0)),
                                outline=frame_color, width=max(2, int(unit * 0.7)))
        lx, ly = face_point(-1.0, eye_y)
        rx, ry = face_point(1.0, eye_y)
        d.line((lx, ly, rx, ry), fill=frame_color, width=max(2, int(unit * 0.65)))
    # Scripted expressions must survive the CPU3D path. Sculpt small hair-toned
    # brow strokes above each eye, with distinct inner/outer heights per mood.
    brow_expr = expr or "happy"
    brow_shapes = {
        "angry": (-2.2, 2.2),        # inner ends lower, creating a frown
        "sad": (2.2, -2.2),          # inner ends raised
        "surprised": (-3.0, -3.0),   # both brows lift
        "think": (1.0, -2.0),
        "laugh": (0.3, 0.3),
        "happy": (-0.5, -0.5),
    }
    outer_dy, inner_dy = brow_shapes.get(brow_expr, brow_shapes["happy"])
    for sx in (-1, 1):
        outer_x, inner_x = sx * (eye_dx + 3.1), sx * (eye_dx - 2.2)
        # Mirror the local shape so inner ends consistently point toward center.
        start = face_point(outer_x, eye_y - 4.0 + outer_dy)
        mid = face_point(sx * (eye_dx + 0.4), eye_y - 5.0 + (outer_dy + inner_dy) * 0.45)
        end = face_point(inner_x, eye_y - 4.0 + inner_dy)
        brow = tuple(int(hair[i] * 0.62 + skin[i] * 0.38) for i in range(3))
        d.line((start, mid, end), fill=brow + (255,),
               width=max(2, int(unit * 1.8)), joint="curve")
    # A small shaded nose gives the otherwise flat facial details a clear depth cue.
    nx, ny = face_point(0, hy + 2.8)
    nose_style = lk.get("nose") or "button"
    nose_width, nose_height = {"dot": (1.0, 0.9), "button": (1.55, 1.05),
                               "long": (1.45, 1.8), "wide": (2.25, 1.1)}.get(nose_style, (1.55, 1.05))
    nrx, nry = nose_width * unit, nose_height * unit
    d.ellipse((nx - nrx, ny - nry, nx + nrx, ny + nry),
              fill=(max(0, skin[0] - 34), max(0, skin[1] - 29), max(0, skin[2] - 25), 255))
    if lk.get("freckles"):
        for sx in (-1, 1):
            for dx, dy in ((-2.0, 0.0), (0.0, -0.8), (2.0, 0.2)):
                fx, fy = face_point(sx * (eye_dx + 3.0 + dx), hy + 4.2 + dy)
                r = max(1, unit * 0.48)
                d.ellipse((fx - r, fy - r, fx + r, fy + r), fill=(131, 79, 57, 190))
    if lk.get("bindi"):
        bx, by = face_point(0, hy - 6.0)
        r = max(2, unit * 0.75)
        d.ellipse((bx - r, by - r, bx + r, by + r), fill=(177, 45, 55, 255))
    if lk.get("earrings"):
        for sx in (-1, 1):
            ex, ey = face_point(sx * (hrx + 1.1), hy + 5.0)
            r = max(2, unit * 0.9)
            d.ellipse((ex - r, ey - r, ex + r, ey + r), fill=(238, 190, 72, 255),
                      outline=(114, 78, 39, 230), width=max(1, int(unit * 0.28)))
    # Subtle collar and center seam give the low-poly shirt a tailored surface
    # cue at normal playback scale while preserving each character's palette.
    shirt_light = tuple(min(255, int(v * 0.72 + 255 * 0.28)) for v in shirt) + (220,)
    collar_a = garment_point(-5.3, shoulder_y + 5.5)
    collar_tip = garment_point(0, shoulder_y + 9.0)
    collar_b = garment_point(5.3, shoulder_y + 5.5)
    d.line((collar_a, collar_tip, collar_b), fill=shirt_light,
           width=max(1, int(unit * 0.8)), joint="curve")
    seam_top = garment_point(0, shoulder_y + 9.5)
    seam_bottom = garment_point(0, hip_y - 7.5)
    d.line((seam_top, seam_bottom), fill=shirt_light,
           width=max(1, int(unit * 0.42)))
    garment_line = tuple(max(0, int(v * 0.72)) for v in shirt) + (210,)
    if outfit in ("shirt", "kurta", "kurti", "jacket", "hoodie"):
        # A narrow placket and tiny buttons make plain tops read as tailored
        # garments; all coordinates scale with the character's sprite size.
        placket_top = shoulder_y + (8.5 if outfit == "shirt" else 10.0)
        placket_bottom = min(hip_y - 5.5, placket_top + (10.0 if outfit == "shirt" else 14.0))
        p0 = garment_point(0.7, placket_top)
        p1 = garment_point(0.7, placket_bottom)
        d.line((p0, p1), fill=garment_line, width=max(1, int(unit * 0.42)))
        if outfit in ("shirt", "kurta", "kurti"):
            for button_y in (placket_top + 2.5, placket_top + 6.0, placket_top + 9.5):
                if button_y < placket_bottom:
                    bx, by = garment_point(-0.9, button_y)
                    br = max(1.0, unit * 0.48)
                    d.ellipse((bx - br, by - br, bx + br, by + br), fill=(246, 225, 174, 245))
        if outfit == "shirt":
            # Small chest pocket gives otherwise plain shirts a distinct cue.
            px, py = garment_point(-torso_width * 0.43, shoulder_y + 15.0)
            pw, ph = 3.1 * unit, 3.5 * unit
            d.line((px - pw, py - ph, px + pw, py - ph, px + pw, py + ph,
                    px - pw, py + ph, px - pw, py - ph), fill=garment_line,
                   width=max(1, int(unit * 0.45)), joint="curve")
    if female_dress:
        hem_y = 68.0 + body_shift
        left_hem = garment_point(-flare * 0.72, hem_y)
        right_hem = garment_point(flare * 0.72, hem_y)
        d.line((left_hem, right_hem), fill=shirt_light, width=max(1, int(unit * 0.65)))
    mx, my = face_point(0, hy + 7.5)
    if mouth and viseme == "closed":
        d.line((mx - 2.8 * unit, my, mx + 2.8 * unit, my),
               fill=(89, 42, 43, 255), width=max(1, int(unit * 0.6)))
    elif mouth:
        opening = {"surprised": 1.55, "laugh": 1.22, "sad": 0.8, "angry": 0.9}.get(expr, 1.0)
        profile_mouth = lk.get("mouth") or "smile"
        mw = (3.1 if profile_mouth == "grin" or expr == "laugh" else
              2.2 if profile_mouth == "smirk" else 2.6) * unit
        mh = (1.8 + mouth * (0.7 if profile_mouth != "grin" else 0.85)) * opening * unit
        if viseme == "round":
            mw, mh = mw * 0.72, mh * 1.08
        elif viseme == "wide":
            mw, mh = mw * 1.25, mh * 0.62
        elif viseme == "teeth":
            mw, mh = mw * 1.1, mh * 0.4
        # Keep the opening within the lower face even for strong surprise and
        # loud speech; the old multiplier could extend below the chin.
        mh = min(mh, 4.0 * unit)
        if expr == "surprised":
            d.ellipse((mx - mw * 0.78, my - mh, mx + mw * 0.78, my + mh),
                      fill=(75, 31, 39, 255), outline=(55, 38, 42, 255),
                      width=max(1, int(unit * 0.4)))
        elif profile_mouth == "smirk" and expr not in ("sad", "angry"):
            # Lift one corner so a resting smirk is visibly different from a smile.
            d.polygon(((mx - mw, my - mh * 0.25), (mx + mw, my - mh),
                       (mx + mw, my + mh * 0.75), (mx - mw, my + mh * 0.5)),
                      fill=(82, 35, 40, 255))
            d.line((mx - mw, my - mh * 0.25, mx + mw, my - mh),
                   fill=(55, 38, 42, 255), width=max(1, int(unit * 0.35)))
        else:
            d.ellipse((mx - mw, my - mh, mx + mw, my + mh), fill=(82, 35, 40, 255),
                      outline=(55, 38, 42, 255), width=max(1, int(unit * 0.35)))
            if expr == "laugh" and mouth > 1:
                tooth_h = max(1.0, mh * 0.34)
                d.rounded_rectangle((mx - mw * 0.62, my - mh * 0.68, mx + mw * 0.62,
                                     my - mh * 0.68 + tooth_h), radius=max(1, int(unit * 0.25)),
                                    fill=(255, 246, 224, 255))
    else:
        profile_mouth = lk.get("mouth") or "smile"
        if expr in ("sad", "angry"):
            d.arc((mx - 3.5 * unit, my - 0.5 * unit, mx + 3.5 * unit, my + 5.0 * unit),
                  195, 345, fill=(89, 42, 43, 255), width=max(1, int(unit * 0.7)))
        elif expr == "surprised":
            rr = max(1.5 * unit, 2.2 * unit)
            d.ellipse((mx - rr, my - rr * 1.25, mx + rr, my + rr * 1.25),
                      fill=(78, 34, 40, 255), outline=(55, 38, 42, 255),
                      width=max(1, int(unit * 0.35)))
        elif expr in ("think", "sleep"):
            d.line((mx - 3.0 * unit, my + 0.7 * unit, mx + 3.0 * unit, my + 0.7 * unit),
                   fill=(89, 42, 43, 255), width=max(1, int(unit * 0.65)))
        elif profile_mouth == "smirk":
            d.line((mx - 3.2 * unit, my + 1.0 * unit, mx + 3.6 * unit, my - 1.2 * unit),
                   fill=(89, 42, 43, 255), width=max(1, int(unit * 0.7)))
        else:
            d.arc((mx - (4.4 if profile_mouth == "grin" else 3.5) * unit, my - 2 * unit,
                   mx + (4.4 if profile_mouth == "grin" else 3.5) * unit, my + 4 * unit), 5, 175,
                  fill=(89, 42, 43, 255), width=max(1, int(unit * 0.55)))
    if hold:
        # Reuse the same recognizable props as the vector renderer, projected
        # at the solved hand position instead of replacing everything by a box.
        from held_props import draw_held
        hpt = arm_pts[1 if side >= 0 else -1][2]
        def prop_point(x, y):
            return garment_point(x, y, hpt[2] if len(hpt) > 2 else 0.0)
        def prop_ellipse(x, y, rx, ry, color, outline=(53, 42, 39), **kwargs):
            a, b = prop_point(x - rx, y - ry), prop_point(x + rx, y + ry)
            d.ellipse((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])),
                      fill=color, outline=outline, width=max(1, int(unit * 0.4)))
        draw_held(d, prop_point, prop_ellipse, unit, hold, hpt[:2], side, accent, (53, 42, 39))
        x, y = prop_point(hpt[0], hpt[1])
        d.ellipse((x - 1.1 * unit, y - 1.7 * unit, x + 1.1 * unit, y + 0.6 * unit),
                  fill=skin, outline=tuple(int(v * 0.7) for v in skin), width=max(1, int(unit * 0.3)))
    # A restrained warm contour separates the low-poly silhouette from bright backgrounds.
    alpha = img.getchannel("A")
    edge = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(3)),
                               alpha.filter(ImageFilter.MinFilter(3)))
    a = np.asarray(img, dtype=np.uint8).copy()
    edge_a = np.asarray(edge, dtype=np.uint8).astype(np.float32) / 255.0
    shade = (1.0 - 0.38 * edge_a)[..., None]
    a[..., :3] = np.clip(a[..., :3].astype(np.float32) * shade, 0, 255).astype(np.uint8)
    img = Image.fromarray(a, "RGBA")
    return img, width / 2.0, 112.0 * base_unit
