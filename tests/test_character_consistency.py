import unittest

import cartoon


def setup_script(characters, scene_count=1):
    body = list(characters)
    for index in range(scene_count):
        body.extend(("scene: park", "RAVI: Hello!"))
    return cartoon._setup_plan("\n".join(body), [])


class CharacterConsistencyTests(unittest.TestCase):
    def test_visual_editor_round_trip_preserves_colors_accessories_and_auto_voice(self):
        script = "character: RAVI, boy, voice=en-IN-PrabhatNeural\nscene: park\nRAVI: Hello."
        cast = {"RAVI": {"type": "boy", "voice": "", "appearance": {
            "shirt": "#aa2233", "pants": "#223344", "hairstyle": "curly", "outfit": "hoodie",
            "glasses": "yes", "hat": "blue"}}}
        first = cartoon._setup_plan(script, [], cast=cast)["characters"]["RAVI"]
        self.assertIsNone(first["voice"])
        self.assertEqual(first["shirt"], (170, 34, 51))
        self.assertTrue(first["glasses"])
        resolved = cartoon.appearance_options(first)
        second = cartoon._setup_plan(script, [], cast={"RAVI": {"type": "boy", "voice": "", "appearance": resolved}})["characters"]["RAVI"]
        self.assertEqual(cartoon.appearance_options(second), resolved)

    def test_full_prepare_preserves_explicit_visual_and_voice_options(self):
        source = ("language: hi-IN\ncharacter: RAVI, boy, shirt=blue, hairstyle=side, eyes=round, "
                  "hat=red, glasses=yes, pitch=+10Hz\nscene: park\nRAVI: नमस्ते।")
        for kind in ("auto", "story"):
            text, notes, locale = cartoon.prepare(source, progress=lambda *_: None, kind=kind)
            plan = cartoon._setup_plan(text, notes)
            ravi = plan["characters"]["RAVI"]
            self.assertEqual(ravi["shirt"], cartoon.COLORS["blue"])
            self.assertEqual(ravi["look"]["hair"], "side")
            self.assertEqual(ravi["hat"], cartoon.COLORS["red"])
            self.assertTrue(ravi["glasses"])
            self.assertEqual(ravi["pitch"], "+10Hz")

    def test_same_name_customization_invalidates_sprite_without_mutating_old_pose(self):
        import copy
        original = cartoon._make_character("RAVI", "boy", {"shirt": "blue", "hairstyle": "side"})
        snapshot = copy.deepcopy(original)
        for style in ("vector", "cpu3d"):
            before = cartoon.draw_character(original, 140, character_style=style)[0].tobytes()
            customized = copy.deepcopy(original)
            customized["shirt"] = (220, 40, 40)
            after = cartoon.draw_character(customized, 140, character_style=style)[0].tobytes()
            self.assertNotEqual(before, after)
            self.assertEqual(before, cartoon.draw_character(original, 140, character_style=style)[0].tobytes())
        self.assertEqual(original, snapshot)

    def test_character_profile_is_shared_across_ten_scenes(self):
        plan = setup_script(["character: RAVI, boy, shirt=blue, glasses=yes"], scene_count=10)
        ravi = plan["characters"]["RAVI"]
        profile = (ravi["type"], ravi["shirt"], ravi["pants"], ravi["skin"], ravi["hair_c"], ravi["glasses"])

        self.assertEqual(len(plan["scenes"]), 10)
        self.assertTrue(all((plan["characters"]["RAVI"]["type"], plan["characters"]["RAVI"]["shirt"],
                             plan["characters"]["RAVI"]["pants"], plan["characters"]["RAVI"]["skin"],
                             plan["characters"]["RAVI"]["hair_c"], plan["characters"]["RAVI"]["glasses"]) == profile
                            for _ in plan["scenes"]))

    def test_two_boys_are_visually_distinguishable(self):
        plan = cartoon._setup_plan("character: RAVI, boy\ncharacter: ARJUN, boy\nscene: park\n"
                                   "RAVI: Hello!\nARJUN: Hi!", [])
        ravi, arjun = plan["characters"]["RAVI"], plan["characters"]["ARJUN"]
        self.assertNotEqual((ravi["shirt"], ravi["pants"], ravi["hair_c"]),
                            (arjun["shirt"], arjun["pants"], arjun["hair_c"]))

    def test_child_profile_is_shorter_than_adult_profile(self):
        child = cartoon._make_character("RAVI", "boy", {})
        adult = cartoon._make_character("MR SHARMA", "man", {})
        self.assertLess(child["h"], adult["h"])

    def test_accessory_is_part_of_the_persistent_profile(self):
        plan = setup_script(["character: RAVI, boy, glasses=yes, hat=red"])
        ravi = plan["characters"]["RAVI"]
        self.assertTrue(ravi["glasses"])
        self.assertIsNotNone(ravi["hat"])

    def test_manual_type_and_voice_overrides_are_applied(self):
        plan = cartoon._setup_plan("character: RAVI, man\nscene: park\nRAVI: Hello!", [],
                                   cast={"RAVI": {"type": "boy", "voice": "en-IN-PrabhatNeural"}})
        self.assertEqual(plan["characters"]["RAVI"]["type"], "boy")
        self.assertEqual(plan["characters"]["RAVI"]["voice"], "en-IN-PrabhatNeural")

    def test_seven_scene_characters_receive_distinct_layout_positions(self):
        names = ["RAVI", "PRIYA", "AMIT", "NEHA", "RAJ", "MINU", "KABIR"]
        script = "\n".join("character: %s, %s" % (name, "woman" if name in ("PRIYA", "NEHA", "MINU") else "man")
                           for name in names)
        script += "\nscene: park, " + ", ".join(names) + "\nRAVI: Hello, everyone!"
        plan = cartoon.parse(script)
        width, height = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        positions = renderer.layout(0)

        self.assertEqual(set(positions), set(names))
        self.assertEqual(len({round(positions[name]["x"]) for name in names}), len(names))


if __name__ == "__main__":
    unittest.main()
