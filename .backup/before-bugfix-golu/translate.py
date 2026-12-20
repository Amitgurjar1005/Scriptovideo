"""
translate - cartoon scripts between English, Hindi and other Indian languages
(Marathi, Bengali, Gujarati, Tamil, Telugu, Kannada, Malayalam, Urdu).

Only the spoken text (and the title) is translated; names, scenes and (feelings) stay as they are.
Uses Google's free endpoint when it answers, otherwise MyMemory (free, ~5000 characters a day without an
account). Both are online services: the text being translated is sent to them. Results are cached in
.cache/translations.json so the same line is never translated twice.
"""
import json
import os
import re
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, ".cache", "translations.json")
_cache = None
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
# the letters each language is written in (Marathi shares Devanagari with Hindi)
SCRIPTS = {"hi": "\u0900-\u097F", "mr": "\u0900-\u097F", "bn": "\u0980-\u09FF", "gu": "\u0A80-\u0AFF",
           "ta": "\u0B80-\u0BFF", "te": "\u0C00-\u0C7F", "kn": "\u0C80-\u0CFF", "ml": "\u0D00-\u0D7F",
           "pa": "\u0A00-\u0A7F", "ur": "\u0600-\u06FF"}
NAMES = {"en": "English", "hi": "Hindi", "mr": "Marathi", "bn": "Bengali", "gu": "Gujarati", "ta": "Tamil",
         "te": "Telugu", "kn": "Kannada", "ml": "Malayalam", "pa": "Punjabi", "ur": "Urdu"}
LETTER = re.compile(r"[A-Za-z%s]" % "".join(sorted(set(SCRIPTS.values()))))
NON_LATIN = re.compile(r"[%s]" % "".join(sorted(set(SCRIPTS.values()))))


def detect_lang(text):
    """en, hi, bn, gu, ta, te, kn, ml, pa or ur - from the letters used (Devanagari counts as Hindi)."""
    letters = LETTER.findall(text)
    if not letters:
        return "en"
    best, best_n = "en", sum(1 for c in letters if c.isascii())
    for code, rng in SCRIPTS.items():
        if code == "mr":
            continue
        n = len(re.findall("[%s]" % rng, "".join(letters)))
        if n > best_n:
            best, best_n = code, n
    return best if best != "en" and best_n / len(letters) > 0.3 else "en"


def _load():
    global _cache
    if _cache is None:
        try:
            with open(CACHE, encoding="utf-8") as f:
                _cache = json.load(f)
        except Exception:
            _cache = {}
    return _cache


def _save():
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    tmp = CACHE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_cache, f, ensure_ascii=False)
    os.replace(tmp, CACHE)


def _looks_right(text, tgt):
    if not text:
        return False
    if tgt in SCRIPTS:
        letters = LETTER.findall(text)
        own = re.findall("[%s]" % SCRIPTS[tgt], text)
        return bool(letters) and len(own) / len(letters) > 0.3
    return not NON_LATIN.search(text)


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _google(text, src, tgt):
    data = _get("https://translate.googleapis.com/translate_a/single?" + urllib.parse.urlencode(
        {"client": "gtx", "sl": src, "tl": tgt, "dt": "t", "q": text}))
    return "".join(p[0] for p in data[0] if p and p[0])


def _mymemory(text, src, tgt):
    d = _get("https://api.mymemory.translated.net/get?" + urllib.parse.urlencode(
        {"q": text, "langpair": "%s|%s" % (src, tgt), "mt": "1"}))
    if d.get("quotaFinished"):
        raise RuntimeError("the free daily translation limit is used up - try again tomorrow, "
                           "or write the script in the video language")
    best = d.get("responseData", {}).get("translatedText", "")
    if _looks_right(best, tgt):
        return best
    for m in d.get("matches") or []:   # translation memory sometimes returns another language: pick a good one
        if _looks_right(m.get("translation", ""), tgt):
            return m["translation"]
    return best


_google_ok = [True]


def translate_text(text, src, tgt):
    text = text.strip()
    if not text or src == tgt:
        return text
    cache = _load()
    key = "%s|%s|%s" % (src, tgt, text)
    if key in cache:
        return cache[key]
    out, err = None, None
    for attempt in range(3):
        try:
            if _google_ok[0]:
                try:
                    out = _google(text, src, tgt)
                except Exception:
                    _google_ok[0] = False      # blocked here: stop trying it for this run
            if not _looks_right(out, tgt):
                out = _mymemory(text, src, tgt)
            if _looks_right(out, tgt):
                break
        except RuntimeError:
            raise
        except Exception as e:
            err = e
        time.sleep(1.5 * (attempt + 1))
    if not _looks_right(out, tgt):
        raise RuntimeError("Could not translate \"%s\" (%s). Check the internet connection." % (text[:50], err))
    out = out.replace("&#39;", "'").replace("&quot;", '"').replace("&amp;", "&")
    cache[key] = out
    _save()
    return out


LINE = re.compile(r"^(\s*)([^:\n]{1,40}?)(\s*:\s*)((?:\([a-z]+\)\s*)*)(.*)$")
KEEP_KEYS = ("language", "narrator", "character", "scene", "voice", "style", "music", "sfx")


def translate_script(cartoon_text, tgt, progress=print):
    """Translate the spoken parts of a cartoon-format script into tgt (en, hi, ta, ...)."""
    src = detect_lang(cartoon_text)
    if src == tgt:
        return cartoon_text, False
    lines = cartoon_text.split("\n")
    todo = []
    for i, l in enumerate(lines):
        m = LINE.match(l)
        if not m:
            continue
        key, rest = m.group(2).strip().lower(), (m.group(4) + m.group(5)).strip()
        if key in KEEP_KEYS and not (key == "narrator" and not re.match(r"^[a-z]{2,3}-[A-Z]{2}-\w+Neural$", rest)):
            continue
        if re.sub(r"\([a-z]+\)", "", rest).strip():
            todo.append(i)
    progress("Translating %d lines from %s to %s..." % (len(todo), NAMES.get(src, src), NAMES.get(tgt, tgt)))
    for i in todo:
        m = LINE.match(lines[i])
        rest = m.group(4) + m.group(5)
        tags = re.findall(r"\([a-z]+\)", rest)              # (happy) (wave) stay in English, in front
        speech = " ".join(re.sub(r"\([a-z]+\)", " ", rest).split())
        tag_s = " ".join(tags) + " " if tags else ""
        lines[i] = m.group(1) + m.group(2) + m.group(3) + tag_s + translate_text(speech, src, tgt)
    return "\n".join(lines), True
