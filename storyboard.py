"""Validated, serializable storyboard models for understood cartoon scripts."""
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class Character(BaseModel):
    name: str
    kind: str
    appearance: Dict[str, str] = Field(default_factory=dict)
    voice: Optional[str] = None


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


def from_plan(plan):
    """Convert cartoon.parse() output into validated storyboard data."""
    characters = []
    for name, raw in plan.get("characters", {}).items():
        opts = {str(key): str(value) for key, value in (raw.get("opts") or {}).items() if value is not None}
        characters.append(Character(name=name, kind=raw.get("type") or "man", appearance=opts,
                                    voice=raw.get("voice") or opts.get("voice")))

    scenes = []
    for index, raw_scene in enumerate(plan.get("scenes", []), 1):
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

    return Storyboard(title=plan.get("title"), language=plan.get("language") or "en-US",
                      style=plan.get("style") or "story", music=plan.get("music"),
                      characters=characters, scenes=scenes,
                      warnings=plan.get("warnings") or [])


def to_dict(storyboard):
    """Serialize with either Pydantic v1 or v2."""
    if hasattr(storyboard, "model_dump"):
        return storyboard.model_dump()
    return storyboard.dict()
