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


if __name__ == "__main__":
    unittest.main()
