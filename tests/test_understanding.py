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
    def test_named_pet_reuses_species_mentions_instead_of_creating_duplicate(self):
        for phrase in ("Minu picked up the cat.", "Minu ने बिल्ली को उठाया।"):
            source = ("character: MINU, girl\ncharacter: KITTY, cat\nscene: park, MINU, KITTY\n"
                      + phrase + "\nMINU: Hello, Kitty.")
            text, _ = understand.understand(source, "story")
            plan = cartoon.parse(text)
            self.assertEqual([name for name, c in plan["characters"].items() if c.get("animal")], ["KITTY"])
            events = [event for line in plan["scenes"][0]["lines"] for event in line.get("stage") or []]
            self.assertIn({"who": "MINU", "act": "hold", "target": "KITTY"}, events)

    def test_unnamed_pet_is_a_persistent_actor_and_pickup_action(self):
        source = ("The Lost Kitten\n\nOne sunny morning, Ravi and his little daughter Minu went to the park.\n"
                  '"Look, Papa! A kitten!" shouted Minu.\n'
                  '"Oh no, it looks lost," said Ravi sadly.\n'
                  'Minu picked up the kitten. "Don\'t worry, little one. We will find your home," she said.\n\n'
                  "That evening they reached home. Their grandmother was waiting.\n"
                  '"Where did you find this cute kitten?" asked Grandma.\n'
                  '"In the park! Can we keep it, please?" Minu asked.\n'
                  'Grandma smiled. "Of course, my dear. Welcome to our family!"')
        understood, _ = understand.understand(source, "story")
        plan = cartoon.parse(understood)
        self.assertEqual(plan["characters"]["KITTEN"]["type"], "cat")
        self.assertEqual([scene["bg"] for scene in plan["scenes"]], ["park", "home"])
        self.assertTrue(all("KITTEN" in scene["extra"] for scene in plan["scenes"]))
        pickup = next(line for line in plan["scenes"][0]["lines"] if "picked up" in line["text"] or
                      "उठाया" in line["text"])
        self.assertIn({"who": "MINU", "act": "hold", "target": "KITTEN"}, pickup["stage"])

    def test_hindi_seed_story_preserves_voice_language_cast_and_action_speakers(self):
        source = ("छोटा बीज, बड़ा पेड़\nएक दिन चीकू को रास्ते में एक छोटा सा बीज मिला।\n"
                  "चीकू: मीरा, इस बीज को हम मिट्टी में बोते हैं।\n"
                  "मीरा: हाँ! रोज़ पानी देंगे और इसकी देखभाल करेंगे।\n"
                  "दोनों ने बीज बोया। कुछ दिनों बाद वहाँ एक नन्हा पौधा उग आया।\n"
                  "चीकू: देखो मीरा, हमारा पौधा बड़ा हो रहा है!\n"
                  "मीरा: प्यार और धैर्य से छोटी चीज़ें भी बड़ी बनती हैं।\n"
                  "दोनों खुशी से पौधे को पानी देते रहे।")
        understood, notes = understand.understand(source, "story")
        plan = cartoon.parse(understood)
        self.assertEqual(notes, [])
        self.assertEqual({name: char["type"] for name, char in plan["characters"].items()},
                         {"चीकू": "man", "मीरा": "woman"})
        together = [line for line in plan["scenes"][0]["lines"] if line["text"].startswith("दोनों")]
        self.assertEqual(len(together), 2)
        for line in together:
            self.assertEqual({event["who"] for event in line["stage"]}, {"चीकू", "मीरा"})
        timeline = cartoon.build_timeline(plan, 1280, 720, progress=lambda *_: None, fake_audio=True)
        yes_line = next(segment for segment in timeline["segs"] if segment["text"] == "हाँ!")
        watering = next(segment for segment in timeline["segs"] if segment["text"].startswith("रोज़ पानी"))
        self.assertIsNone(yes_line.get("stage"))
        self.assertEqual({event["who"] for event in watering["stage"]}, {"चीकू", "मीरा"})

    def test_hindi_planting_and_watering_dialogue_becomes_staged_actions(self):
        script = ("एक दिन चीकू को रास्ते में एक छोटा सा बीज मिला।\n"
                  "चीकू: इस बीज को हम मिट्टी में बोते हैं।\n"
                  "मीरा: रोज़ पानी देंगे और इसकी देखभाल करेंगे।")
        understood, _ = understand.understand(script)
        self.assertIn("stage: चीकू plant plant", understood)
        self.assertIn("stage: मीरा water plant", understood)

    def test_explicit_plant_stage_is_not_duplicated_from_dialogue(self):
        script = ("character: RAVI, boy\nscene: park\nstage: RAVI plant plant\nRAVI: I plant the seed.\n"
                  "stage: RAVI water plant\nRAVI: I water the seedling.")
        understood, _ = understand.understand(script)
        plan = cartoon.parse(understood)
        self.assertEqual([line["stage"][0]["act"] for line in plan["scenes"][0]["lines"]], ["plant", "water"])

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
