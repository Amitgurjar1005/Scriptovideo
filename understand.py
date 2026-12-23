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
from wardrobe import CHANGE_VERB, infer_change

# ----------------------------------------------------------------------------- vocab
TYPE_WORDS = [
    ("ghost", r"\bghosts?\b|\bbhoot|\bspirit\b|phantom|spooky friend"),
    ("officer", r"officer|police|cop|inspector|constable|warden|sergeant|traffic|enforcement|havaldar"),
    ("guard", r"\bguard|security|watchman|chowkidar|gatekeeper|attendant|valet"),
    ("doctor", r"doctor|\bdr\b|\bdr\.|physician|surgeon|dentist"),
    ("teacher", r"teacher|principal|ma'?am ji|tutor|madam ji|teacher madam"),
    ("shopkeeper", r"shopkeeper|shop owner|vendor|seller|grocer|cashier|kirana|dukandar|baniya|chaiwala|waiter"),
    ("grandma", r"grandma|granny|grandmother|dadi|nani|aaji|ammamma|paati|grandmom"),
    ("grandpa", r"grandpa|grandfather|dada|nana|dadu|ajoba|thatha|grandad|granddad"),
    ("girl", r"girl|daughter|beti|little sister|chhoti|baby girl|princess"),
    ("boy", r"\bboy|\bson\b|beta|little brother|chhotu|kid\b|baby boy"),
    ("woman", r"\bmom\b|mother|mummy|mumma|mama\b|\bmaa\b|aunty|auntie|aunt\b|mrs\b|\bms\b|miss\b|madam|ma'am|lady|"
              r"woman|wife|sister|didi|bhabhi|queen|nurse|mrs\."),
    ("man", r"\bdad\b|father|papa|daddy|uncle|\bmr\b|mr\.|\bsir\b|\bman\b|husband|brother|bhaiya|bhai|king|"
            r"driver|manager|boss|chacha|mama ji"),
    ("dog", r"\bdog\b|\bpuppy\b|doggy|\bkutta\b"),
    ("cat", r"\bcat\b|\bkitten\b|\bkitty\b|\bbilli\b"),
]
FEMALE_NAMES = set("""priya meera minu meena neha pooja puja anita sita gita geeta radha riya ria anjali kavya kavita sunita
asha usha lata maya nisha divya shreya sneha simran aisha ayesha fatima zara sara sarah emma olivia mary anna lisa
sophia mia emily jessica ananya aditi isha khushi pari diya tanya rani lakshmi parvati sana nina tina rina sonia
anu manju rekha shalini swati jyoti preeti deepa seema reena kiran anushka pinky pinki rinky dolly guddi munni chutki
sweety bubbly golden chinki gudiya babli rani mona sonali sonam payal pooja bindu chhaya meenu tara""".split())
MALE_NAMES = set("""chiku ravi raj rahul amit rohan arjun vikram suresh ramesh mahesh rajesh mohan sohan karan aman
aryan vivek ajay vijay sanjay manoj anil sunil deepak ashok kumar ram shyam krishna gopal hari arun varun tarun
nikhil akash sahil yash dev om aditya ishaan kabir rehan imran salman khan ali ahmed john james david michael tom
sam max jack peter paul mark chintu bunty pappu raju golu monu sonu tinku chotu bablu""".split())
HINDI_NAME_GENDER = {"मीरा": False, "चीकू": True, "चीकु": True}
HINDI_TYPES = [("ghost", "भूत|प्रेत"), ("officer", "पुलिस|हवलदार|अफसर|अधिकारी|इंस्पेक्टर"), ("guard", "चौकीदार|गार्ड"),
               ("doctor", "डॉक्टर|डाक्टर|वैद्य"), ("teacher", "शिक्षक|शिक्षिका|अध्यापक|मास्टर जी|टीचर"),
               ("shopkeeper", "दुकानदार|विक्रेता"), ("dog", "कुत्ता|कुत्ते|पिल्ला"), ("cat", "बिल्ली"), ("grandma", "दादी|नानी"),
               ("grandpa", "दादा|नाना|दादाजी|नानाजी"), ("girl", "बेटी|गुड़िया|लड़की"), ("boy", "बेटा|लड़का|छोटू"),
               ("woman", "माँ|मां|मम्मी|माता|आंटी|दीदी|भाभी|मैडम|बहन|पत्नी|श्रीमती"),
               ("man", "पापा|पिताजी|पिता|अंकल|भैया|भाई|सर|पति|श्रीमान|चाचा|मामा")]
TYPE_WORDS = TYPE_WORDS + HINDI_TYPES
ANIMAL_ENTITIES = (
    ("KITTEN", "cat", r"\b(?:cats?|kittens?|kitties)\b|बिल्ली(?:\s+का\s+बच्चा)?|बिल्लियाँ|बिल्लीयाँ"),
    ("PUPPY", "dog", r"\b(?:dogs?|puppies|puppy|doggies?)\b|कुत्ता|कुत्ते|पिल्ला|पिल्ले"),
    ("BIRD", "bird", r"\b(?:birds?)\b|चिड़िया|चिड़ियाँ|पक्षी"),
    ("DUCK", "duck", r"\b(?:ducks?)\b|बत्तख|बतख"),
)
ANIMAL_ENTITY_ALIASES = {name: pattern for name, _, pattern in ANIMAL_ENTITIES}
KID_WORDS = r"little|kid|child|children|school ?(boy|girl)|student|toddler|baby|\b([3-9]|1[0-4])[- ]years?[- ]old"

SCENE_WORDS = [
    ("hospital", r"hospital|clinic|\bward\b|operation theat|अस्पताल|दवाखाना"),
    ("busstop", r"bus stop|bus station|bus stand|बस स्टॉप|बस अड्डा"),
    ("bedroom", r"bedroom|bed ?room|शयनकक्ष|सोने का कमरा"),
    ("kitchen", r"kitchen|cooking|stove|रसोई"),
    ("restaurant", r"restaurant|\bcafe\b|café|canteen|dhaba|\bhotel\b|eatery|रेस्टोरेंट|ढाबा|होटल"),
    ("shop", r"\bshop\b|\bstore\b|supermarket|grocery|kirana|दुकान"),
    ("beach", r"beach|\bsea\b|seaside|ocean|समुद्र|बीच"),
    ("forest", r"forest|jungle|\bwoods\b|जंगल"),
    ("village", r"village|\bfarm\b|\bfields?\b|countryside|\bfort\b|castle|palace|battlefield|गाँव|गांव|खेत|किला|किले|महल"),
    ("parking", r"parking|car park|garage|पार्किंग"),
    ("classroom", r"school|class ?room|\bclass\b|college|teacher|lesson|exam|स्कूल|कक्षा|विद्यालय|शाळा|शाळेत"),
    ("office", r"office|\bdesk\b|meeting|company|\bbank\b|work ?place|cabin|reception|ऑफिस|दफ़्तर|दफ्तर"),
    ("home", r"\bhome\b|\bhouse\b|living room|bedroom|\bghar\b|sofa|dining|घर|घरी|घरात"),
    ("park", r"\bpark\b|garden|playground|picnic|\blawn\b|river|पार्क|बगीचा|मैदान|बाग|बागेत"),
    ("street", r"street|\broad\b|market|bazaar|traffic|footpath|sidewalk|signal|crossing|outside|सड़क|सडक|बाज़ार|बाजार"),
    ("city", r"\bcity\b|\btown\b|downtown|\bmall\b|station|airport|plaza|शहर"),
    ("night", r"\bnight\b|midnight|\bmoon\b|moonlight|moonlit|\bstars?\b|twinkl|dark sky|bed ?time|रात|चाँद|चंदा|तारे"),
]


def _whole_hindi(pat):
    """Hindi words in a pattern match only as whole words (so रात 'night' doesn't match inside घबराती)."""
    if "(" in pat:
        return pat
    out = []
    for alt in pat.split("|"):
        if re.search("[\u0900-\u097F]", alt):
            alt = "(?<![\u0900-\u097F])%s(?:ों|ें|े|ो)?(?![\u0900-\u097F])" % alt
        out.append(alt)
    return "|".join(out)


SCENE_WORDS = [(n, _whole_hindi(p)) for n, p in SCENE_WORDS]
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
HEADER = re.compile(r"^\s*(title|language|narrator|character|scene|style|music|sfx|stage)\s*:", re.I)
NOT_NAMES = {"scene", "int", "ext", "note", "title", "the", "a", "an", "and", "but", "then", "so", "he", "she",
             "they", "we", "i", "it", "you", "narrator", "voice", "voiceover", "vo", "setting", "location",
             "time", "day", "night", "morning", "evening", "later", "cut", "fade", "end", "chapter", "act", "part",
             "step", "q", "a", "answer", "question", "example", "tip", "moral", "summary", "intro", "outro",
             "this", "that", "there", "here", "when", "after", "before", "one", "once", "suddenly", "meanwhile",
             "characters", "character", "cast", "visual", "visuals", "camera", "shot", "music", "sfx", "sound",
             "moral", "lesson", "duration", "genre", "theme", "audio", "caption", "subtitle", "transition",
             "description", "background", "on-screen text", "text", "dialogue", "action", "voice over", "voiceover"}


ACT += [("dance", r"\b(dance|dances|dancing|danced|let's dance)\b|नाच"),
        ("clap", r"\b(clap\w*|applau\w*|well done|bravo|good job|shabash)\b|ताली|शाबाश"),
        ("walk", r"\b(walks? (in|over|away|up|to|around|through|across|along)|walking|walked|let's go|come with me|follow me)\b|चलो|चलते हैं"),
        ("nod", r"\b(nods?|nodding|nodded|yes,? (sir|madam|ma'am)|okay|ok)\b|हाँ जी|ठीक है"),
        ("shake", r"\b(shakes? (his|her) head|no no|never|absolutely not)\b|नहीं नहीं"),
        ("wave", "नमस्ते|नमस्कार|अलविदा|हैलो|हेलो|फिर मिलेंगे"), ("jump", "जीत गए|हुर्रे|यिप्पी"),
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


def _scene_for(text, earliest=False):
    """earliest: the place word that comes first wins ("An Indian town ... walking towards school" -> city);
    used for Background lines, which name the main place first."""
    low = text.lower()
    if re.search(r"playground|play ground|sports ground|school ground|garden", low):
        return "park"                 # "school playground": outdoors, not the classroom
    if re.search(r"\b(outside|in front of|out of|entrance|gate|front yard|courtyard|exterior)\b", low) or (
            re.search(r"\bbuilding\b", low) and re.search(r"broken windows|trees|moon|sky|outside|old|haunted|abandoned",
                                                          low) and not re.search(r"inside|corridor|room|class|hall", low)):
        outdoor = [n for n in _all(SCENE_WORDS, low) if n in ("street", "park", "parking", "city", "night")]
        return outdoor[0] if outdoor else "street"
    if earliest:
        best = None
        for name, pat in SCENE_WORDS:
            m = re.search(pat, low)
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), name)
        return best[1] if best else None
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
EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\u2B00-\u2BFF"
                   "\uFE0F\u200D\u20E3]")
# speakers that mean "everybody": read by the narrator instead of becoming one odd character
GROUP_SPEAKERS = re.compile(r"^(all|all characters|everyone|everybody|all of them|all together|together|both|"
                            r"all kids|all children|kids|children|friends|all friends|crowd|class|students|sab|सब)$",
                            re.I)


def strip_emoji(text):
    """Emojis have no letters in our fonts (they show as empty boxes) and the voices read them out."""
    text = EMOJI.sub("", text)
    return re.sub(r"[ \t]{2,}", " ", text)


def understand(text, kind="auto"):
    """Return (cartoon_script_text, notes). Keeps explicit cartoon lines, infers the rest.
    kind: auto (detect), story, or poem."""
    text = strip_emoji(text)
    kind = (kind or "auto").lower()
    if kind == "poem" or (kind == "auto" and (re.search(r"^\s*style\s*:\s*poem\b", text, re.I | re.M)
                                               or looks_like_poem(text))):
        return understand_poem(text)
    text = re.sub(r"^\s*style\s*:.*$", "", text, flags=re.I | re.M)
    _prose.last = None
    raw_lines = text.replace("\r", "").split("\n")
    explicit_chars = {}
    out_header, body = [], []        # body: list of ("scene", bg) / ("line", speaker|None, text, tags)
    title = None
    notes = []
    pending = {}                     # stage-direction tags waiting for a character's next line
    cur_scene = None
    cast_mode = False
    music_cue = []                   # first Music: cue in the script -> music: mood
    cast_desc = {}                   # name -> description from a CHARACTERS list
    heading_guess = [False]          # the last scene heading named no place: its Background: line decides
    has_explicit_scene = any(re.match(r"^\s*scene\s*:", l, re.I) for l in raw_lines)
    context = {}                     # name -> text around it (for he/she guessing)
    all_text_low = text.lower()

    # pre-pass: title as first short line followed by a blank line
    nonblank = [i for i, l in enumerate(raw_lines) if l.strip()]
    if nonblank:
        i0 = nonblank[0]
        first = raw_lines[i0].strip().lstrip("#").strip()
        nxt = raw_lines[i0 + 1].strip() if i0 + 1 < len(raw_lines) else ""
        nxt_blank = i0 + 1 < len(raw_lines) and (not nxt or bool(re.match(
            r"^(story type|type|genre|category|duration|length|runtime|theme|moral|age group|target audience|"
            r"(main )?characters?|cast|scene\s*\d*|setting|logline|synopsis|summary)\b", nxt, re.I)))
        if (len(first.split()) <= 14 and ":" not in first and not re.search(r"[\"“”]", first)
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
        # A typed character declaration is executable metadata, not a prose
        # "Characters:" heading. Preserve every option before the cast-list
        # parser consumes it (otherwise preview/render silently lose overrides).
        declaration = re.match(r"^character\s*:\s*([^,]+),\s*([a-z]+)(?:\s*,.*)?$", line, re.I)
        if declaration and declaration.group(2).lower() in TYPES:
            explicit_chars[_clean_name(declaration.group(1))] = line
            cast_mode = False
            continue
        # section headings used by AI-written scripts: CHARACTERS:, Visual:, Voiceover:, Music:, Moral: ...
        sec = re.match(r"^([A-Za-z][A-Za-z /'-]{1,30}?)\s*(?:\(([^)]*)\))?\s*[:\-–—]\s*(.*)$", line) or \
            re.match(r"^([A-Za-z][A-Za-z /'-]{1,30}?)\s*$", line)
        key = sec.group(1).strip().lower() if sec else ""
        rest = (sec.group(sec.lastindex) if sec and sec.lastindex and sec.lastindex >= 2 else "").strip() if sec else ""
        if sec and re.match(r"^(\d+\.?\s*)?(characters?|cast|main characters|character list|people|starring|"
                            r"characters? in (?:this|the) scene|in (?:this|the) scene)$", key) and rest and \
                _name_list(rest):
            body.append(("cast", _name_list(rest)))
            continue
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
            bg = _scene_for(d, earliest=key == "background")
            if d and key in ("action", "stage directions", "stage direction", "direction", "animation"):
                body.append(("direction", d))
            if cur_scene is None:             # a scene heading wins over words in the visual notes
                add_scene(bg or "park", d)
            elif d:
                last = next((it for it in reversed(body) if it[0] in ("scene", "line", "scene_raw")), None)
                if bg and key == "background" and last is not None and last[0] == "scene" or \
                        bg and heading_guess[0] and last is not None and last[0] == "scene":
                    last[1] = bg              # "Background:" names the place better than the scene title
                    cur_scene = bg
                heading_guess[0] = False
                add_desc(d)
            continue
        if sec and key in ("music", "background music", "bgm", "score", "soundtrack"):
            if not music_cue:
                music_cue.append(_music_value(rest))
            continue
        if sec and re.match(r"^(sfx|sound|sound effects?|audio cue|sound effect|fx)$", key):
            names = _sfx_names(rest)
            if names:
                body.append(("sfx", names))
            continue
        if sec and re.match(r"^(music|sfx|sound|sound effects?|audio cue|on[- ]screen text|text on screen|caption|"
                            r"subtitle|title card|duration|length|genre|theme|tone|target audience|audience|style|"
                            r"logline|synopsis|summary|notes?|cut to|fade in|fade out|transition|end|the end|"
                            r"runtime|format|age group|video length|time|story type|type|category|episode|season|hashtags?|tags|"
                            r"keywords|thumbnail|rating|target age|video type|story genre|word count)$", key):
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
        # Compact character introductions belong in cast metadata, not a throwaway scene.
        protected_intro = re.sub(r"\b(Mr|Mrs|Ms|Dr|Prof)\.", r"\1<PERIOD>", line, flags=re.I)
        intro_parts = [part.replace("<PERIOD>", ".") for part in
                       re.split(r"(?<=[.!?])\s+(?=[A-Zऀ-ॿ])", protected_intro)]
        intros = []
        for part in intro_parts:
            cm = re.match(r"^([A-Zऀ-ॿ][\wऀ-ॿ .'-]{0,30}?)\s+(?:is|was)\s+(.+?)\s*[.!?।॥]*$", part)
            if not cm:
                intros = []
                break
            nm, desc = _clean_name(cm.group(1)), cm.group(2).strip()
            role_desc = re.sub(r"\b(?:his|her|their)\b", "", desc, flags=re.I)
            explicit_role = re.search(r"\b(?:boy|girl|man|woman|child|student|teacher|principal|mother|mom|"
                                      r"father|dad|daughter|son|sister|brother|grandma|grandmother|grandpa|"
                                      r"grandfather|aunt|uncle|doctor|officer|guard|shopkeeper|dog|cat)\b|"
                                      r"\b\d{1,2}[- ]year[- ]old\b", role_desc, re.I)
            if not _valid_name(nm) or not explicit_role or not _type_from_desc(role_desc, nm):
                intros = []
                break
            intros.append((nm, role_desc.strip()))
        if intros:
            cast_desc.update(intros)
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
            elif key == "sfx":
                body.append(("sfx", _sfx_names(val) or [val.lower()]))
            elif key == "stage":
                body.append(("stage_raw", line.strip()))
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
            heading_guess[0] = not bg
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
            names = _sfx_names(d, exact=False)
            if names:
                body.append(("sfx", names))
            body.append(("direction", d))
            continue
        # NAME: text   /  NAME - text
        m = re.match(r"^([A-Za-zऀ-ॿ][\wऀ-ॿ .'()-]{0,34}?)\s*(?::|\s[-–—]\s)\s*(.+)$", line)
        if m and _valid_name(_clean_name(m.group(1))) and not re.search(r"[\"“]", m.group(1)):
            nm = _clean_name(m.group(1))
            if nm in ("NARRATOR", "NARRATION", "VOICEOVER", "VO", "V.O") or GROUP_SPEAKERS.match(nm):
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
    self_type = {}
    scene_members, scene_bg, prev = [], cur_scene, None
    groups = []
    for item in body + [("scene", None)]:
        if item[0] in ("scene", "scene_force", "scene_raw"):
            if scene_members:
                groups.append((scene_bg, scene_members))
            scene_members, prev = [], None
            scene_bg = item[1] if item[0] != "scene_raw" else item[1].split(":", 1)[1].split(",")[0].strip()
            continue
        if item[0] != "line":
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
                votes[sp]["kid"] += 2              # the one who says "Mom!" / "Papa!" is the child
            if re.search(r"\b(beta|my child|little one|kids?|son|my boy)\b", low):
                votes[prev]["kid"] += 1
        mm = re.search(r"\b(?:i am|i'm|im)\s+(?:a|an|just a|only a|the)\s+((?:\w+[ \t]*){1,3})", low) or \
            re.search(r"मैं\s+(?:एक\s+)?(\S+(?:\s+\S+)?)\s+हूँ", txt)
        if mm:
            st_ = _first(TYPE_WORDS, mm.group(1))
            if st_ in ("ghost", "dog", "cat", "doctor", "officer", "guard", "shopkeeper", "teacher"):
                self_type.setdefault(sp, st_)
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
    declared_types = {}
    for name, declaration in explicit_chars.items():
        match = re.match(r"^\s*character\s*:\s*[^,]+,\s*([a-z]+)", declaration, re.I)
        if match:
            declared_types[name] = match.group(1).lower()
    animal_entities = _animal_entities(body, declared_types)
    lines_out = []
    if title:
        lines_out.append("title: " + title)
    lines_out += out_header
    if music_cue and not any(l.lower().startswith("music:") for l in out_header):
        lines_out.append("music: " + music_cue[0])
    auto_cycle = ["man", "woman", "boy", "girl"]
    auto_i = 0
    ctypes = {}
    for nm in speakers:
        if nm in explicit_chars:
            lines_out.append(explicit_chars[nm])
            continue
        desc = cast_desc.get(nm) or _cast_match(nm, cast_desc)
        ctype = _type_from_desc(desc, nm) or self_type.get(nm) or _guess_type(nm, context.get(nm, ""), votes.get(nm))
        if ctype in ("man", "woman") and not desc and nm not in self_type and (votes.get(nm) or {}).get("kid", 0) >= 0 \
                and not re.search(TYPE_ROLE_ADULT, nm.lower()) and _with_kids(nm, groups, votes, speakers):
            ctype = "boy" if ctype == "man" else "girl"   # one of a group of school friends
        v = votes.get(nm) or {}
        if ctype == "teacher" and v.get("m", 0) > v.get("f", 0):
            ctype = "man"                     # called "Sir": a male teacher / principal
        if not ctype:
            ctype = auto_cycle[auto_i % len(auto_cycle)]
            auto_i += 1
            notes.append("Could not tell what %s is; using %s" % (nm, ctype))
        lines_out.append("character: %s, %s" % (nm, ctype))
        ctypes[nm] = ctype
    for nm, kind in animal_entities.items():
        if nm not in speakers and nm not in explicit_chars:
            lines_out.append("character: %s, %s" % (nm, kind))
            ctypes[nm] = kind
    for nm, l in explicit_chars.items():
        if nm not in speakers:
            lines_out.append(l)
    lines_out.append("")

    # ------------------------------------------------------------------ body
    for nm, l in explicit_chars.items():
        mm = re.match(r"^\s*character\s*:\s*[^,]+,\s*([a-z]+)", l, re.I)
        if mm:
            ctypes.setdefault(nm, mm.group(1).lower())
    body = _add_stage(body, ctypes)
    extras = _scene_extras(body, speakers + [nm for nm in animal_entities if nm not in speakers], ctypes)
    for item in body:
        if item[0] == "scene":
            if item[1]:
                desc = re.sub(r"[|\n]", " ", item[2] or "").strip()
                more = "".join(", " + n for n in extras.get(id(item), []))
                lines_out += ["", "scene: " + item[1] + more + (" | " + desc[:240] if desc else "")]
        elif item[0] == "scene_raw":
            lines_out += ["", item[1]]
        elif item[0] == "sfx":
            lines_out += ["sfx: " + n for n in item[1]]
        elif item[0] == "stage":
            lines_out.append("stage: %s %s%s" % (item[1], item[2], (" " + item[3]) if item[3] else ""))
        elif item[0] == "stage_raw":
            lines_out.append(item[1])
        elif item[0] in ("direction", "cast"):
            continue
        else:
            _, sp, txt, tags = item
            tag_s = " ".join("(%s)" % t for t in dict.fromkeys(tags))
            who = sp if sp else "NARRATOR"
            lines_out.append(("%s: %s %s" % (who, tag_s, txt)).replace("  ", " ").rstrip())
    result = re.sub(r"\n{3,}", "\n\n", "\n".join(lines_out)).strip() + "\n"
    if not speakers:
        notes.append("No speaking characters found - the whole script is read by the narrator.")
    return result, notes


# ----------------------------------------------------------------------------- actions -> stage lines
# Narration and stage directions say what people do: "Golu is sleeping in his bedroom. His mother enters the
# room and walks towards his bed. She gently wakes him up." -> stage: GOLU sleep bed / MOTHER enter door /
# MOTHER walkto GOLU / MOTHER bend GOLU / GOLU wake. Works for any names; he/she/him/her are worked out.
MALE_T = {"man", "boy", "grandpa", "officer", "doctor", "shopkeeper", "guard", "dog", "ghost"}
ROLE_ALIASES = {
    "MOTHER": r"mother|mom|mommy|mummy|mum|maa|mama|ammi", "MOM": r"mother|mom|mommy|mummy|mum",
    "MUMMY": r"mother|mom|mommy|mummy|mum", "MAA": r"mother|mom|mummy|maa",
    "FATHER": r"father|dad|daddy|papa|pitaji", "DAD": r"father|dad|daddy|papa", "PAPA": r"father|dad|daddy|papa",
    "GRANDMA": r"grandma|grandmother|granny|dadi|nani", "GRANDPA": r"grandpa|grandfather|dada|nana",
    "TEACHER": r"teacher|sir|madam|ma'am", "PRINCIPAL": r"principal", "DOCTOR": r"doctor",
}
PROP_ALIAS = {"bed": "bed", "door": "door", "doorway": "door", "chair": "chair", "seat": "chair", "stool": "chair",
              "desk": "desk", "table": "desk", "blackboard": "board", "board": "board", "chalkboard": "board",
              "whiteboard": "board", "sofa": "sofa", "couch": "sofa", "bench": "bench"}
ITEM_ALIAS = {"cup": "cup", "mug": "cup", "tea": "cup", "coffee": "cup", "book": "book", "notebook": "book",
              "copy": "book", "phone": "phone", "mobile": "phone", "ball": "ball", "football": "ball",
              "bag": "bag", "schoolbag": "bag", "flower": "flower", "rose": "flower", "pillow": "pillow",
              "glass": "glass", "letter": "letter", "card": "letter", "plate": "plate", "umbrella": "umbrella"}
_OBJ = r"(?:the |a |an |his |her |their |its |some |my |your )?"
V_ENTER = re.compile(r"\b(enters?|entered|entering|comes? in(?:to|side)?|came in(?:to|side)?|walks? in(?:to)?|walked in(?:to)?|"
                     r"steps? in(?:to)?|stepped in(?:to)?|arrives?|arrived|opens? the door and comes)\b", re.I)
V_EXIT = re.compile(r"\b(leaves|left the|goes out|went out|walks? out|walked out|exits?|exited|runs? out|ran out)\b",
                    re.I)
V_SLEEP = re.compile(r"\b(sleeping|asleep|napping|snoring|sleeps)\b|\b(go(?:es)?|went|fell|falls?) (?:to sleep|asleep)\b|"
                     r"\b(?:lies?|lay|lying|is lying) (?:down )?(?:on|in) " + _OBJ + r"bed\b|\bin (?:his |her |the )?bed\b",
                     re.I)
V_WAKE_OBJ = re.compile(r"\b(wakes?|woke|waking|wake) (him|her|them|[A-Z][a-z]+) up\b|\b(wakes?|woke) up (him|her|[A-Z][a-z]+)\b",
                        re.I)
V_WAKE = re.compile(r"\b(wakes? up|woke up|awakes?|awoke|opens? (?:his|her) eyes|sits? up|sat up|gets? out of bed|"
                    r"got out of bed|is awake|was awake)\b", re.I)
V_TO = re.compile(r"\b(walks?|walked|walking|goes|went|going|moves?|moved|comes?|came|steps?|stepped|runs?|ran|running|"
                  r"rushes|rushed|hurries|hurried|approaches|approached)\s+(?:over\s+|back\s+)?(?:(?:towards?|up to|next to|"
                  r"near|beside|into|to)\s+)?" + _OBJ + r"([A-Za-z]+)", re.I)
V_BEND = re.compile(r"\b(bends?|bent|leans?|leaned|kneels?|knelt|stoops?|gently shakes|shakes|taps|tapped|pats|patted|"
                    r"hugs?|hugged|kisses|kissed|whispers to)\b", re.I)
V_SIT = re.compile(r"\b(sits?|sitting|sat|seated|takes? a seat|took a seat)\b(?:\s+down)?(?:\s+(?:on|at|in|by)\s+" + _OBJ +
                   r"([A-Za-z]+))?", re.I)
V_STAND = re.compile(r"\b(stands? up|stood up|gets? up|got up|rises|rose|jumps? up|jumped up)\b", re.I)
V_WRITE = re.compile(r"\b(writes?|writing|wrote|draws?|drawing)\b[^.]*\b(black ?board|chalk ?board|white ?board|board)\b",
                     re.I)
V_RUN = re.compile(r"\b(runs?|running|ran|races?|racing|chases?|chasing|rushes|sprints?)\b", re.I)
V_WALK = re.compile(r"\b(walks?|walking|walked|strolls?|strolling|wanders?|wandering)\b\s+(?:through|around|across|along|in|"
                    r"down|on)\b", re.I)
V_HOLD = re.compile(r"\b(holds?|holding|held|picks? up|picked up|carries|carrying|carried|takes?|took|grabs?|grabbed|"
                    r"brings?|brought)\s+" + _OBJ + r"(?:\w+\s+)?([A-Za-z]+)|"
                    r"(उठाता|उठाती|उठाते|उठाया|उठाई|उठाए|गोद\s+में\s+(?:लेता|लेती|लिया|ली|उठाया|उठाई))", re.I)
V_RELEASE = re.compile(r"\b(?:puts? down|set(?:s)? down|drop(?:s|ped|ping)?|release(?:s|d|ing)?)\b|"
                       r"नीचे\s+(?:रखता|रखती|रखा|रखी)|छोड़(?:ता|ती|ा|ी|े)?\s+दिया", re.I)
V_PLANT = re.compile(r"\b(plant\w*|sow\w*|bury\w*)\b|बीज[^।.!?]{0,24}(?:बो|रोप|लग)\w*|"
                      r"(?:बोते|बोया|बोई|बोना|रोपते|रोपा|लगाते|लगाया|लगाई)\b", re.I)
V_WATER_PLANT = re.compile(r"\b(water\w*|pour\w* water|sprinkl\w*)\b|पानी\s*(?:दे|दें|देंगे|देते|दिया|डाल|छिड़क)\w*|"
                           r"सिंचाई", re.I)


def _name_pats(ctypes):
    pats = {}
    for nm in ctypes:
        words = [re.escape(nm)] + [re.escape(w) for w in nm.split() if len(w) >= 3 and len(nm.split()) > 1]
        alias = ROLE_ALIASES.get(nm) or next((v for k, v in ROLE_ALIASES.items() if k in nm.split()), None)
        if alias:
            words.append(alias)
        if nm in ANIMAL_ENTITY_ALIASES:
            words.append(ANIMAL_ENTITY_ALIASES[nm])
        elif list(ctypes.values()).count(ctypes[nm]) == 1:
            words.extend(pattern for _, kind, pattern in ANIMAL_ENTITIES if kind == ctypes[nm])
        chars = r"[\w\u0900-\u0963\u0966-\u097F]"
        pats[nm] = re.compile(r"(?<!%s)(%s)(?!%s)" % (chars, "|".join(words), chars), re.I)
    return pats


def _animal_entities(body, declared=None):
    """Find unnamed animal characters that a story introduces as physical actors/companions."""
    text = " ".join(item[2] if item[0] == "line" else item[1] if item[0] == "direction" else ""
                     for item in body)
    found = {}
    for name, kind, pattern in ANIMAL_ENTITIES:
        if re.search(pattern, text, re.I):
            named = {nm: typ for nm, typ in (declared or {}).items() if typ == kind}
            found.update(named or {name: kind})
    return found


def _mentions(text, pats):
    """[(position, NAME)] of the characters a text names."""
    out = []
    for nm, p in pats.items():
        for m in p.finditer(text):
            out.append((m.start(), nm))
    return sorted(out)


def _is_male_character(name, ctypes):
    kind = ctypes.get(name)
    if kind in MALE_T:
        return True
    if kind in ("woman", "girl", "grandma", "cat"):
        return False
    first = name.lower().split()[0] if name.split() else ""
    first = re.sub(r"\.$", "", first)
    if first in HINDI_NAME_GENDER:
        return HINDI_NAME_GENDER[first]
    if first in ("mr", "mister", "sir"):
        return True
    if first in FEMALE_NAMES:
        return False
    if first in MALE_NAMES:
        return True
    return None


def _stage_for(text, ctypes, pats, mem, indoor, subject_hint=None):
    """Actions in one narration sentence / stage direction -> [(WHO, act, target)]. mem keeps the last
    person mentioned (for he/she) and who is asleep."""
    acts = []
    for clause in re.split(r"(?<=[.!?;])\s+|,\s*(?:and\s+|then\s+)?(?=[a-z])|\s+(?:and then|then|and)\s+(?=[a-z])", text):
        clause = clause.strip()
        if not clause:
            continue
        clause_act_start = len(acts)
        men = _mentions(clause, pats)
        verbs = [m.start() for rx in (V_ENTER, V_EXIT, V_SLEEP, V_WAKE_OBJ, V_WAKE, V_TO, V_BEND, V_SIT, V_STAND,
                                      V_WRITE, V_RUN, V_WALK, V_HOLD, V_RELEASE, V_PLANT, V_WATER_PLANT, CHANGE_VERB)
                 for m in [rx.search(clause)] if m]
        vpos = min(verbs) if verbs else len(clause)
        subj = subject_hint or next((nm for p, nm in men if p < vpos), None)
        if not subj:
            pm = re.search(r"\b(he|she|they)\b", clause[:vpos + 1], re.I)
            if pm:
                want = {"he": True, "she": False}.get(pm.group(1).lower())
                subj = next((nm for nm in mem["recent"] if want is None or
                             _is_male_character(nm, ctypes) == want), None)
            else:
                subj = mem.get("subj")
        if not men or (men and men[0][0] >= vpos):
            relation = re.search(r"\b(his|her|their)\s+(mother|mom|father|dad|parent|sister|brother|"
                                 r"grandma|grandmother|grandpa|grandfather|aunt|uncle|teacher)\b",
                                 clause[:vpos + 1], re.I)
            if relation:
                pronoun, role = relation.group(1).lower(), relation.group(2).lower()
                role_gender = False if role in ("mother", "mom", "sister", "grandma", "grandmother", "aunt") \
                    else True if role in ("father", "dad", "brother", "grandpa", "grandfather", "uncle") \
                    else None
                possessor_gender = True if pronoun == "his" else False if pronoun == "her" else None
                candidates = list(dict.fromkeys(mem["recent"] + list(ctypes)))
                possessor = next((nm for nm in candidates if possessor_gender is not None and
                                  _is_male_character(nm, ctypes) == possessor_gender), None)
                if role_gender is None and possessor_gender is not None:
                    role_gender = not possessor_gender
                relative = next((nm for nm in candidates if nm != possessor and role_gender is not None and
                                 _is_male_character(nm, ctypes) == role_gender), None)
                if relative:
                    subj = relative
        for _, nm in men:
            if nm in mem["recent"]:
                mem["recent"].remove(nm)
            mem["recent"].insert(0, nm)
        if not subj or not verbs:
            if subj:
                mem["subj"] = subj
            continue
        mem["subj"] = subj
        if subj not in mem["recent"]:
            mem["recent"].insert(0, subj)
        clothing = infer_change(clause)
        if clothing:
            acts.append((subj, "wear", clothing))

        def obj(word):
            """him / her / a name -> NAME (not the subject)"""
            if not word:
                return None
            w = word.lower()
            if w in ("him", "her"):
                want = w == "him"
                return next((nm for nm in mem["recent"] if nm != subj and
                             _is_male_character(nm, ctypes) == want), None)
            hit = [nm for _, nm in _mentions(word, pats) if nm != subj]
            return hit[0] if hit else None
        if V_ENTER.search(clause):
            acts.append((subj, "enter", "door" if (indoor or re.search(r"\b(door|room|house|home|class)", clause, re.I))
                         else ""))
        if V_EXIT.search(clause):
            acts.append((subj, "exit", ""))
        m = V_WAKE_OBJ.search(clause)
        if m:
            o = obj(m.group(2) or m.group(4))
            if o:
                acts.append((subj, "bend", o))
                acts.append((o, "wake", ""))
                mem["asleep"].discard(o)
        elif V_WAKE.search(clause) and subj in mem["asleep"]:
            acts.append((subj, "wake", ""))
            mem["asleep"].discard(subj)
        elif V_SLEEP.search(clause) and not re.search(r"\bnot (sleeping|asleep)\b", clause, re.I):
            acts.append((subj, "sleep", "bed"))
            mem["asleep"].add(subj)
        m = V_TO.search(clause)
        tgt = None
        if m and not V_ENTER.search(clause[m.start():m.end()]):
            word = m.group(2).lower()
            tgt = PROP_ALIAS.get(word) or obj(m.group(2))
            if tgt:
                run = re.match(r"(run|ran|rush|hurr|running)", m.group(1), re.I)
                acts.append((subj, "run" if run else "walkto", tgt))
        if not tgt:
            if V_RUN.search(clause) and not V_EXIT.search(clause):
                acts.append((subj, "run", ""))
            elif V_WALK.search(clause) and not V_ENTER.search(clause):
                acts.append((subj, "walk", ""))
        m = V_BEND.search(clause)
        if m and not V_WAKE_OBJ.search(clause):
            rest = clause[m.end():]
            o = obj((re.search(r"\b(him|her|[A-Z][a-z]+)\b", rest) or [None])[0] if re.search(r"\b(him|her|[A-Z][a-z]+)\b",
                                                                                              rest) else None)
            acts.append((subj, "bend", o or ""))
        m = V_SIT.search(clause)
        if m and not V_WAKE.search(clause):
            tgt = PROP_ALIAS.get((m.group(2) or "").lower(), "")
            acts.append((subj, "sit", tgt))
        elif V_STAND.search(clause) and not V_WAKE.search(clause):
            acts.append((subj, "stand", ""))
        if V_WRITE.search(clause):
            acts.append((subj, "write", "board"))
        if V_PLANT.search(clause):
            acts.append((subj, "plant", "plant"))
        if V_WATER_PLANT.search(clause):
            acts.append((subj, "water", "plant"))
        if V_RELEASE.search(clause):
            held = next((item for _, item in mem.get("holding", {}).get(subj, []) if item), "")
            acts.append((subj, "release", held))
        m = V_HOLD.search(clause)
        if m:
            target_name = next((nm for _, nm in men if nm != subj and ctypes.get(nm) in ("cat", "dog", "bird", "duck")), None)
            item = target_name or next((ITEM_ALIAS[w.lower()] for w in re.findall(r"[A-Za-z]+", clause[m.start():])[1:6]
                                        if w.lower() in ITEM_ALIAS), None)
            if item:
                acts.append((subj, "hold", item))
                mem.setdefault("holding", {}).setdefault(subj, []).append((None, item))
        # Hindi stories often say "दोनों" or a speaker says "हम". Keep the
        # planting/watering action on both recent participants, not just the
        # last speaker guessed by the singular subject resolver.
        group_action = re.search(r"दोनों|दो\s+(?:लोग|बच्चे|मित्र)|हम\b|हमने|हमारा|हमारी|हमारे|we\b|let's\b|both\b",
                                 clause, re.I) or (V_WATER_PLANT.search(clause) and
                                                   re.search(r"पानी\s+(?:देंगे|देते रहेंगे)|देखभाल\s+करेंगे",
                                                             clause))
        if group_action:
            participants = []
            for name in ([subject_hint] if subject_hint else []) + list(mem["recent"]) + list(ctypes):
                if name in ctypes and name not in participants:
                    participants.append(name)
                if len(participants) == 2:
                    break
            if len(participants) > 1:
                prior = acts[clause_act_start:]
                acts[clause_act_start:] = [pair for _, act, target in prior if act in ("plant", "water")
                                           for pair in ((name, act, target) for name in participants)] + \
                                          [pair for pair in prior if pair[1] not in ("plant", "water")]
    return acts


INDOOR = ("home", "bedroom", "classroom", "office", "hospital", "shop", "kitchen", "restaurant")
AWAKE_WORDS = re.compile(r"\b(i'?m awake|i am awake|i'?m up|okay,? okay|getting up|good morning)\b|उठ गया|उठ गई|जाग गया|जाग गई",
                         re.I)


def _add_stage(body, ctypes):
    """Insert ("stage", WHO, act, target) items before the narration they come from; a scene where someone
    sleeps in bed takes place in a bedroom."""
    pats = _name_pats(ctypes)
    out = []
    mem = {"recent": [], "subj": None, "asleep": set()}
    scene_item = None
    pending_stage_raw = ""
    for item in body:
        if item[0] in ("scene", "scene_raw"):
            scene_item = item if item[0] == "scene" else None
            mem["asleep"] = set()
            pending_stage_raw = ""
            out.append(item)
            continue
        if item[0] == "stage_raw":
            pending_stage_raw = item[1]
            out.append(item)
            continue
        if item[0] in ("direction",) or (item[0] == "line" and not item[1]):
            text = item[1] if item[0] == "direction" else item[2]
            indoor = bool(scene_item and scene_item[1] in INDOOR)
            for who, act, tgt in _stage_for(text, ctypes, pats, mem, indoor):
                out.append(("stage", who, act, tgt))
                if act in ("sleep", "lie") and scene_item is not None and scene_item[1] not in ("bedroom", "hospital"):
                    scene_item[1] = "bedroom"
                    if scene_item[2] and not re.search(r"bed", scene_item[2], re.I):
                        scene_item[2] = "bedroom, " + ", ".join(w for w in re.findall(
                            r"\b(morning|evening|night|sunny|dark|rainy)\b", scene_item[2], re.I))
        elif item[0] == "line" and item[1]:
            # Explicit action verbs in dialogue should animate the current speaker too.
            explicit = {m.group(1).lower() for m in re.finditer(r"\bstage:\s*\S+\s+(plant|water)\b",
                                                                pending_stage_raw, re.I)}
            if ((V_PLANT.search(item[2]) and "plant" not in explicit) or
                    (V_WATER_PLANT.search(item[2]) and "water" not in explicit)):
                indoor = bool(scene_item and scene_item[1] in INDOOR)
                for who, act, tgt in _stage_for(item[2], ctypes, pats, mem, indoor, subject_hint=item[1]):
                    out.append(("stage", who, act, tgt))
            for _, nm in _mentions(item[2], pats):
                pass
            if item[1] in mem["asleep"] and AWAKE_WORDS.search(item[2]):
                out.append(("stage", item[1], "wake", ""))
                mem["asleep"].discard(item[1])
            if item[1] in mem["recent"]:
                mem["recent"].remove(item[1])
            mem["recent"].insert(0, item[1])
            pending_stage_raw = ""
        out.append(item)
    return out


EVERYONE = re.compile(r"\b(everyone|everybody|all of them|all the friends|the friends|all four|all three|"
                      r"all five|the children|the kids|they all|together)\b|सब लोग|सभी", re.I)
MAX_ON_STAGE = 7


def _scene_extras(body, speakers, ctypes=None):
    """Silent characters who are in a scene: named in its narration ("Pinky starts laughing", "Golu,
    Raju, Pinky and Chintu explore ...") or everybody from the scene before ("Everyone becomes silent")."""
    pats = {}
    for nm in speakers:
        words = [nm] + [w for w in nm.split() if len(w) >= 3 and len(nm.split()) > 1]
        aliases = ANIMAL_ENTITY_ALIASES.get(nm)
        pats[nm] = re.compile(r"\b(?:%s)\b" % "|".join([*(re.escape(w) for w in words), *([aliases] if aliases else [])]), re.I)
    if ctypes:
        pats.update(_name_pats(ctypes))
    scenes, cur = [], None
    for item in body:
        if item[0] in ("scene", "scene_raw"):
            cur = {"item": item, "speak": [], "said": [], "all": [], "cast": None}
            scenes.append(cur)
        elif item[0] == "cast" and cur is not None:
            cur["cast"] = item[1]
        elif item[0] == "line" and cur is not None:
            _, sp, txt, _t = item
            cur["all"].append(txt)
            if sp:
                if sp not in cur["speak"]:
                    cur["speak"].append(sp)
            else:
                cur["said"].append(txt)
    out, prev, seen, prev_bg = {}, [], {}, None
    for sc in scenes:
        if sc["item"][0] != "scene":
            prev = sc["speak"]
            prev_bg = None
            for nm in prev:
                seen[nm] = seen.get(nm, 0) + 1
            continue
        narr = " ".join(sc["all"]) + " " + (sc["item"][2] or "")
        add = []
        if sc["cast"]:                       # "Characters: Golu, Raju, Pinky" under the scene heading
            if sc["cast"][0] == "*ALL*" and len(sc["cast"]) > 1:     # "All six characters": the six seen most
                seen = {nm: sum(1 for s2 in scenes if nm in s2["speak"] or nm in (s2.get("cast") or []))
                        for nm in speakers}
                top = sorted(speakers, key=lambda nm: -seen[nm])[:sc["cast"][1]]
                names = [nm for nm in speakers if nm in top]
            else:
                names = None
            names = names if names is not None else speakers if sc["cast"] == ["*ALL*"] else \
                [next((nm for nm, pat in pats.items() if pat.fullmatch(c) or pat.search(c)), None) for c in sc["cast"]]
            add = [nm for nm in names if nm and nm not in sc["speak"]]
        else:
            for nm, pat in pats.items():
                if nm not in sc["speak"] and pat.search(narr):
                    add.append(nm)
            if EVERYONE.search(" ".join(sc["said"])):
                # the group from the scene before - but not someone seen in just one other place
                # (Mom at home does not follow the kids to school)
                same_place = prev_bg is not None and sc["item"][1] == prev_bg
                add += [nm for nm in prev if nm not in sc["speak"] and nm not in add and
                        (same_place or seen.get(nm, 0) >= 2)]
        room = max(0, MAX_ON_STAGE - len(sc["speak"]))
        add = add[:room]
        if add:
            out[id(sc["item"])] = add
        prev = sc["speak"] + add
        prev_bg = sc["item"][1]
        for nm in prev:
            seen[nm] = seen.get(nm, 0) + 1
    return out


WORDY = re.compile(r"[^\W_]")          # any letter or digit, in any script


def _music_value(cue):
    """'Music: soft happy tune' -> a mood; 'none' -> off; a file path stays a path."""
    cue = (cue or "").strip()
    if re.search(r"\.(mp3|wav|m4a|ogg|aac|flac)$", cue, re.I):
        return cue
    if re.match(r"^(none|no music|off|silence|silent)\b", cue, re.I):
        return "off"
    try:
        import audio_fx
        if cue.lower() in audio_fx.MOODS:
            return cue.lower()
        return audio_fx.guess_mood(cue) if cue else "calm"
    except Exception:
        return "calm"


def _sfx_names(text, exact=True):
    """'a car horn honks' -> ['horn'].  exact=False only for stage directions (needs a clear sound word)."""
    try:
        import audio_fx
    except Exception:
        return []
    t = (text or "").strip().lower()
    if t in audio_fx.SFX:
        return [t]
    return audio_fx.find_sfx(text)


def _strip_md(line):
    line = re.sub(r"^\s*(#+|[-*•>]+|\d+[.)])\s+", "", line)      # headings, bullets, numbered lists
    line = re.sub(r"^\s*[-*•>]+\s*", "", line)
    line = line.replace("**", "").replace("__", "")
    line = re.sub(r"\*\s*\(([^*()]+)\)\s*\*", r"(\1)", line)       # *(smiles)* -> (smiles)
    line = re.sub(r"(?<!\w)\*([^*()]+)\*(?!\w)", r"(\1)", line)    # *smiles* -> (smiles)
    line = re.sub(r"^\s*\[(scene|int|ext)", r"\1", line, flags=re.I)
    return line.strip()


def _name_list(text):
    """'Golu, Raju, Pinky and Chintu' -> ['GOLU', 'RAJU', 'PINKY', 'CHINTU']; 'All six characters' / 'Everyone' ->
    ['*ALL*']; a description ('Golu - a naughty boy') -> None."""
    t = (text or "").strip().rstrip(".")
    if re.match(r"^(all|everyone|everybody|whole cast|all the)\b.*$", t, re.I) and len(t.split()) <= 5:
        num = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
        m = re.search(r"\b(\d|two|three|four|five|six|seven|eight)\b", t, re.I)
        n = (int(m.group(1)) if m.group(1).isdigit() else num[m.group(1).lower()]) if m else 0
        return ["*ALL*", n] if n else ["*ALL*"]
    parts = [p.strip() for p in re.split(r",|&|/|\band\b|\bऔर\b", t) if p.strip()]
    if len(parts) < 2 and not (len(parts) == 1 and len(parts[0].split()) <= 2 and re.match(r"^[A-Z\u0900-\u097F]",
                                                                                            parts[0])):
        return None
    out = []
    for p in parts:
        p = re.sub(r"\(.*?\)", "", p).strip()
        if not p or len(p.split()) > 3 or not re.match(r"^[A-Z\u0900-\u097F]", p) or \
                re.search(r"\b(is|was|a|an|the|who|with|years?|old)\b", p, re.I):
            return None
        out.append(_clean_name(p))
    return out or None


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


def _cast_match(nm, cast_desc):
    """Speaker PRINCIPAL -> cast entry PRINCIPAL SHARMA; BABLU -> GHOST BABLU (only when it is clear)."""
    words = set(nm.split())
    hits = [k for k in cast_desc if words & set(k.split())]
    return cast_desc[hits[0]] if len(hits) == 1 else ""


def _type_from_desc(desc, name=""):
    if not desc:
        return None
    low = desc.lower()
    t = _first(TYPE_WORDS, low)
    if t == "ghost":
        return t
    age = re.search(r"\b(\d{1,2})\b", low)
    age = int(age.group(1)) if age else None
    female = bool(re.search(r"\b(she|her|woman|girl|lady|mother|mom|daughter|wife|sister|grandma|aunt|female)\b", low)) \
        or t in ("woman", "girl", "grandma")
    male = bool(re.search(r"\b(he|him|his|himself|man|boy|father|dad|son|husband|brother|grandpa|uncle|male)\b",
                          low)) or t in ("man", "boy", "grandpa", "officer")
    if not female and not male and name:      # "Raju (12 years) - Golu's best friend": the name tells
        first = name.lower().split()[-1] if name.lower().split()[0] in ("mr", "mrs", "miss", "ms") else \
            name.lower().split()[0]
        female, male = first in FEMALE_NAMES, first in MALE_NAMES
    if t in ("officer", "grandma", "grandpa", "guard", "doctor", "shopkeeper", "dog", "cat"):
        return t
    if t == "teacher":
        return "man" if male and not female else "teacher"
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


TYPE_ROLE_ADULT = r"\b(mother|mom|mummy|maa|father|dad|papa|principal|teacher|sir|madam|uncle|aunty|aunt|grand|" \
                  r"doctor|officer|police|guard|shopkeeper|farmer|king|queen|mr|mrs|ji)\b"


def _with_kids(nm, groups, votes, speakers):
    """True when the people nm shares scenes with are mostly children (by their own votes)."""
    others = set()
    for _bg, members in groups:
        if nm in members:
            others |= set(m for m in members if m != nm)
    if not others:
        return False
    kids = [o for o in others if (votes.get(o) or {}).get("kid", 0) > 0]
    adults = [o for o in others if (votes.get(o) or {}).get("kid", 0) < 0]
    return len(kids) >= 2 and len(kids) > len(adults)


def _guess_type(name, ctx, votes=None):
    votes = votes or {"f": 0, "m": 0, "kid": 0}
    low_name = name.lower()
    t = _first(TYPE_WORDS, low_name)
    if t == "teacher":
        return "man" if votes["m"] > votes["f"] else "teacher"
    if t in ("officer", "grandma", "grandpa", "girl", "boy", "woman", "man", "guard", "doctor", "shopkeeper",
             "dog", "cat", "ghost"):
        return t
    if re.search(r"nurse|manager|boss|owner|clerk|customer|stranger|neighbo", low_name):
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
    if first in HINDI_NAME_GENDER:
        female = not HINDI_NAME_GENDER[first]
    elif votes["f"] > votes["m"]:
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


def _only_landmark(text, bg):
    """True when the place word only says where something is ("near the road", "beside the shop"), not where
    the story goes."""
    pat = next((p for n, p in SCENE_WORDS if n == bg), None)
    if not pat:
        return False
    hits = list(re.finditer(pat, text, re.I))
    if not hits:
        return False
    for m in hits:
        before = text[:m.start()]
        if not re.search(r"\b(near|beside|next to|by|along|opposite|across from|behind|in front of|outside of)\s+"
                         r"(?:the |a |an |his |her |their |some )?(?:\w+\s+)?$", before, re.I):
            return False
        if re.search(r"\b(went|goes|go|going|came|reached|arrived|walked|ran|drove|moved)\b", before, re.I):
            return False
    return True


QUOTE = re.compile(r"[\"“]([^\"”]{1,400})[\"”]")


def _prose(line, add_line, add_scene, context, notes, cur_scene):
    """A story line: narration plus maybe quoted speech with 'said NAME' attribution."""
    # scene change from narration ("They went to the park", "That night...")
    narration_only = QUOTE.sub(" ", line)
    bg = _scene_for(narration_only)
    if bg and cur_scene and bg != "night" and _only_landmark(narration_only, bg):
        bg = None                         # "sits on a bench near the road": still the same place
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


# =========================================================================== poems
POEM_HINT = re.compile(r"\b(poem|poetry|rhyme|verse|kavita|nursery)\b|कविता|गीत|बालगीत", re.I)
_END = re.compile(r"[.!?।॥]\s*[\"”']?$")


def _poem_body_lines(text):
    """Non-empty lines without cartoon headers (title:, scene:, ...) and without a leading title line."""
    out = []
    for l in text.replace("\r", "").split("\n"):
        s = l.strip()
        if s and (HEADER.match(s) or re.match(r"^#+\s", s)):
            continue
        out.append(s)
    while out and not out[0]:
        out.pop(0)
    # a short first line followed by a blank line is the title
    if len(out) > 2 and not out[1] and len(out[0].split()) <= 9 and not _END.search(out[0]):
        out = out[2:]
    return out


_EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\uFE0F\u200D]+")


def _no_emoji(s):
    return " ".join(_EMOJI.sub(" ", s).split())


def looks_like_poem(text):
    """Short lines, mostly not ending a sentence, no dialogue -> a poem (works for 4 lines too)."""
    lines = [_strip_md(l).strip(" -*") for l in _poem_body_lines(text) if l and WORDY.search(l)]
    lines = [l for l in lines if l]
    if len(lines) < 2:
        return False
    # screenplay / script signs: INT./EXT., NAME alone in capitals, Scene 1:, CHARACTERS:, (stage directions)
    signs = sum(1 for l in lines if re.match(r"^(INT|EXT|I/E)[.\s]", l) or re.match(r"^scene\s*\d", l, re.I)
                or re.match(r"^(characters?|cast|visual|narrator|music|sfx)\s*:", l, re.I)
                or (l.isupper() and len(l.split()) <= 3) or re.match(r"^[\(\[].*[\)\]]$", l))
    if signs >= 2:
        return False
    if POEM_HINT.search(text[:200]) and len(lines) <= 60:
        hint = True
    else:
        hint = False
    words = [len(l.split()) for l in lines]
    dialogue = sum(1 for l in lines if re.match(r"^[A-Za-zऀ-ॿ][\wऀ-ॿ .'-]{0,30}\s*:\s*\S", l)
                   or re.search(r"[\"“”]", l))
    if dialogue > len(lines) * 0.25:
        return False
    short = sum(1 for w in words if w <= 12) / len(words)
    avg = sum(words) / len(words)
    ends = sum(1 for l in lines if _END.search(l)) / len(lines)
    if hint and short >= 0.7:
        return True
    if len(lines) < 4 or short < 0.85 or avg > 10:
        return False
    # line endings rhyme? (last 2 letters of the last word)
    tails = [re.sub(r"[^\wऀ-ॿ]", "", l.split()[-1].lower())[-2:] for l in lines]
    rhymes = sum(1 for i in range(1, len(tails)) if tails[i] and
                 (tails[i] == tails[i - 1] or (i > 1 and tails[i] == tails[i - 2])))
    return ends < 0.6 or rhymes >= max(1, len(lines) // 4)


def understand_poem(text):
    """A poem: the narrator recites it; every verse (stanza) is one scene with its own background."""
    notes = ["Read as a poem: the narrator recites it verse by verse, with soft music."]
    raw = text.replace("\r", "").split("\n")
    title, header, scene_raw = None, [], {}
    for l in raw:
        m = HEADER.match(l.strip())
        if not m:
            continue
        key, val = m.group(1).lower(), l.split(":", 1)[1].strip()
        if key == "title":
            title = val
        elif key in ("language", "character", "music") or (key == "narrator" and re.match(r"^[a-z]{2,3}-[A-Z]{2}-\w+Neural$", val)):
            header.append(l.strip())
    # title as first short line followed by a blank line
    nb = [l.strip() for l in raw]
    while nb and not nb[0]:
        nb.pop(0)
    if title is None and len(nb) > 2 and (not nb[1] or re.match(r"^(scene|दृश्य|सीन)\s*\d", nb[1], re.I)) \
            and len(nb[0].split()) <= 9 and not _END.search(nb[0]) and not HEADER.match(nb[0]):
        title = nb[0].lstrip("#").strip()
    if title:
        title = _no_emoji(title) or None
    # verses: blank lines (or scene: lines from an edited version) separate them
    stanzas, cur, explicit = [], [], []
    bg_desc = {}
    started = False
    for l in raw:
        s = l.strip()
        if title and not started and _no_emoji(s.lstrip("#").strip()) == title:
            started = True
            continue
        # "Scene 2: Rani on Horse" -> a new verse/picture (the label is not read out)
        if re.match(r"^(scene|दृश्य|सीन)\s*\d+\b", s, re.I):
            if cur:
                stanzas.append(cur)
                cur = []
            continue
        # "Background: ..." / "Visual: ..." -> what the picture for this verse shows (not read out)
        mb = re.match(r"^(background|visual|setting|scene description|bg|पृष्ठभूमि|दृश्य विवरण)\s*:\s*(.*)$", s, re.I)
        if mb:
            if cur:
                stanzas.append(cur)
                cur = []
            if mb.group(2).strip():
                bg_desc[len(stanzas)] = mb.group(2).strip()
            continue
        # a label alone ("Narrator:", "Ending Dialogue:", "Moral:") is not read out
        if re.match(r"^[^\s:][^:]{0,30}:\s*$", s):
            continue
        m = HEADER.match(s)
        if m and m.group(1).lower() == "scene":
            if cur:
                stanzas.append(cur)
                cur = []
            explicit.append((len(stanzas), s.split(":", 1)[1].strip()))
            continue
        if m or re.match(r"^#+\s", s):
            continue
        if not s:
            if cur:
                stanzas.append(cur)
                cur = []
            continue
        s = _strip_md(s)
        s = re.sub(r"^(narrator|narration)\s*:\s*", "", s, flags=re.I)
        if WORDY.search(s):
            cur.append(" ".join(s.split()))
    if cur:
        stanzas.append(cur)
    if not stanzas:
        raise ValueError("The poem is empty.")
    # one long block without blank lines: make verses of 4 lines (2 if the poem is only 4 lines)
    if len(stanzas) == 1 and len(stanzas[0]) > 4 and not explicit:
        blk = stanzas[0]
        size = 4 if len(blk) > 6 else 2
        stanzas = [blk[i:i + size] for i in range(0, len(blk), size)]
    elif len(stanzas) == 1 and len(stanzas[0]) == 4 and not explicit:
        stanzas = [stanzas[0][:2], stanzas[0][2:]]       # a 4-line poem gets two pictures
    # not too many backgrounds (each AI picture takes ~45 s)
    while len(stanzas) > 8 and not bg_desc:
        i = min(range(len(stanzas) - 1), key=lambda k: len(stanzas[k]) + len(stanzas[k + 1]))
        stanzas[i:i + 2] = [stanzas[i] + stanzas[i + 1]]
    whole_bg = _scene_for(" ".join(sum(stanzas, []))) or "park"
    exp = dict(explicit)
    out = []
    if title:
        out.append("title: " + title)
    out.append("style: poem")
    out += header
    prev_bg = None
    for k, st in enumerate(stanzas):
        if k in exp and len(explicit) == len(stanzas):
            out += ["", "scene: " + exp[k]]
        else:
            joined = " ".join(st)
            given = bg_desc.get(k, "")
            bg = _scene_for(given) or _scene_for(joined) or prev_bg or whole_bg
            prev_bg = bg
            desc = re.sub(r"[|\n]", " ", given or ((title + ". " if title else "") + joined))[:240]
            out += ["", "scene: %s | %s" % (bg, desc)]
        for ln in st:
            out.append("NARRATOR: " + ln)
    return "\n".join(out).strip() + "\n", notes
