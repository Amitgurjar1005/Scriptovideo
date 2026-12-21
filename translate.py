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
import tempfile
import threading
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, ".cache", "translations.json")
_cache = None
_cache_lock = threading.RLock()
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
# the letters each language is written in (Marathi shares Devanagari with Hindi)
SCRIPTS = {"hi": "\u0900-\u097F", "mr": "\u0900-\u097F", "bn": "\u0980-\u09FF", "gu": "\u0A80-\u0AFF",
           "ta": "\u0B80-\u0BFF", "te": "\u0C00-\u0C7F", "kn": "\u0C80-\u0CFF", "ml": "\u0D00-\u0D7F",
           "pa": "\u0A00-\u0A7F", "ur": "\u0600-\u06FF"}
NAMES = {"en": "English", "hi": "Hindi", "mr": "Marathi", "bn": "Bengali", "gu": "Gujarati", "ta": "Tamil",
         "te": "Telugu", "kn": "Kannada", "ml": "Malayalam", "pa": "Punjabi", "ur": "Urdu"}
LETTER = re.compile(r"[A-Za-z%s]" % "".join(sorted(set(SCRIPTS.values()))))
NON_LATIN = re.compile(r"[%s]" % "".join(sorted(set(SCRIPTS.values()))))
MARATHI_MARKERS = re.compile(
    r"(?<![\u0900-\u097F])(?:आहे|आहेत|आहात|नाही|नाहीत|म्हणाला|म्हणाली|म्हणतात|कुठे|इथे|तिथे|"
    r"आम्ही|तुम्ही|माझं|माझी|माझे|शाळेत|घरात|करतो|करते|जातो|जाते|येतो|येते|घरी)(?![\u0900-\u097F])")
HINDI_MARKERS = re.compile(
    r"(?<![\u0900-\u097F])(?:और|है|हैं|था|थी|थे|मैं|तुम|आप|वह|यह|क्या|नहीं|हाँ|गया|गई|आया|आई|"
    r"लिया|किया|घर|बच्चा|किताब)(?![\u0900-\u097F])")


def detect_lang(text):
    """Detect supported language from script, with common Marathi markers for Devanagari text."""
    if MARATHI_MARKERS.search(text):
        return "mr"
    if HINDI_MARKERS.search(text):
        return "hi"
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
    with _cache_lock:
        if _cache is None:
            try:
                with open(CACHE, encoding="utf-8") as f:
                    loaded = json.load(f)
                _cache = loaded if isinstance(loaded, dict) else {}
            except (OSError, ValueError, TypeError):
                _cache = {}
        return _cache


def _save():
    # Callers may translate concurrently. A unique same-directory temporary file
    # keeps writes atomic without letting two threads overwrite the same .tmp file.
    with _cache_lock:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="translations-", suffix=".tmp", dir=os.path.dirname(CACHE))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(_cache, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, CACHE)
        finally:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass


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
    # The "translation memory" answers are sentences other people once saved; for short everyday lines
    # they are often from a different context ("What do you want from us?" -> "if you don't do it, how
    # can I"). The machine translation (created-by MT!) follows the actual sentence: prefer it.
    for m in d.get("matches") or []:
        if str(m.get("created-by", "")).upper().startswith("MT") and _looks_right(m.get("translation", ""), tgt):
            return m["translation"]
    if _looks_right(best, tgt):
        return best
    for m in d.get("matches") or []:   # translation memory sometimes returns another language: pick a good one
        if _looks_right(m.get("translation", ""), tgt):
            return m["translation"]
    return best


_google_ok = [True]
_quota_left = [True]


def translate_text(text, src, tgt):
    text = text.strip()
    if not text or src == tgt:
        return text
    cache = _load()
    key = "mt2|%s|%s|%s" % (src, tgt, text)           # mt2: picked with the machine-translation preference
    old_key = "%s|%s|%s" % (src, tgt, text)
    with _cache_lock:
        if key in cache:
            return cache[key]
        if old_key in cache and not _quota_left[0]:    # daily limit reached earlier in this run
            return cache[old_key]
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
            with _cache_lock:
                old_translation = cache.get(old_key)
            if old_translation:                        # daily limit reached: the older translation will do
                _quota_left[0] = False
                return old_translation
            raise
        except Exception as e:
            err = e
        time.sleep(1.5 * (attempt + 1))
    if not _looks_right(out, tgt):
        raise RuntimeError("Could not translate \"%s\" (%s). Check the internet connection." % (text[:50], err))
    out = out.replace("&#39;", "'").replace("&quot;", '"').replace("&amp;", "&")
    with _cache_lock:
        cache[key] = out
        _save()
    return out


END_MARK = re.compile(r"[?!]+$")


def fix_punctuation(src, out):
    """Keep a question / exclamation at the end: "What?!" -> "क्या" becomes "क्या?!"."""
    m = END_MARK.search(src.strip().strip("\"'”’ "))
    if not m or END_MARK.search(out.strip().strip("\"'”’ ")):
        return out
    return re.sub(r"[\s।.]*$", "", out) + m.group(0)


# Hindi verbs agree with the speaker: "I eat" is खाता हूँ (he) / खाती हूँ (she). The free translation
# guesses, so lines that a character says about themselves (with मैं) are corrected to their gender.
_E = r"(?=[\s,!?।.\"]|$)"
HI_MALE = [(r"रही(\s+(?:हूँ|हूं|थी))", r"रहा\1"), (r"(\S+)ती(\s+(?:हूँ|हूं))", r"\1ता\2"),
           (r"(\S+)ती(\s+थी)", r"\1ता\2"), (r"गई(\s+(?:हूँ|हूं|थी))", r"गया\1"), (r"गयी(\s+(?:हूँ|हूं|थी))", r"गया\1"),
           (r"(\S*[ूऊ][ँं])गी" + _E, r"\1गा"), (r"(रहा|ता|गया)\s+थी" + _E, r"\1 था"),
           (r"(सकती|पाती|चाहती)" + _E, None)]
HI_FEMALE = [(r"रहा(\s+(?:हूँ|हूं|था))", r"रही\1"), (r"(\S+)ता(\s+(?:हूँ|हूं))", r"\1ती\2"),
             (r"(\S+)ता(\s+था)", r"\1ती\2"), (r"गया(\s+(?:हूँ|हूं|था))", r"गई\1"),
             (r"(\S*[ूऊ][ँं])गा" + _E, r"\1गी"), (r"(रही|ती|गई)\s+था" + _E, r"\1 थी")]
I_WORD = re.compile(r"(?:^|[\s,\"“])मैं(?=[\s,!?।.]|$)")
MALE_TYPES = {"man", "boy", "grandpa", "officer", "doctor", "shopkeeper", "guard", "dog", "ghost"}
FEMALE_TYPES = {"woman", "girl", "grandma", "teacher", "cat"}


def fix_gender(text, male):
    """Change first-person verb endings in sentences with मैं to the speaker's gender (Hindi)."""
    # clauses: only the part that says मैं is about the speaker ("मैं बता रहा हूँ, वह घर गया था")
    parts = re.split(r"((?<=[!?।.,;])\s+|\s+(?:और|लेकिन|पर|क्योंकि|जबकि|तो)\s+)", text)
    rules = HI_MALE if male else HI_FEMALE
    out = []
    for p in parts:
        if I_WORD.search(p):
            for pat, sub in rules:
                if sub is None:
                    p = re.sub(pat, lambda m: {"सकती": "सकता", "पाती": "पाता", "चाहती": "चाहता"}[m.group(1)], p)
                else:
                    p = re.sub(pat, sub, p)
        out.append(p)
    return "".join(out)


LINE = re.compile(r"^(\s*)([^:\n]{1,40}?)(\s*:\s*)((?:\([a-z]+\)\s*)*)(.*)$")
KEEP_KEYS = ("language", "narrator", "character", "scene", "voice", "style", "music", "sfx", "stage")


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
    gender = {}                                         # NAME -> True (male) / False (female)
    for l in lines:
        cm = re.match(r"^\s*character\s*:\s*([^,]+),\s*([a-z]+)", l, re.I)
        if cm:
            t = cm.group(2).lower()
            if t in MALE_TYPES or t in FEMALE_TYPES:
                gender[cm.group(1).strip().upper()] = t in MALE_TYPES
    for i in todo:
        m = LINE.match(lines[i])
        rest = m.group(4) + m.group(5)
        tags = re.findall(r"\([a-z]+\)", rest)              # (happy) (wave) stay in English, in front
        speech = " ".join(re.sub(r"\([a-z]+\)", " ", rest).split())
        tag_s = " ".join(tags) + " " if tags else ""
        out = fix_punctuation(speech, translate_text(speech, src, tgt))
        who = m.group(2).strip().upper()
        if tgt == "hi" and who in gender:
            out = fix_gender(out, gender[who])
        lines[i] = m.group(1) + m.group(2) + m.group(3) + tag_s + out
    return "\n".join(lines), True
