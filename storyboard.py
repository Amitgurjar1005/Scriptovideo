"""Validated, serializable storyboard models for understood cartoon scripts."""
from typing import Dict, List, Optional
import re

from pydantic import BaseModel, Field


class Character(BaseModel):
    name: str
    kind: str
    appearance: Dict[str, str] = Field(default_factory=dict)
    voice: Optional[str] = None
    relationships: Dict[str, str] = Field(default_factory=dict)


class Action(BaseModel):
    actor: Optional[str] = None
    action: str = Field(min_length=1)
    target: Optional[str] = None
    content: Optional[str] = None


class Dialogue(BaseModel):
    speaker: Optional[str] = None
    text: str
    expression: Optional[str] = None


class Scene(BaseModel):
    scene_id: int = Field(gt=0)
    location: str
    description: str = ""
    characters: List[str] = Field(default_factory=list)
    dialogue: List[Dialogue] = Field(default_factory=list)
    actions: List[Action] = Field(default_factory=list)


class Storyboard(BaseModel):
    title: Optional[str] = None
    language: str = "en-US"
    style: str = "story"
    music: Optional[str] = None
    characters: List[Character] = Field(default_factory=list)
    scenes: List[Scene] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


_VERBS = {
    "enter": "enter", "enters": "enter", "entered": "enter", "entering": "enter",
    "walk": "walk", "walks": "walk", "walked": "walk", "walking": "walk",
    "run": "run", "runs": "run", "ran": "run", "running": "run",
    "write": "write", "writes": "write", "wrote": "write", "writing": "write",
    "sit": "sit", "sits": "sit", "sat": "sit", "sitting": "sit",
    "sleep": "sleep", "sleeps": "sleep", "slept": "sleep", "sleeping": "sleep",
    "wake": "wake", "wakes": "wake", "woke": "wake", "waking": "wake",
    "hold": "hold", "holds": "hold", "held": "hold", "holding": "hold",
    "look": "look", "looks": "look", "looked": "look", "looking": "look",
    "wave": "wave", "waves": "wave", "waved": "wave", "waving": "wave",
    "smile": "smile", "smiles": "smile", "smiled": "smile", "smiling": "smile",
    "go": "go", "goes": "go", "went": "go", "going": "go",
    "come": "come", "comes": "come", "came": "come", "coming": "come",
    "move": "move", "moves": "move", "moved": "move", "moving": "move",
    "pick": "pick", "picks": "pick", "picked": "pick", "picking": "pick",
    "take": "take", "takes": "take", "took": "take", "taking": "take",
    "give": "give", "gives": "give", "gave": "give", "giving": "give",
    "open": "open", "opens": "open", "opened": "open", "opening": "open",
    "close": "close", "closes": "close", "closed": "close", "closing": "close",
    "read": "read", "reads": "read", "reading": "read",
    "eat": "eat", "eats": "eat", "ate": "eat", "eating": "eat",
    "meet": "meet", "meets": "meet", "met": "meet", "meeting": "meet",
    "talk": "talk", "talks": "talk", "talked": "talk", "talking": "talk",
    "जाता": "go", "जाती": "go", "जाते": "go", "गया": "go", "गई": "go",
    "आया": "come", "आई": "come", "आए": "come",
    "चलता": "walk", "चलती": "walk", "चला": "walk", "चली": "walk",
    "लिखता": "write", "लिखती": "write", "लिखा": "write", "लिखी": "write",
    "पढ़ता": "read", "पढ़ती": "read", "पढ़ा": "read", "पढ़ी": "read",
    "बैठता": "sit", "बैठती": "sit", "सोता": "sleep", "सोती": "sleep",
    "उठता": "wake", "उठती": "wake", "आता": "come", "आती": "come",
    "लेता": "take", "लेती": "take", "देता": "give", "देती": "give",
    "जातो": "go", "येते": "come", "येतो": "come", "लिहितो": "write", "लिहिते": "write",
    "वाचतो": "read", "वाचते": "read", "बसतो": "sit", "बसते": "sit", "चालतो": "walk", "चालते": "walk",
}
_ENGLISH_VERBS = [word for word in _VERBS if word.isascii()]
_HINDI_VERBS = [word for word in _VERBS if not word.isascii()]
_VERB_RE = re.compile(r"\b(" + "|".join(sorted(_ENGLISH_VERBS, key=len, reverse=True)) + r")\b|"
                      r"(?<![\u0900-\u097F])(" + "|".join(sorted(_HINDI_VERBS, key=len, reverse=True)) +
                      r")(?![\u0900-\u097F])", re.I)
_HINDI_NAMES = {"रवि": "boy", "राज": "man", "राहुल": "boy", "अमित": "man", "अर्जुन": "boy",
                "सीमा": "woman", "प्रिया": "woman", "रीना": "woman", "मीना": "woman", "नेहा": "woman",
                "मीरा": "woman", "अमोल": "man"}
_NUMBER_WORDS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
                 "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10"}


def _narrative_storyboard(plan, source_text):
    """Add basic actor/action/location structure for straightforward prose stories."""
    import understand

    body = re.sub(r"^\s*(?:title|language|character|scene|style|narrator|music|sfx)\s*:.*$", " ",
                  source_text, flags=re.I | re.M)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?।॥])\s+|;\s*", body) if s.strip()]
    if not sentences:
        return [], []

    kinds = {name.upper(): "man" for name in understand.MALE_NAMES}
    kinds.update({name.upper(): "woman" for name in understand.FEMALE_NAMES})
    kinds.update({name.upper(): kind for name, kind in _HINDI_NAMES.items()})
    existing = {name: char for name, char in plan.get("characters", {}).items()}
    for name, char in existing.items():
        kinds[name.upper()] = char.get("type") or "man"
    referenced = set()
    def name_pattern(name):
        if not name.isascii():
            return r"(?<![\u0900-\u097F])" + re.escape(name.lower()) + r"(?![\u0900-\u097F])"
        return r"\b" + re.escape(name.lower()) + r"\b"

    for sentence in sentences:
        low = sentence.lower()
        referenced.update(name for name in kinds if re.search(name_pattern(name), low))

    male_seen, female_seen, last_seen = None, None, None
    scenes = []
    current_location = None
    default_location = (plan.get("scenes") or [{}])[0].get("bg") or "park"
    for sentence in sentences:
        mentioned = [name for name in referenced
                     if re.search(name_pattern(name), sentence, re.I)]
        mentioned.sort(key=lambda name: sentence.lower().find(name.lower()))
        for name in mentioned:
            last_seen = name
            kind = kinds[name]
            if kind in ("man", "boy", "grandpa"): male_seen = name
            if kind in ("woman", "girl", "grandma"): female_seen = name

        pronoun = re.match(r"\s*(he|him|his|she|her|they|them|their)\b", sentence, re.I) or \
            re.match(r"\s*(वह|वे|उसने|उसका|उसकी|तो|ती|ते|त्याने|तिने|त्याचा|तिची)(?![\u0900-\u097F])", sentence)
        pronoun_actor = None
        if pronoun:
            p = pronoun.group(1).lower()
            pronoun_actor = male_seen if p in ("he", "him", "his", "तो", "त्याने", "त्याचा") else \
                female_seen if p in ("she", "her", "ती", "तिने", "तिची") else last_seen

        from understand import _scene_for
        location = _scene_for(sentence) or current_location or default_location
        if not scenes or location != current_location:
            scenes.append(Scene(scene_id=len(scenes) + 1, location=location))
            current_location = location
        scene = scenes[-1]
        scene.dialogue.append(Dialogue(speaker=None, text=sentence))
        for name in mentioned:
            if name not in scene.characters:
                scene.characters.append(name)

        hits = list(_VERB_RE.finditer(sentence))
        for index, hit in enumerate(hits):
            before = sentence[:hit.start()]
            name_hits = [(before.lower().rfind(name.lower()), name) for name in mentioned
                         if before.lower().rfind(name.lower()) >= 0]
            actor = max(name_hits)[1] if name_hits else pronoun_actor
            end = hits[index + 1].start() if index + 1 < len(hits) else len(sentence)
            tail = sentence[hit.end():end].strip(" ,.")
            target_match = re.search(r"\b(?:towards?|to|into|in|on|at|with|from|near)\s+"
                                     r"(?:(?:the|a|an)\s+)?"
                                     r"([\w'-]+(?:\s+[\w'-]+){0,2})", tail, re.I)
            direct = re.match(r"^(?:(?:the|a|an)\s+)?([\w'-]+(?:\s+[\w'-]+){0,2})", tail, re.I)
            target = target_match.group(1).strip(" .,;:") if target_match else \
                (direct.group(1).strip(" .,;:") if direct else None)
            if target:
                target = re.sub(r"\s+(?:and|then)$", "", target, flags=re.I).strip()
            content = None
            verb_word = (hit.group(1) or hit.group(2)).lower()
            if _VERBS[verb_word] == "write":
                number = re.search(r"\b(?:number\s+)?(\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten)\b", tail, re.I)
                if number:
                    content = _NUMBER_WORDS.get(number.group(1).lower(), number.group(1))
                    if target and target.lower().startswith("number "):
                        target = None
            scene.actions.append(Action(actor=actor, action=_VERBS[verb_word],
                                        target=target, content=content))

    characters = []
    for name in sorted(referenced):
        raw = existing.get(name) or {}
        characters.append(Character(name=name, kind=kinds[name],
                                    appearance={str(k): str(v) for k, v in (raw.get("opts") or {}).items()
                                                if v is not None},
                                    voice=raw.get("voice")))
    return scenes, characters


def from_plan(plan, source_text=None):
    """Convert cartoon.parse() output into validated storyboard data."""
    characters = []
    for name, raw in plan.get("characters", {}).items():
        opts = {str(key): str(value) for key, value in (raw.get("opts") or {}).items() if value is not None}
        characters.append(Character(name=name, kind=raw.get("type") or "man", appearance=opts,
                                    voice=raw.get("voice") or opts.get("voice")))

    scenes = []
    raw_scenes = plan.get("scenes", [])
    has_speakers = any(line.get("speaker") for scene in raw_scenes for line in scene.get("lines", []))
    if source_text and not has_speakers and plan.get("style") != "poem" and \
            not re.search(r"^\s*scene\s*:", source_text, re.I | re.M):
        scenes, inferred_characters = _narrative_storyboard(plan, source_text)
        existing_names = {character.name for character in characters}
        characters.extend(character for character in inferred_characters if character.name not in existing_names)
    if not scenes:
        for index, raw_scene in enumerate(raw_scenes, 1):
            cast = []
            dialogue = []
            actions = []
            for line in raw_scene.get("lines", []):
                speaker = line.get("speaker")
                if speaker and speaker not in cast:
                    cast.append(speaker)
                if line.get("text") or speaker:
                    dialogue.append(Dialogue(speaker=speaker, text=line.get("text") or "",
                                             expression=line.get("expr")))
                for action in line.get("actions", []):
                    actions.append(Action(actor=speaker, action=str(action)))
                for stage in line.get("stage", []):
                    actions.append(Action(actor=stage.get("who") or speaker, action=stage.get("act") or "act",
                                          target=stage.get("target")))
            for name in raw_scene.get("extra", []):
                if name not in cast:
                    cast.append(name)
            scenes.append(Scene(scene_id=index, location=raw_scene.get("bg") or "park",
                                description=raw_scene.get("desc") or "", characters=cast,
                                dialogue=dialogue, actions=actions))

    _add_relationships(characters, source_text or "")

    return Storyboard(title=plan.get("title"), language=plan.get("language") or "en-US",
                      style=plan.get("style") or "story", music=plan.get("music"),
                      characters=characters, scenes=scenes,
                      warnings=plan.get("warnings") or [])


def _add_relationships(characters, source_text):
    """Capture direct family/teacher relations such as 'Priya is his mother'."""
    roles = ("mother", "mom", "father", "dad", "teacher", "principal", "sister", "brother", "daughter",
             "son", "grandmother", "grandfather", "grandma", "grandpa", "aunt", "uncle", "friend")
    role_pattern = "|".join(roles)
    by_name = {character.name: character for character in characters}

    def mentions(name, text):
        if name.isascii():
            return re.search(r"\b" + re.escape(name) + r"\b", text, re.I)
        return re.search(r"(?<![\u0900-\u097F])" + re.escape(name) + r"(?![\u0900-\u097F])", text)

    for subject in characters:
        pattern = re.escape(subject.name) + r"\s+is\s+(his|her|their)\s+(" + role_pattern + r")\b"
        for match in re.finditer(pattern, source_text, re.I):
            pronoun, role = match.group(1).lower(), match.group(2).lower()
            before = source_text[:match.start()]
            candidates = [character for character in characters if character.name != subject.name and
                          mentions(character.name, before)]
            desired_kind = "man" if pronoun == "his" else "woman" if pronoun == "her" else None
            if desired_kind:
                matches = [character for character in candidates
                           if (character.kind in ("man", "boy", "grandpa", "officer", "doctor", "guard", "shopkeeper")
                               if desired_kind == "man" else
                               character.kind in ("woman", "girl", "grandma", "teacher"))]
                candidates = matches or candidates
            if candidates:
                related = candidates[-1]
                subject.relationships[role + "_of"] = related.name


def to_dict(storyboard):
    """Serialize with either Pydantic v1 or v2."""
    if hasattr(storyboard, "model_dump"):
        return storyboard.model_dump()
    return storyboard.dict()
