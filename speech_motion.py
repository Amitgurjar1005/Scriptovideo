"""CPU-only mouth-shape hints within TTS word boundaries.

These are spelling-based approximations, not phoneme recognition. Word timings
anchor motion to real speech; the measured audio envelope always gates silence.
Missing timings preserve the existing amplitude-driven animation.
"""
import math
import unicodedata


def word_shapes(text):
    shapes = []
    for char in str(text).lower():
        if char in "mbpमबप":
            shape = "closed"
        elif char in "ouउऊओऔुूोौ":
            shape = "round"
        elif char in "eiइईएिीे":
            shape = "wide"
        elif char in "fvफव":
            shape = "teeth"
        elif char.isalpha() or char in "ाऐै":
            shape = "open"
        else:
            continue
        if not shapes or shapes[-1] != shape:
            shapes.append(shape)
    return shapes


def timed_visemes(words, levels, fps):
    """Return one bounded mouth-shape hint per frame, or [] without word timing."""
    if levels is None or not words:
        return []
    if fps <= 0:
        raise ValueError("fps must be positive")
    result = [None] * len(levels)
    for start, end, text in words:
        if not math.isfinite(start) or not math.isfinite(end) or end <= start:
            continue
        shapes = word_shapes(unicodedata.normalize("NFC", text))
        if not shapes:
            continue
        first = max(0, math.ceil(start * fps))
        last = min(len(result), math.ceil(end * fps))
        for frame in range(first, last):
            phase = max(0, min(len(shapes) - 1, int((frame / fps - start) / (end - start) * len(shapes))))
            if levels[frame] > 0:
                result[frame] = shapes[phase]
    return result
