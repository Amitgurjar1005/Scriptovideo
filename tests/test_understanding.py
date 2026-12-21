import unittest
from pathlib import Path

import cartoon
import translate
import understand
import storyboard


class LanguageDetectionTests(unittest.TestCase):
    def test_hindi_remains_hindi(self):
        self.assertEqual(translate.detect_lang("रवि स्कूल जाता है और वह खुश है।"), "hi")

    def test_marathi_markers_are_detected(self):
        self.assertEqual(translate.detect_lang("मी शाळेत जाते. माझं नाव मीरा आहे."), "mr")

    def test_hinglish_uses_hindi_markers_even_when_english_dominates(self):
        text = "Ravi goes to school और then he comes home."
        self.assertEqual(translate.detect_lang(text), "hi")
        understood, _ = understand.understand(text)
        self.assertIn("NARRATOR:", understood)
        self.assertIn("school और then", understood)
        plan = cartoon.parse(understood)
        model = storyboard.from_plan(plan, source_text=text)
        actions = [(action.actor, action.action) for scene in model.scenes for action in scene.actions]
        self.assertIn(("RAVI", "go"), actions)
        self.assertIn(("RAVI", "come"), actions)

    def test_single_unpunctuated_story_line_is_not_mistaken_for_a_title(self):
        understood, _ = understand.understand("Ravi school गया और अपनी book लेकर आया")
        self.assertNotIn("title:", understood.lower())
        self.assertIn("NARRATOR:", understood)


class ContextUnderstandingTests(unittest.TestCase):
    def test_dialogue_line_keeps_walk_and_wave_actions_together(self):
        script = ("character: RAVI, boy\nscene: park\n"
                  "RAVI: I can walk around the big tree and wave to my friends.")
        understood, _ = understand.understand(script)
        plan = cartoon.parse(understood)
        self.assertEqual(set(plan["scenes"][0]["lines"][0]["actions"]), {"walk", "wave"})

    def test_ravi_school_story_has_three_characters_scenes_and_core_actions(self):
        source_path = Path(__file__).parent / "fixtures" / "scripts" / "S14_context.txt"
        source = source_path.read_text(encoding="utf-8")
        understood, notes = understand.understand(source)
        plan = cartoon.parse(understood)
        plan["warnings"] = notes + plan["warnings"]
        result = storyboard.from_plan(plan, source_text=source)

        self.assertEqual({character.name: character.kind for character in result.characters},
                         {"RAVI": "boy", "PRIYA": "woman", "MR. SHARMA": "teacher"})
        by_name = {character.name: character for character in result.characters}
        self.assertEqual(by_name["PRIYA"].relationships["mother_of"], "RAVI")
        self.assertEqual(by_name["MR. SHARMA"].relationships["teacher_of"], "RAVI")
        self.assertEqual([scene.location for scene in result.scenes], ["bedroom", "classroom", "bedroom"])
        actions = [(action.actor, action.action, action.target)
                   for scene in result.scenes for action in scene.actions]
        self.assertIn(("PRIYA", "enter", "door"), actions)
        self.assertIn(("PRIYA", "walkto", "RAVI"), actions)
        self.assertIn(("MR. SHARMA", "write", "board"), actions)

    def test_marathi_story_has_location_changes_and_pronoun_actions(self):
        source = "मीरा शाळेत जाते. ती घरी येते."
        self.assertEqual(translate.detect_lang(source), "mr")
        understood, notes = understand.understand(source)
        plan = cartoon.parse(understood)
        plan["warnings"] = notes
        model = storyboard.from_plan(plan, source_text=source)
        self.assertEqual([scene.location for scene in model.scenes], ["classroom", "home"])
        actions = [(action.actor, action.action) for scene in model.scenes for action in scene.actions]
        self.assertIn(("मीरा", "go"), actions)
        self.assertIn(("मीरा", "come"), actions)


if __name__ == "__main__":
    unittest.main()
