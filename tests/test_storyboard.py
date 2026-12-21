import unittest

import cartoon
import storyboard
import understand


class StoryboardModelTests(unittest.TestCase):
    def test_dialogue_and_scene_are_structured(self):
        text, notes = understand.understand("RAVI: Hello! (wave)\nPRIYA: Hi, Ravi! (happy)")
        plan = cartoon.parse(text)
        plan["warnings"] = notes
        result = storyboard.to_dict(storyboard.from_plan(plan))

        self.assertEqual([scene["location"] for scene in result["scenes"]], ["park"])
        self.assertEqual([line["speaker"] for line in result["scenes"][0]["dialogue"]], ["RAVI", "PRIYA"])
        self.assertEqual(result["scenes"][0]["actions"][0]["action"], "wave")
        self.assertEqual(result["scenes"][0]["dialogue"][1]["expression"], "happy")
        self.assertEqual({character["name"] for character in result["characters"]}, {"RAVI", "PRIYA"})

    def test_unknown_scene_warning_is_preserved(self):
        plan = cartoon.parse("scene: moonbase\nNARRATOR: Welcome.")
        result = storyboard.from_plan(plan)
        self.assertEqual(result.scenes[0].location, "park")
        self.assertTrue(any("Unknown scene" in warning for warning in result.warnings))

    def test_plain_story_extracts_actor_actions_and_targets(self):
        source = "Ravi enters the classroom, walks towards the blackboard and writes the number five."
        understood, notes = understand.understand(source)
        plan = cartoon.parse(understood)
        plan["warnings"] = notes
        result = storyboard.from_plan(plan, source_text=source)

        scene = result.scenes[0]
        self.assertEqual(scene.location, "classroom")
        self.assertIn("RAVI", scene.characters)
        self.assertIn("Ravi enters", scene.dialogue[0].text)
        self.assertEqual([action.action for action in scene.actions[:3]], ["enter", "walk", "write"])
        self.assertEqual(scene.actions[0].target, "classroom")
        self.assertEqual(scene.actions[1].target, "blackboard")
        self.assertIsNone(scene.actions[2].target)
        self.assertEqual(scene.actions[2].content, "5")

    def test_pronoun_actions_resolve_to_recent_matching_character(self):
        source = "Ravi met Priya. He smiled. She waved."
        understood, notes = understand.understand(source)
        plan = cartoon.parse(understood)
        plan["warnings"] = notes
        result = storyboard.from_plan(plan, source_text=source)
        actions = [(action.actor, action.action) for scene in result.scenes for action in scene.actions]

        self.assertIn(("RAVI", "smile"), actions)
        self.assertIn(("PRIYA", "wave"), actions)

    def test_narrative_location_changes_create_storyboard_scenes(self):
        source = "Ravi went to the park. Later, Priya went to the classroom."
        understood, notes = understand.understand(source)
        plan = cartoon.parse(understood)
        plan["warnings"] = notes
        result = storyboard.from_plan(plan, source_text=source)

        self.assertEqual([scene.location for scene in result.scenes], ["park", "classroom"])

    def test_hindi_story_preserves_character_and_pronoun_action(self):
        source = "रवि स्कूल जाता है। वह किताब पढ़ता है।"
        understood, notes = understand.understand(source)
        plan = cartoon.parse(understood)
        plan["warnings"] = notes
        result = storyboard.from_plan(plan, source_text=source)
        actions = [(action.actor, action.action) for scene in result.scenes for action in scene.actions]

        self.assertIn("रवि", {character.name for character in result.characters})
        self.assertIn(("रवि", "go"), actions)
        self.assertIn(("रवि", "read"), actions)

    def test_screenplay_directions_become_structured_actions(self):
        source = "INT. CLASSROOM - DAY\nRAVI\n(waves)\nHello there."
        understood, notes = understand.understand(source)
        plan = cartoon.parse(understood)
        plan["warnings"] = notes
        result = storyboard.from_plan(plan, source_text=source)
        self.assertEqual(result.scenes[0].location, "classroom")
        self.assertIn(("RAVI", "wave"), [(action.actor, action.action)
                                         for action in result.scenes[0].actions])

    def test_poem_keeps_verses_as_separate_scenes(self):
        source = "Twinkle twinkle little star\nHow I wonder what you are\n\nUp above the world so high\nLike a diamond in the sky"
        understood, notes = understand.understand(source, kind="poem")
        plan = cartoon.parse(understood)
        plan["warnings"] = notes
        result = storyboard.from_plan(plan, source_text=source)
        W, H = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, W, H, fake_audio=True, progress=lambda *_: None)
        self.assertEqual(result.style, "poem")
        self.assertEqual(len(result.scenes), 2)
        self.assertGreater(timeline["total"], 0)
        self.assertEqual(len(timeline["scenes"]), 2)

    def test_ambiguous_story_returns_warning(self):
        _, notes = understand.understand("Something happened somewhere.")
        self.assertTrue(any("No speaking characters" in note for note in notes))


if __name__ == "__main__":
    unittest.main()
