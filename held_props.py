"""Shared CPU-drawn handheld props, anchored by the caller's coordinate transform."""
import math


def draw_held(d, P, ell, u, item, hand, side, accent, outline):
    """Something held in the hand, drawn at the hand (in the character's own units)."""
    hx, hy = hand
    w1 = max(1, int(0.5 * u))

    def box(x0, y0, x1, y1):
        a, b = P(x0, y0), P(x1, y1)
        return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]
    if item in ("cup", "glass"):
        col = (250, 250, 250) if item == "cup" else (200, 230, 250, 200)
        d.rounded_rectangle(box(hx - 2.6, hy - 6.5, hx + 2.6, hy + 0.5), radius=1.2 * u * 2, fill=col,
                            outline=outline, width=w1)
        if item == "cup":
            d.arc(box(hx + 1.8, hy - 5, hx + 4.6, hy - 1.5), 270, 90, fill=outline, width=w1)
            d.ellipse(box(hx - 2.2, hy - 7, hx + 2.2, hy - 5.6), fill=(120, 70, 40))
    elif item in ("book", "letter"):
        if item == "book":
            # A visible cover and inset pages make this read as a book at preview
            # size, while keeping the whole prop anchored to the character's hand.
            left, top, right, bottom = hx - 5.2, hy - 8.5, hx + 5.2, hy + 0.5
            d.rounded_rectangle(box(left, top, right, bottom), radius=max(1, u), fill=accent,
                                outline=outline, width=w1)
            d.rectangle(box(hx - 3.8, top + 1.4, right - 1.2, bottom - 1.3), fill=(250, 247, 226),
                        outline=outline, width=w1)
            d.line([P(hx - 4.3, top + 0.5), P(hx - 4.3, bottom - 0.5)], fill=outline, width=w1)
            for row in (top + 3.2, top + 4.6, top + 6.0):
                d.line([P(hx - 2.9, row), P(right - 2.1, row)], fill=(110, 125, 150), width=w1)
        else:
            d.rectangle(box(hx - 4.5, hy - 6, hx + 4.5, hy + 0.5), fill=(250, 250, 240),
                        outline=outline, width=w1)
    elif item == "phone":
        d.rounded_rectangle(box(hx - 1.8, hy - 6, hx + 1.8, hy + 0.5), radius=0.8 * u * 2, fill=(40, 40, 50),
                            outline=outline, width=w1)
        d.rectangle(box(hx - 1.2, hy - 5.2, hx + 1.2, hy - 0.4), fill=(120, 190, 240))
    elif item == "ball":
        ell(hx, hy - 3.5, 3.6, 3.6, (230, 70, 60))
        d.arc(box(hx - 3.6, hy - 5, hx + 3.6, hy - 2), 0, 180, fill=(255, 255, 255), width=w1)
    elif item == "bag":
        d.rounded_rectangle(box(hx - 4, hy, hx + 4, hy + 8), radius=1.5 * u * 2, fill=accent, outline=outline,
                            width=w1)
        d.arc(box(hx - 2.5, hy - 2.5, hx + 2.5, hy + 2), 180, 360, fill=outline, width=w1)
    elif item == "flower":
        d.line([P(hx, hy + 1), P(hx, hy - 9)], fill=(60, 150, 70), width=max(1, int(0.8 * u)))
        for a in range(0, 360, 72):
            r = math.radians(a)
            ell(hx + 1.6 * math.cos(r), hy - 10 + 1.6 * math.sin(r), 1.3, 1.3, (240, 90, 140), outline=None)
        ell(hx, hy - 10, 0.9, 0.9, (250, 210, 60), outline=None)
    elif item == "pillow":
        d.rounded_rectangle(box(hx - 6, hy - 5, hx + 6, hy + 2), radius=2 * u * 2, fill=(250, 250, 250),
                            outline=outline, width=w1)
    elif item == "plate":
        ell(hx, hy - 1, 5.5, 1.6, (250, 250, 250))
        ell(hx, hy - 2, 2.5, 1.2, (230, 150, 60), outline=None)
    elif item == "umbrella":
        d.line([P(hx, hy + 1), P(hx, hy - 18)], fill=outline, width=max(1, int(0.8 * u)))
        d.pieslice(box(hx - 10, hy - 24, hx + 10, hy - 12), 180, 360, fill=accent, outline=outline, width=w1)


