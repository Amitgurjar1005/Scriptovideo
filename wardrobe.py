"""Explicit, persistent costume changes without changing character identity."""
import re


CHANGE_VERB = re.compile(r"\b(?:chang(?:e|es|ed|ing)\s+into|put(?:s|ting)?\s+on)\b|पहन(?:ा|ी|े)(?=$|[\s।॥,.!?])", re.I)
_GARMENTS = {"shirt": "shirt", "jacket": "jacket", "hoodie": "hoodie", "kurta": "kurta",
             "kurti": "kurti", "dress": "dress", "saree": "saree", "frock": "frock",
             "शर्ट": "shirt", "कमीज": "shirt", "जैकेट": "jacket", "कुर्ता": "kurta",
             "कुर्ती": "kurti", "साड़ी": "saree", "फ्रॉक": "frock"}
_COLORS = {"red": "red", "blue": "blue", "green": "green", "yellow": "yellow", "white": "white",
           "black": "black", "pink": "pink", "purple": "purple", "orange": "orange",
           "लाल": "red", "नीला": "blue", "नीली": "blue", "हरी": "green", "हरा": "green",
           "पीली": "yellow", "पीला": "yellow", "सफेद": "white", "काली": "black", "काला": "black"}


def infer_change(text):
    """Conservative English/Hindi change cues; descriptions/negations do not change outfits."""
    if not CHANGE_VERB.search(text) or re.search(r"\b(?:not|never|don't|didn't|will|would|might|should)\b|नहीं", text, re.I):
        return None
    words = re.findall(r"[a-z]+|[\u0900-\u0963\u0966-\u097F]+", text.lower())
    garment = next((_GARMENTS[w] for w in words if w in _GARMENTS), None)
    color = next((_COLORS[w] for w in words if w in _COLORS), None)
    if not garment:
        return None
    return "outfit=" + garment + (", shirt=" + color if color else "")


def parse_change(text, palette, outfits):
    if text.strip().lower() == "reset":
        return {"reset": True}
    changes = {}
    for token in re.split(r"[,\s]+", text.strip().lower()):
        if not token:
            continue
        key, sep, value = token.partition("=")
        if not sep or key not in ("shirt", "pants", "accent", "outfit", "hat"):
            raise ValueError("Use wear outfit=jacket, shirt=red, pants=blue, hat=none or wear reset")
        if key == "outfit":
            if value not in outfits:
                raise ValueError("Unsupported outfit: " + value)
            changes[key] = value
        elif key == "hat" and value in ("none", "off", "no"):
            changes[key] = None
        elif value in palette:
            changes[key] = palette[value]
        elif re.fullmatch(r"#?[0-9a-f]{6}", value):
            value = value.lstrip("#")
            changes[key] = tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
        else:
            raise ValueError("Unsupported clothing color: " + value)
    if not changes:
        raise ValueError("Clothing change is empty")
    return changes


def apply_change(character, changes):
    result = dict(character, look=dict(character.get("look") or {}))
    for key, value in changes.items():
        if key == "outfit":
            result["look"]["outfit"] = value
        else:
            result[key] = value
    return result
