"""
writer - "Write with AI" using a FREE service (no account, no key, no subscription).

Uses Pollinations.ai's free text service (the same free service that paints the AI backgrounds). Free limit:
about 1 reply every 45 seconds per network - the app waits by itself. The topic is sent to Pollinations.
If the service is down or busy, an offline template (templates.py) is filled in with the topic instead, so the
button always gives a usable script.
Optional: a free key from enter.pollinations.ai in POLLINATIONS_KEY removes the waiting.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import templates

URL = "https://text.pollinations.ai/"

KINDS = {
    "story": "a short story told by a narrator, with characters who speak in quotes (\"...\", said Ravi)",
    "dialogue": "a dialogue script: one line per speaker in the form NAME: line, with a few narrator lines",
    "poem": "a children's poem or nursery rhyme with 2-4 verses of 4 short rhyming lines each, verses separated "
            "by a blank line",
    "lesson": "a short educational cartoon for children: a teacher explains the topic to two kids (Minu and Ravi), "
              "using counting (one, two, three...), 'A for Apple' letters, or naming objects and animal sounds "
              "when they fit the topic",
}
FALLBACK_TEMPLATE = {"story": "story", "dialogue": "dialogue", "poem": "poem", "lesson": "counting"}

SYSTEM = ("You write scripts for a tool that turns plain text into animated cartoon videos with voices. "
          "Write only the script: no markdown, no notes, no emojis. First line: a short title, then a blank line. "
          "Characters can be: man, woman, boy, girl, grandpa, grandma, officer, teacher, doctor, shopkeeper, guard, "
          "dog, cat - make clear who is who from names and words. Show feelings with words like wow, sorry, haha, "
          "hmm, yay and short directions in brackets like (smiles) (waves) (jumps) (dances) (claps). Places come from "
          "the narration (at most 4). You may add sound cues on their own line like 'SFX: birds chirping'. "
          "Short, spoken-aloud sentences, suitable for children and families.")


def _ask(prompt, timeout=90):
    headers = {"User-Agent": "Mozilla/5.0"}
    if os.environ.get("POLLINATIONS_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["POLLINATIONS_KEY"]
    u = URL + urllib.parse.quote(prompt) + "?" + urllib.parse.urlencode(
        {"system": SYSTEM, "seed": int(time.time()) % 100000, "private": "true"})
    with urllib.request.urlopen(urllib.request.Request(u, headers=headers), timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def write_script(topic, kind="story", language="English", length="short", progress=print):
    """Returns (script_text, source) where source is 'ai' or 'template'."""
    topic = (topic or "").strip()
    if not topic:
        raise RuntimeError("Type a topic first, for example: why we should not park in front of a gate")
    words = {"short": "about 120-180 words", "medium": "about 250-350 words", "long": "about 450-600 words"}.get(
        length, "about 150 words")
    prompt = "Write %s about: %s. Language: %s. Length: %s." % (KINDS.get(kind, KINDS["story"]), topic, language, words)
    last = None
    waited = 0
    for attempt in range(4):
        try:
            text = _ask(prompt).strip()
            text = re.sub(r"^```\w*\n|\n```$", "", text).strip()
            if text.startswith("{") and '"error"' in text[:200]:
                raise ValueError(text[:200])
            if len(text) > 40:
                return text, "ai"
            last = "empty reply"
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                pass
            last = "HTTP %s %s" % (e.code, body[:160])
            m = re.search(r"wait (\d+) seconds", body)
            if e.code in (402, 429) and waited < 100:
                w = int(m.group(1)) + 2 if m else 46
                progress("Free AI allows 1 reply every 45 seconds - waiting %ds..." % w)
                time.sleep(w)
                waited += w
                continue
            break                      # other errors: the service is down - use the template
        except Exception as e:
            last = str(e)
            time.sleep(2)
    progress("Free AI writer is not available right now (%s) - using a template with your topic instead" % last)
    return templates.fill(FALLBACK_TEMPLATE.get(kind, "story"), topic), "template"
