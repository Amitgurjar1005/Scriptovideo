import copy
import unittest

import cartoon
import understand
from wardrobe import infer_change


class WardrobeContinuityTests(unittest.TestCase):
    def test_changes_persist_across_scenes_and_reset_without_changing_identity(self):
        script = ("character: NINA, woman, shirt=blue, glasses=yes\nscene: home\nNINA: Hello.\n"
                  "stage: NINA wear shirt=red, outfit=jacket\nNINA: I changed my clothes.\n"
                  "scene: park\nNINA: Here I am.\n"
                  "stage: NINA wear reset\nNINA: Back to my original clothes.")
        plan = cartoon.parse(script)
        original = copy.deepcopy(plan["characters"]["NINA"])
        tl = cartoon.build_timeline(plan, 320, 180, fake_audio=True, progress=lambda *_: None)
        renderer = cartoon.Renderer(plan, tl, 320, 180, progress=lambda *_: None)
        before, change, returned, reset = [seg["start"] for seg in tl["segs"]]
        self.assertEqual(renderer._appearance_at("NINA", reset), original)
        changed = renderer._appearance_at("NINA", returned)
        self.assertEqual(changed["shirt"], cartoon.COLORS["red"])
        self.assertEqual(changed["look"]["outfit"], "jacket")
        self.assertEqual(changed["hair_c"], original["hair_c"])
        self.assertEqual(changed["skin"], original["skin"])
        self.assertTrue(changed["glasses"])
        self.assertEqual(renderer._appearance_at("NINA", before), original)
        self.assertEqual(plan["characters"]["NINA"], original)

    def test_invalid_change_warns_without_silently_changing_costume(self):
        plan = cartoon.parse("character: NINA, woman\nscene: home\nstage: NINA wear shirt=unknown\nNINA: Hello.")
        self.assertTrue(any("clothing color" in warning for warning in plan["warnings"]))
        self.assertFalse(plan["scenes"][0]["lines"][0].get("stage"))

    def test_english_and_hindi_changes_are_inferred_but_negations_are_not(self):
        self.assertEqual(infer_change("Nina changes into a red jacket."), "outfit=jacket, shirt=red")
        self.assertEqual(infer_change("नीना ने लाल जैकेट पहनी।"), "outfit=jacket, shirt=red")
        for text in ("Nina did not put on a red jacket.", "Nina will change into a red jacket.",
                     "नीना ने लाल जैकेट नहीं पहनी।", "Nina sees a red jacket."):
            self.assertIsNone(infer_change(text))
        text, _ = understand.understand("character: NINA, woman\nscene: home\nNina changes into a red jacket.\nNINA: Hello.", "story")
        self.assertIn("stage: NINA wear outfit=jacket, shirt=red", text)


if __name__ == "__main__":
    unittest.main()
