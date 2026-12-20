"""
understand - read a normal script or story and turn it into the cartoon script format.

Handles:
  * dialogue lines           RAVI: Hello!        Ravi - Hello!
  * screenplay style         RAVI            (name alone on a line, speech on the next lines)
                             Hello!
  * scene headings           INT. OFFICE - DAY   /  Scene 2: At the park  /  ## Park
  * stories with quotes      "Hello," said Ravi. She smiled. "Let's go to the park."
  * stage directions         (Ravi waves)  [Priya laughs]
and works out characters (man / woman / boy / girl / grandpa / grandma / officer), the background of
each scene, and feelings / actions for each line. Lines already in cartoon format are kept as they are.
"""
import re

from cartoon import BACKGROUNDS, EXPRESSIONS, ACTIONS, TYPES

# ----------------------------------------------------------------------------- vocab
TYPE_WORDS = [
    ("officer", r"officer|police|cop|inspector|constable|guard|warden|sergeant|traffic|enforcement|havaldar"),
    ("grandma", r"grandma|granny|grandmother|dadi|nani|aaji|ammamma|paati|grandmom"),
    ("grandpa", r"grandpa|grandfather|dada|nana|dadu|ajoba|thatha|grandad|granddad"),
    ("girl", r"girl|daughter|beti|little sister|chhoti|baby girl|princess"),
    ("boy", r"\bboy|\bson\b|beta|little brother|chhotu|kid\b|baby boy"),
    ("woman", r"\bmom\b|mother|mummy|mumma|mama\b|\bmaa\b|aunty|auntie|aunt\b|mrs\b|\bms\b|miss\b|madam|ma'am|lady|"
              r"woman|wife|sister|didi|bhabhi|queen|teacher madam|nurse|mrs\."),
    ("man", r"\bdad\b|father|papa|daddy|uncle|\bmr\b|mr\.|\bsir\b|\bman\b|husband|brother|bhaiya|bhai|king|"
            r"doctor|driver|shopkeeper|manager|boss|chacha|mama ji"),
]
FEMALE_NAMES = set("""priya minu meena neha pooja puja anita sita gita geeta radha riya ria anjali kavya kavita sunita
asha usha lata maya nisha divya shreya sneha simran aisha ayesha fatima zara sara sarah emma olivia mary anna lisa
sophia mia emily jessica ananya aditi isha khushi pari diya tanya rani lakshmi parvati sana nina tina rina sonia
anu manju rekha shalini swati jyoti preeti deepa seema reena kiran anushka""".split())
MALE_NAMES = set("""ravi raj rahul amit rohan arjun vikram suresh ramesh mahesh rajesh mohan sohan karan aman
aryan vivek ajay vijay sanjay manoj anil sunil deepak ashok kumar ram shyam krishna gopal hari arun varun tarun
nikhil akash sahil yash dev om aditya ishaan kabir rehan imran salman khan ali ahmed john james david michael tom
sam max jack peter paul mark chintu bunty pappu raju golu monu sonu tinku chotu bablu""".split())
HINDI_TYPES = [("officer", "पुलिस|हवलदार|अफसर|अधिकारी|इंस्पेक्टर"), ("grandma", "दादी|नानी"),
               ("grandpa", "दादा|नाना|दादाजी|नानाजी"), ("girl", "बेटी|गुड़िया|लड़की"), ("boy", "बेटा|लड़का|छोटू"),
               ("woman", "माँ|मां|मम्मी|माता|आंटी|दीदी|भाभी|मैडम|बहन|पत्नी|श्रीमती"),
               ("man", "पापा|पिताजी|पिता|अंकल|भैया|भाई|सर|पति|श्रीमान|चाचा|मामा")]
TYPE_WORDS = TYPE_WORDS + HINDI_TYPES
KID_WORDS = r"little|kid|child|children|school ?(boy|girl)|student|toddler|baby|\b([3-9]|1[0-4])[- ]years?[- ]old"

SCENE_WORDS = [
    ("hospital", r"hospital|clinic|\bward\b|operation theat|अस्पताल|दवाखाना"),
    ("busstop", r"bus stop|bus station|bus stand|बस स्टॉप|बस अड्डा"),
    ("kitchen", r"kitchen|cooking|stove|रसोई"),
    ("restaurant", r"restaurant|\bcafe\b|café|canteen|dhaba|\bhotel\b|eatery|रेस्टोरेंट|ढाबा|होटल"),
    ("shop", r"\bshop\b|\bstore\b|supermarket|grocery|kirana|दुकान"),
    ("beach", r"beach|\bsea\b|seaside|ocean|समुद्र|बीच"),
    ("forest", r"forest|jungle|\bwoods\b|जंगल"),
    ("village", r"village|\bfarm\b|\bfields?\b|countryside|गाँव|गांव|खेत"),
    ("parking", r"parking|car park|garage|पार्किंग"),
    ("classroom", r"school|class ?room|\bclass\b|college|teacher|lesson|exam|स्कूल|कक्षा|विद्यालय"),
    ("office", r"office|\bdesk\b|meeting|company|\bbank\b|work ?place|cabin|reception|ऑफिस|दफ़्तर|दफ्तर"),
    ("home", r"\bhome\b|\bhouse\b|living room|bedroom|\bghar\b|sofa|dining|घर"),
    ("park", r"\bpark\b|garden|playground|picnic|\blawn\b|river|पार्क|बगीचा|मैदान"),
    ("street", r"street|\broad\b|market|bazaar|traffic|footpath|sidewalk|signal|crossing|outside|सड़क|सडक|बाज़ार|बाजार"),
    ("city", r"\bcity\b|\btown\b|downtown|\bmall\b|station|airport|plaza|शहर"),
    ("night", r"\bnight\b|midnight|\bmoon\b|\bstars\b|dark sky|bed ?time|रात"),
]
MOVE = r"(went|go|goes|going|came|come|reached|arrived|walked|ran|drove|at|in|inside|into|to|near|outside|later|that|next|back)"

FEEL = [
    ("laugh", r"\b(ha(ha)+|he(he)+|lol|funny|joke|laughs?|laughing|laughed|giggl\w*)\b"),
    ("angry", r"\b(angry|angrily|furious|how dare|shut up|stop it|enough|annoyed|"
              r"scold\w*|mad at|nonsense)\b|!!"),
    ("sad", r"\b(sorry|sad|sadly|cry|cries|crying|cried|tears?|miss you|lost|unfortunately|alas|upset|"
            r"worried|worry|sigh\w*|unhappy|poor me|hurt)\b"),
    ("surprised", r"\b(wow|whoa|what\?|really\?|oh no|oh my|surprised|shocked|gasp\w*|unbelievable|"
                  r"no way|can't believe|cannot believe)\b|\?!|!\?"),
    ("think", r"\b(hmm+|maybe|perhaps|let me think|i think|i wonder|wonder\w*|think\w*|idea|thought|"
              r"not sure|confus\w*)\b"),
    ("happy", r"\b(yay|great|wonderful|lovely|awesome|amazing|happy|happily|glad|thank you|thanks|love|"
              r"good morning|welcome|nice|excellent|congrat\w*|smil\w*|beautiful|perfect|hurray|hooray|"
              r"excited|exciting|cute|fun|of course|yes!)\b"),
]
FEEL += [("laugh", "हाहा|हा हा|हँस|हंस|मज़ाक|मजाक"), ("angry", "गुस्सा|गुस्से|चुप रहो|बस करो|बदतमीज़"),
         ("sad", "माफ़|माफ|दुख|दुःख|रो रहा|रो रही|रोने|उदास|अफ़सोस|अफसोस|चिंता"),
         ("surprised", "वाह|अरे|क्या\\?|सच में|हैरान|ओह"), ("think", "हम्म|शायद|सोच|लगता है"),
         ("happy", "खुश|धन्यवाद|शुक्रिया|बधाई|बढ़िया|अच्छा|सुंदर|प्यार|स्वागत")]
ACT = [
    ("wave", r"\b(hello|hi|hey|bye|goodbye|good ?bye|namaste|namaskar|see you|welcome|waves?|waving|waved|"
             r"rais\w* (his |her |a )?hand|hand up)\b"),
    ("jump", r"\b(yay|hurray|hooray|yippee|woohoo|jumps?|jumping|jumped|hops?|we did it|we won)\b"),
    ("point", r"^look\b|\b(look at|look over|look there|over there|see that|this way|that way|points?|pointing|"
              r"pointed|there it is)\b"),
]
SAY = (r"said|says|say|asked|asks|replied|replies|shouted|shouts|whispered|whispers|cried|cries|called|"
       r"exclaimed|answered|added|told|laughed|yelled|smiled|explained|continued|began|agreed|sighed|giggled")
HEADER = re.compile(r"^\s*(title|language|narrator|character|scene)\s*:", re.I)
NOT_NAMES = {"scene", "int", "ext", "note", "title", "the", "a", "an", "and", "but", "then", "so", "he", "she",
             "they", "we", "i", "it", "you", "narrator", "voice", "voiceover", "vo", "setting", "location",
             "time", "day", "night", "morning", "evening", "later", "cut", "fade", "end", "chapter", "act", "part",
             "step", "q", "a", "answer", "question", "example", "tip", "moral", "summary", "intro", "outro",
             "this", "that", "there", "here", "when", "after", "before", "one", "once", "suddenly", "meanwhile",
             "characters", "character", "cast", "visual", "visuals", "camera", "shot", "music", "sfx", "sound",
             "moral", "lesson", "duration", "genre", "theme", "audio", "caption", "subtitle", "transition",
             "description", "background", "on-screen text", "text", "dialogue", "action", "voice over", "voiceover"}


ACT += [("wave", "नमस्ते|नमस्कार|अलविदा|हैलो|हेलो|फिर मिलेंगे"), ("jump", "जीत गए|हुर्रे|यिप्पी"),
        ("point", "देखो|वो देखो|उधर|इधर देखो")]


def _first(rules, text):
    low = text.lower()
    for name, pat in rules:
        if re.search(pat, low):
            return name
    return None


def _all(rules, text):
    low = text.lower()
    return [n for n, p in rules if re.search(p, low)]


def _scene_for(text):
    low = text.lower()
    if re.search(r"\b(outside|in front of|out of)\b", low):
        outdoor = [n for n in _all(SCENE_WORDS, low) if n in ("street", "park", "parking", "city", "night")]
        return outdoor[0] if outdoor else "street"
    return _first(SCENE_WORDS, text)


def _clean_name(n):
    n = re.sub(r"\(.*?\)", "", n)
    n = re.sub(r"[^\w\u0900-\u097F .'-]", "", n, flags=re.U).strip(" .-'")
    return " ".join(n.split()).upper()


def _valid_name(n):
    if not n or len(n) > 30:
        return False
    words = n.lower().split()
    if len(words) > 3 or words[0] in NOT_NAMES:
        return False
    return not re.match(r"^\d", n)


# ----------------------------------------------------------------------------- main
def understand(text):
    """Return (cartoon_script_text, notes). Keeps explicit cartoon lines, infers the rest."""
    _prose.last = None
    raw_lines = text.replace("\r", "").split("\n")
    explicit_chars = {}
    out_header, body = [], []        # body: list of ("scene", bg) / ("line", speaker|None, text, tags)
    title = None
    notes = []
    pending = {}                     # stage-direction tags waiting for a character's next line
    cur_scene = None
    cast_mode = False
    cast_desc = {}                   # name -> description from a CHARACTERS list
    has_explicit_scene = any(re.match(r"^\s*scene\s*:", l, re.I) for l in raw_lines)
    context = {}                     # name -> text around it (for he/she guessing)
    all_text_low = text.lower()

    # pre-pass: title as first short line followed by a blank line
    nonblank = [i for i, l in enumerate(raw_lines) if l.strip()]
    if nonblank:
        i0 = nonblank[0]
        first = raw_lines[i0].strip().lstrip("#").strip()
        nxt_blank = i0 + 1 >= len(raw_lines) or not raw_lines[i0 + 1].strip()
        if (len(first.split()) <= 9 and ":" not in first and not re.search(r"[\"“”]", first)
                and not first.endswith((".", "?", "!")) and nxt_blank
                and not re.match(r"^(INT|EXT)\b", first) and not first.isupper() or
                re.match(r"^\s*title\s*:", raw_lines[i0], re.I)):
            if not re.match(r"^\s*title\s*:", raw_lines[i0], re.I) and not HEADER.match(raw_lines[i0]):
                title = first
                raw_lines[i0] = ""

    def add_scene(bg, desc="", force=False):
        nonlocal cur_scene
        if bg and (bg != cur_scene or force):
            last = next((it for it in reversed(body) if it[0] in ("scene", "line", "scene_raw")), None)
            if last is not None and last[0] == "scene":      # empty scene before this one: replace it
                last[1], last[2] = bg, desc
            else:
                body.append(["scene", bg, desc])
            cur_scene = bg

    def add_desc(d):
        """Visual / stage notes describe the current scene: keep them for the AI background."""
        for it in reversed(body):
            if it[0] == "scene":
                it[2] = (it[2] + ". " + d).strip(". ") if it[2] else d
                return
            if it[0] == "scene_raw":
                return

    def add_line(speaker, txt, extra_tags=()):
        txt = " ".join(txt.split())
        tags = list(extra_tags)
        # stage directions inside the line: (smiles) [waves] *laughs*
        for d in re.findall(r"[\(\[\*]([^\)\]\*]{1,60})[\)\]\*]", txt):
            tags += _all(FEEL, d)[:1] + _all(ACT, d)
        txt = re.sub(r"[\(\[]([^\)\]]{1,60})[\)\]]|\*([^\*]{1,60})\*", " ", txt)
        txt = " ".join(txt.split()).strip(" -")
        if txt.endswith(","):
            txt = txt[:-1] + "."
        if speaker:
            tags += pending.pop(speaker, [])
            if not any(t in EXPRESSIONS for t in tags):
                f = _first(FEEL, txt)
                if f:
                    tags.append(f)
            for a in _all(ACT, txt):
                if a not in tags:
                    tags.append(a)
        if not txt and not tags:
            return
        if cur_scene is None:
            add_scene(_scene_for(" ".join(raw_lines)) or "park")
        body.append(("line", speaker, txt, tags))

    i = 0
    n = len(raw_lines)
    while i < n:
        line = raw_lines[i].strip()
        i += 1
        if not line:
            continue
        line = _strip_md(line)
        if not WORDY.search(line):
            continue
        # section headings used by AI-written scripts: CHARACTERS:, Visual:, Voiceover:, Music:, Moral: ...
        sec = re.match(r"^([A-Za-z][A-Za-z /'-]{1,30}?)\s*(?:\(([^)]*)\))?\s*[:\-–—]\s*(.*)$", line) or \
            re.match(r"^([A-Za-z][A-Za-z /'-]{1,30}?)\s*$", line)
        key = sec.group(1).strip().lower() if sec else ""
        rest = (sec.group(sec.lastindex) if sec and sec.lastindex and sec.lastindex >= 2 else "").strip() if sec else ""
        if sec and re.match(r"^(\d+\.?\s*)?(characters?|cast|main characters|character list|people|starring)$", key):
            cast_mode = True
            if rest:
                _cast_entry(rest, cast_desc)
            continue
        if cast_mode:
            if _cast_entry(line, cast_desc):
                continue
            cast_mode = False
        if sec and re.match(r"^(visuals?|camera|shot|action|description|scene description|background|animation|"
                            r"stage directions?|direction|setting description|frame|image|screen)$", key):
            d = rest or ""
            who = re.match(r"^([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)", d)
            tags = _all(FEEL, d)[:1] + _all(ACT, d)
            if who and tags:
                pending.setdefault(_clean_name(who.group(1)), []).extend(tags)
            bg = _scene_for(d)
            if cur_scene is None:             # a scene heading wins over words in the visual notes
                add_scene(bg or "park", d)
            elif d:
                add_desc(d)
            continue
        if sec and re.match(r"^(music|sfx|sound|sound effects?|audio cue|on[- ]screen text|text on screen|caption|"
                            r"subtitle|title card|duration|length|genre|theme|tone|target audience|audience|style|"
                            r"logline|synopsis|summary|notes?|cut to|fade in|fade out|transition|end|the end|"
                            r"runtime|format|age group|video length|time)$", key):
            continue
        if sec and re.match(r"^(voice ?over|vo|v\.o|narration|narrator|audio|voice)$", key):
            if rest and re.match(r"^[a-z]{2,3}-[A-Z]{2}-\w+Neural$", rest):
                out_header.append("narrator: " + rest)
            elif rest:
                add_line(None, rest.strip(" \"“”"))
            continue
        if sec and key in ("moral", "lesson", "message", "moral of the story") and rest:
            add_line(None, rest.strip(" \"“”"))
            continue
        # explicit cartoon headers
        m = HEADER.match(line)
        if m:
            key = m.group(1).lower()
            val = line.split(":", 1)[1].strip()
            if key == "scene":
                bg = val.split(",")[0].strip().lower()
                if bg not in BACKGROUNDS:
                    bg = _scene_for(val) or "park"
                body.append(("scene_raw", "scene: " + ", ".join([bg] + [p.strip() for p in val.split(",")[1:]])))
                cur_scene = bg
            elif key == "character":
                nm = _clean_name(val.split(",")[0])
                explicit_chars[nm] = line
            elif key == "title":
                title = val
            elif key == "narrator" and not re.match(r"^[a-z]{2,3}-[A-Z]{2}-\w+Neural$", val):
                add_line(None, val)
            else:
                out_header.append(line)
            continue
        # scene headings
        m = re.match(r"^(?:#+\s*|(?:INT|EXT|I/E|INT/EXT)[.\s]+|(?:scene|location|setting|place)\s*\d*\s*[:.\-–]?\s*)(.*)$",
                     line, re.I)
        if m and (line.startswith("#") or re.match(r"^(INT|EXT|I/E|INT/EXT)[.\s]", line, re.I) or
                  re.match(r"^(scene|location|setting|place)\b", line, re.I)):
            heading = m.group(1)
            bg = _scene_for(heading) or _scene_for(line)
            if re.search(r"night", line, re.I) and bg not in ("home", "office", "classroom"):
                bg = "night"
            desc = re.sub(r"^\s*\d+\s*[:.\-–]?\s*", "", heading).strip(" -–:.")
            desc = re.sub(r"\s*-\s*(DAY|NIGHT|MORNING|EVENING|CONTINUOUS|LATER)\s*$", lambda mm: ", " + mm.group(1).lower(),
                          desc, flags=re.I)
            add_scene(bg or (cur_scene or "park"), desc if len(desc) > 2 else "", force=True)
            continue
        # stage direction on its own line: (Ravi waves)  [Priya enters, smiling]
        m = re.match(r"^[\(\[](.+)[\)\]]$", line)
        if m:
            d = m.group(1)
            who = re.match(r"^([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)", d)
            tags = _all(FEEL, d)[:1] + _all(ACT, d)
            if who and tags:
                pending.setdefault(_clean_name(who.group(1)), []).extend(tags)
            bg = _scene_for(d)
            if bg and re.search(MOVE, d, re.I):
                add_scene(bg, d)
            continue
        # NAME: text   /  NAME - text
        m = re.match(r"^([A-Za-zऀ-ॿ][\wऀ-ॿ .'()-]{0,34}?)\s*(?::|\s[-–—]\s)\s*(.+)$", line)
        if m and _valid_name(_clean_name(m.group(1))) and not re.search(r"[\"“]", m.group(1)):
            nm = _clean_name(m.group(1))
            if nm in ("NARRATOR", "NARRATION", "VOICEOVER", "VO", "V.O"):
                add_line(None, m.group(2))
            else:
                paren = re.search(r"\((.*?)\)", m.group(1))
                add_line(nm, m.group(2), (_all(FEEL, paren.group(1))[:1] + _all(ACT, paren.group(1))) if paren else ())
                context.setdefault(nm, "")
            continue
        # screenplay: NAME on its own line (caps), speech on following lines
        if (line.isupper() and len(line.split()) <= 3 and re.match(r"^[A-Z][A-Z .'()-]*$", line)
                and i < n and raw_lines[i].strip()):
            nm = _clean_name(line)
            if _valid_name(nm):
                speech, tags = [], []
                while i < n and raw_lines[i].strip():
                    s = raw_lines[i].strip()
                    pm = re.match(r"^\((.+)\)$", s)
                    if pm:
                        tags += _all(FEEL, pm.group(1))[:1] + _all(ACT, pm.group(1))
                    else:
                        speech.append(s)
                    i += 1
                add_line(nm, " ".join(speech), tags)
                context.setdefault(nm, "")
                continue
        # prose, maybe with quotes
        _prose(line, add_line, add_scene, context, notes, lambda: cur_scene)

    # ------------------------------------------------------------------ characters
    speakers = []
    for item in body:
        if item[0] == "line" and item[1] and item[1] not in speakers:
            speakers.append(item[1])
    for nm in speakers:
        # collect context: sentences that mention the name
        pat = re.compile(r"[^.!?\n]*\b%s\b[^.!?\n]*[.!?]?(?:\s+[^.!?\n]*[.!?])?" % re.escape(nm.title()), re.I)
        context[nm] = " ".join(pat.findall(text))
    votes = {nm: {"f": 0, "m": 0, "kid": 0} for nm in speakers}
    scene_members, scene_bg, prev = [], cur_scene, None
    groups = []
    for item in body + [("scene", None)]:
        if item[0] in ("scene", "scene_force", "scene_raw"):
            if scene_members:
                groups.append((scene_bg, scene_members))
            scene_members, prev = [], None
            scene_bg = item[1] if item[0] != "scene_raw" else item[1].split(":", 1)[1].split(",")[0].strip()
            continue
        _, sp, txt, _t = item
        if not sp:
            continue
        low = txt.lower()
        if sp not in scene_members:
            scene_members.append(sp)
        if prev and prev != sp:
            if re.search(r"\b(ma'?am|madam|miss|didi|aunty|auntie|mom|mummy|maa|mother|sister|lady|bhabhi)\b", low):
                votes[prev]["f"] += 1
            if re.search(r"\b(sir|uncle|bhaiya|papa|dad|daddy|father|brother|mister)\b", low):
                votes[prev]["m"] += 1
            if re.search(r"\b(papa|dad|daddy|father|mom|mummy|mother|maa)\b|पापा|मम्मी|माँ", low):
                votes[prev]["kid"] -= 3
            if re.search(r"\b(beta|my child|little one|kids?|son|my boy)\b", low):
                votes[prev]["kid"] += 1
        if re.search(r"\b(children|kids|students|class|boys and girls)\b", low):
            for o in scene_members:
                if o != sp:
                    votes[o]["kid"] += 1
            sp_kidvote = sp
            votes[sp]["kid"] -= 5          # the one talking to the children is the adult
        prev = sp
    for bg, members in groups:
        if bg == "classroom" and any(re.search(r"teacher|sir|madam|ma'?am", m.lower()) for m in members):
            for o in members:
                if not re.search(r"teacher|sir|madam|ma'?am|principal", o.lower()):
                    votes[o]["kid"] += 1
    lines_out = []
    if title:
        lines_out.append("title: " + title)
    lines_out += out_header
    auto_cycle = ["man", "woman", "boy", "girl"]
    auto_i = 0
    for nm in speakers:
        if nm in explicit_chars:
            lines_out.append(explicit_chars[nm])
            continue
        ctype = _type_from_desc(cast_desc.get(nm, "")) or _guess_type(nm, context.get(nm, ""), votes.get(nm))
        if not ctype:
            ctype = auto_cycle[auto_i % len(auto_cycle)]
            auto_i += 1
            notes.append("Could not tell what %s is; using %s" % (nm, ctype))
        lines_out.append("character: %s, %s" % (nm, ctype))
    for nm, l in explicit_chars.items():
        if nm not in speakers:
            lines_out.append(l)
    lines_out.append("")

    # ------------------------------------------------------------------ body
    for item in body:
        if item[0] == "scene":
            if item[1]:
                desc = re.sub(r"[|\n]", " ", item[2] or "").strip()
                lines_out += ["", "scene: " + item[1] + (" | " + desc[:240] if desc else "")]
        elif item[0] == "scene_raw":
            lines_out += ["", item[1]]
        else:
            _, sp, txt, tags = item
            tag_s = " ".join("(%s)" % t for t in dict.fromkeys(tags))
            who = sp if sp else "NARRATOR"
            lines_out.append(("%s: %s %s" % (who, tag_s, txt)).replace("  ", " ").rstrip())
    result = re.sub(r"\n{3,}", "\n\n", "\n".join(lines_out)).strip() + "\n"
    if not speakers:
        notes.append("No speaking characters found - the whole script is read by the narrator.")
    return result, notes


WORDY = re.compile(r"[A-Za-z0-9\u0900-\u097F]")


def _strip_md(line):
    line = re.sub(r"^\s*(#+|[-*•>]+|\d+[.)])\s+", "", line)      # headings, bullets, numbered lists
    line = re.sub(r"^\s*[-*•>]+\s*", "", line)
    line = line.replace("**", "").replace("__", "")
    line = re.sub(r"\*\s*\(([^*()]+)\)\s*\*", r"(\1)", line)       # *(smiles)* -> (smiles)
    line = re.sub(r"(?<!\w)\*([^*()]+)\*(?!\w)", r"(\1)", line)    # *smiles* -> (smiles)
    line = re.sub(r"^\s*\[(scene|int|ext)", r"\1", line, flags=re.I)
    return line.strip()


def _cast_entry(line, cast_desc):
    """'Ravi - a 35 year old father', 'Minu (8): his daughter', 'Grandma: kind old lady'"""
    m = re.match(r"^([A-Za-z\u0900-\u097F][\w\u0900-\u097F .']{0,30}?)\s*(?:\(([^)]*)\))?\s*(?:[:,\-–—]\s*(.*))?$", line)
    if not m:
        return False
    name = _clean_name(m.group(1))
    desc = " ".join(x for x in (m.group(2), m.group(3)) if x)
    if not _valid_name(name) or (not desc and len(name.split()) > 2):
        return False
    if not desc and not re.match(r"^[A-Z\u0900-\u097F]", m.group(1)):
        return False
    cast_desc[name] = desc
    return True


def _type_from_desc(desc):
    if not desc:
        return None
    low = desc.lower()
    t = _first(TYPE_WORDS, low)
    age = re.search(r"\b(\d{1,2})\b", low)
    age = int(age.group(1)) if age else None
    female = bool(re.search(r"\b(she|her|woman|girl|lady|mother|mom|daughter|wife|sister|grandma|aunt|female)\b", low)) \
        or t in ("woman", "girl", "grandma")
    male = bool(re.search(r"\b(he|his|man|boy|father|dad|son|husband|brother|grandpa|uncle|male)\b", low)) \
        or t in ("man", "boy", "grandpa", "officer")
    if t in ("officer", "grandma", "grandpa"):
        return t
    if age is not None and age >= 60:
        return "grandma" if female and not male else "grandpa"
    kid = (age is not None and age < 15) or bool(re.search(KID_WORDS, low)) or t in ("boy", "girl")
    if t in ("girl", "boy") and not (age and age >= 15):
        return t
    if female or male:
        if kid:
            return "girl" if female and not male else "boy"
        return "woman" if female and not male else "man"
    return t


def _guess_type(name, ctx, votes=None):
    votes = votes or {"f": 0, "m": 0, "kid": 0}
    low_name = name.lower()
    t = _first(TYPE_WORDS, low_name)
    if t in ("officer", "grandma", "grandpa", "girl", "boy", "woman", "man"):
        return t
    if re.search(r"teacher|principal|doctor|nurse|manager|boss|owner|clerk|customer|stranger|neighbo", low_name):
        if votes["f"] > votes["m"]:
            return "woman"
        if votes["m"] > votes["f"]:
            return "man"
    first = low_name.split()[0]
    ctx_low = ctx.lower()
    # what the story calls them: "Ravi's daughter Minu", "Minu, a little girl"
    near = re.findall(r"(?:%s)[^.!?]{0,40}|[^.!?]{0,40}(?:%s)" % (re.escape(first), re.escape(first)), ctx_low)
    near_t = _first(TYPE_WORDS, " ".join(near)) if near else None
    he = len(re.findall(r"\b(he|him|his|himself)\b", ctx_low))
    she = len(re.findall(r"\b(she|her|hers|herself)\b", ctx_low))
    female = None
    if votes["f"] > votes["m"]:
        female = True
    elif votes["m"] > votes["f"]:
        female = False
    elif first in FEMALE_NAMES:
        female = True
    elif first in MALE_NAMES:
        female = False
    elif she > he:
        female = True
    elif he > she:
        female = False
    adult = re.search(r"%s(?:'s| and (?:his|her))\s+(?:little\s+|young\s+)?(daughter|son|kids|children|wife|husband|"
                      r"baby|family)" % re.escape(first), ctx_low)
    kid = not adult and ((bool(re.search(KID_WORDS, " ".join(near))) if near else False) or votes["kid"] > 0)
    if near_t in ("officer", "grandma", "grandpa", "girl", "boy"):
        return near_t
    if near_t in ("woman", "man") and female is None:
        female = near_t == "woman"
    if female is None:
        return None
    if kid:
        return "girl" if female else "boy"
    return "woman" if female else "man"


QUOTE = re.compile(r"[\"“]([^\"”]{1,400})[\"”]")


def _prose(line, add_line, add_scene, context, notes, cur_scene):
    """A story line: narration plus maybe quoted speech with 'said NAME' attribution."""
    # scene change from narration ("They went to the park", "That night...")
    narration_only = QUOTE.sub(" ", line)
    bg = _scene_for(narration_only)
    if bg and (re.search(r"\b" + MOVE + r"\b", narration_only, re.I) or bg == "night"):
        add_scene(bg, narration_only.strip()[:200])
    if not QUOTE.search(line):
        add_line(None, line)
        return
    pos = 0
    last_speaker = getattr(_prose, "last", None)
    for m in QUOTE.finditer(line):
        before = line[pos:m.start()]
        after_full = line[m.end():]
        nxt = QUOTE.search(after_full)
        after = after_full[:nxt.start()] if nxt else after_full
        speaker = None
        # "...," said Ravi / Ravi said, "..." / Ravi: "..."
        sm = re.match(r"^\s*,?\s*(?:%s)\s+([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)" % SAY, after) or \
            re.match(r"^\s*,?\s*([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)\s+(?:%s)" % SAY, after) or \
            re.search(r"([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)\s+(?:%s)[^\"“]{0,30}[,:]?\s*$" % SAY, before) or \
            re.search(r"([A-Z][\w'-]*)\s*:\s*$", before)
        if sm and _valid_name(_clean_name(sm.group(1))):
            speaker = _clean_name(sm.group(1))
        # "said the officer" / "the old man said"
        if not speaker:
            tm = re.search(r"(?:%s)\s+(?:the|his|her|my)\s+([a-z]+(?:\s[a-z]+)?)" % SAY, after) or \
                re.search(r"(?:the|his|her|my)\s+([a-z]+(?:\s[a-z]+)?)\s+(?:%s)" % SAY, before + " " + after[:40])
            if tm and any(re.search(p, tm.group(1)) for _, p in TYPE_WORDS):
                speaker = _clean_name(tm.group(1))
        pm = re.search(r"\b(he|she)\s+(?:%s)|(?:%s)\s+(he|she)\b" % (SAY, SAY), before + " " + after)
        if not speaker and pm:
            pron = (pm.group(1) or pm.group(2)).lower()
            cands = [c for c in re.findall(r"\b([A-Z][a-z'-]+)\b", before)
                     if _valid_name(c.upper()) and c.lower() not in ("papa", "mama", "look")]
            for c in reversed(cands):
                fem = c.lower() in FEMALE_NAMES or bool(re.search(r"grandma|mom|mother|aunt|mrs|girl", c.lower()))
                mal = c.lower() in MALE_NAMES or bool(re.search(r"grandpa|dad|father|uncle|mr|boy", c.lower()))
                if (pron == "she" and not mal) or (pron == "he" and not fem):
                    speaker = _clean_name(c)
                    break
            speaker = speaker or last_speaker
        # narration before the quote (without the attribution)
        nb = re.sub(r"([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)\s+(?:%s)[^\"“]{0,30}[,:]?\s*$" % SAY, "", before).strip(" ,:")
        if pos == 0 and len(nb.split()) > 3:
            add_line(None, nb)
        stage = (after[:60] + " " + before[-60:]) if speaker else ""
        tags = (_all(FEEL, stage)[:1] + _all(ACT, stage)) if stage else []
        add_line(speaker, m.group(1), tags)
        if speaker:
            last_speaker = speaker
        pos = m.end()
    rest = line[pos:]
    rest = re.sub(r"^\s*,?\s*(?:%s)\s+[A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?[^.!?]*[.!?]?" % SAY, "", rest)
    rest = re.sub(r"^\s*,?\s*[A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?\s+(?:%s)[^.!?]*[.!?]?" % SAY, "", rest)
    rest = re.sub(r"^\s*,?\s*(?:he|she|they)\s+(?:%s)[^.!?]*[.!?]?" % SAY, "", rest, flags=re.I)
    if len(rest.split()) > 3:
        add_line(None, rest.strip())
    _prose.last = last_speaker
