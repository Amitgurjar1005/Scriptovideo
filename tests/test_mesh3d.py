import unittest

import cartoon
import mesh3d


class CpuMeshTests(unittest.TestCase):
    def test_held_props_have_distinct_shapes_and_follow_the_acting_hand(self):
        c = cartoon._make_character("RAVI", "boy", {})
        outputs = [mesh3d.render_character(c, 160, hold=prop, arm="reach")[0].tobytes()
                   for prop in ("book", "cup", "phone", "ball", "flower", "umbrella")]
        self.assertEqual(len(set(outputs)), 6)
        left = mesh3d.render_character(c, 160, hold="book", arm="reach", side=-1)[0]
        right = mesh3d.render_character(c, 160, hold="book", arm="reach", side=1)[0]
        self.assertNotEqual(left.tobytes(), right.tobytes())

    def test_blink_closes_eye_whites_and_dot_eyes(self):
        import numpy as np
        for eye in ("round", "dot"):
            c = cartoon._make_character("RAVI", "boy", {"eyes": eye, "skin": "tan"})
            opened = mesh3d.render_character(c, 180)[0]
            closed = mesh3d.render_character(c, 180, blink=True)[0]
            self.assertNotEqual(opened.tobytes(), closed.tobytes())
            if eye == "round":
                def whites(image):
                    a = np.asarray(image)
                    return ((a[:, :, :3] > 235).all(axis=2) & (a[:, :, 3] > 0)).sum()
                self.assertLess(whites(closed), whites(opened))

    def test_direction_changes_head_geometry_and_speech_hints_preserve_silence(self):
        c = cartoon._make_character("RAVI", "boy", {"hairstyle": "side", "hat": "red"})
        left = mesh3d.render_character(c, 180, look=-1)[0]
        right = mesh3d.render_character(c, 180, look=1)[0]
        self.assertNotEqual(left.getchannel("A").tobytes(), right.getchannel("A").tobytes())
        silent = mesh3d.render_character(c, 180, mouth=0)[0]
        self.assertEqual(silent.tobytes(), mesh3d.render_character(c, 180, mouth=0, viseme="round")[0].tobytes())
        rounded = mesh3d.render_character(c, 180, mouth=2, viseme="round")[0]
        wide = mesh3d.render_character(c, 180, mouth=2, viseme="wide")[0]
        self.assertNotEqual(rounded.tobytes(), wide.tobytes())

    def test_z_buffer_keeps_nearer_triangle_over_farther_triangle(self):
        vertices = [
            (-20, -10, 0, 0, 0, 1, (220, 20, 20)),
            (20, -10, 0, 0, 0, 1, (220, 20, 20)),
            (0, 30, 0, 0, 0, 1, (220, 20, 20)),
            (-20, -10, 10, 0, 0, 1, (20, 220, 20)),
            (20, -10, 10, 0, 0, 1, (20, 220, 20)),
            (0, 30, 10, 0, 0, 1, (20, 220, 20)),
        ]
        image = mesh3d._raster(vertices, [(0, 1, 2), (3, 4, 5)], 64, 64, 1.0)
        self.assertGreater(image.getpixel((32, 22))[1], image.getpixel((32, 22))[0])

    def test_low_poly_character_is_transparent_and_deterministic(self):
        c = {"skin": (205, 150, 110), "shirt": (50, 125, 230), "pants": (40, 70, 155),
             "hair_c": (60, 42, 32), "kid": True, "male": True, "look": {}}
        a = mesh3d.render_character(c, 100, mouth=1, arm=("wave", 45))
        b = mesh3d.render_character(c, 100, mouth=1, arm=("wave", 45))
        self.assertEqual(a[0].size, b[0].size)
        self.assertEqual(a[0].tobytes(), b[0].tobytes())
        self.assertIsNotNone(a[0].getbbox())
        self.assertEqual(a[0].mode, "RGBA")

    def test_renderer_can_select_cpu3d_for_a_full_frame(self):
        plan = cartoon.parse("character: RAVI, boy\nscene: park\nRAVI: Hello!")
        width, height = 320, 180
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "ai", progress=lambda *_: None,
                                    character_style="cpu3d")
        self.assertEqual(renderer.bg_mode, "drawn")
        renderer.prepare_backgrounds()
        frame = renderer.frame(timeline["segs"][0]["start"] + 1.2, preview_mouth=0)
        self.assertEqual(frame.size, (width, height))

    def test_cpu3d_animal_has_volume_and_animated_tail_input(self):
        dog = cartoon._make_character("TOTO", "dog", {})
        still = mesh3d.render_character(dog, 90, arm=("tail", -25))[0]
        wag = mesh3d.render_character(dog, 90, arm=("tail", 30))[0]
        self.assertEqual(still.size, wag.size)
        self.assertNotEqual(still.tobytes(), wag.tobytes())
        self.assertIsNotNone(still.getbbox())

    def test_cpu3d_expression_changes_brows_deterministically(self):
        c = {"skin": (205, 150, 110), "shirt": (50, 125, 230), "pants": (40, 70, 155),
             "hair_c": (60, 42, 32), "kid": True, "male": True, "look": {}}
        happy = mesh3d.render_character(c, 150, expr="happy")[0]
        angry = mesh3d.render_character(c, 150, expr="angry")[0]
        angry_repeat = mesh3d.render_character(c, 150, expr="angry")[0]
        self.assertNotEqual(happy.tobytes(), angry.tobytes())
        self.assertEqual(angry.tobytes(), angry_repeat.tobytes())

    def test_cpu3d_emotion_shapes_change_eyes_and_mouth(self):
        c = {"skin": (205, 150, 110), "shirt": (50, 125, 230), "pants": (40, 70, 155),
             "hair_c": (60, 42, 32), "kid": True, "male": True, "look": {}}
        expressions = ("happy", "sad", "angry", "surprised", "think", "laugh")
        closed = [mesh3d.render_character(c, 150, expr=expr)[0].tobytes() for expr in expressions]
        talking = [mesh3d.render_character(c, 150, mouth=2, expr=expr)[0].tobytes() for expr in expressions]
        self.assertEqual(len(set(closed)), len(expressions))
        self.assertEqual(len(set(talking)), len(expressions))

    def test_fabrik_arm_keeps_bone_lengths_and_reaches_target(self):
        root, elbow, hand = mesh3d.fabrik_arm((0, 0), (13, 12), (8, 7))
        self.assertAlmostEqual(((elbow[0] - root[0]) ** 2 + (elbow[1] - root[1]) ** 2) ** 0.5,
                               10.4, delta=0.15)
        self.assertAlmostEqual(((hand[0] - elbow[0]) ** 2 + (hand[1] - elbow[1]) ** 2) ** 0.5,
                               11.0, delta=0.15)
        self.assertAlmostEqual(hand[0], 13, delta=1e-5)
        self.assertAlmostEqual(hand[1], 12, delta=1e-5)

    def test_cpu3d_plant_pose_reaches_below_the_torso(self):
        c = {"skin": (205, 150, 110), "shirt": (50, 125, 230), "pants": (40, 70, 155),
             "hair_c": (60, 42, 32), "kid": True, "male": True, "look": {}}
        standing = mesh3d.render_character(c, 140, arm="reach", pose="stand")[0]
        planting = mesh3d.render_character(c, 140, arm="reach", pose="plant", lean=20)[0]
        self.assertNotEqual(standing.tobytes(), planting.tobytes())

    def test_profile_accessories_and_outfit_patterns_change_cpu3d_appearance(self):
        c = {"skin": (205, 150, 110), "shirt": (50, 125, 230), "pants": (40, 70, 155),
             "hair_c": (60, 42, 32), "kid": False, "male": True,
             "look": {"hair": "short", "outfit": "shirt", "eyes": "round"}}
        base = mesh3d.render_character(c, 150)[0]
        dressed = dict(c, glasses=True, look={"hair": "curly", "outfit": "stripes", "eyes": "big",
                                              "freckles": True, "mustache": True})
        detailed = mesh3d.render_character(dressed, 150)[0]
        self.assertNotEqual(base.tobytes(), detailed.tobytes())

    def test_cpu3d_outfit_and_mouth_profiles_are_independent_and_deterministic(self):
        common = {"skin": (205, 150, 110), "shirt": (50, 125, 230), "pants": (40, 70, 155),
                  "hair_c": (60, 42, 32), "kid": False, "male": True}
        shirt = dict(common, look={"hair": "short", "outfit": "shirt", "mouth": "smile"})
        jacket = dict(common, look={"hair": "short", "outfit": "jacket", "mouth": "smile"})
        smirk = dict(common, look={"hair": "short", "outfit": "shirt", "mouth": "smirk"})
        shirt_img = mesh3d.render_character(shirt, 150, mouth=1)[0]
        jacket_img = mesh3d.render_character(jacket, 150, mouth=1)[0]
        smirk_img = mesh3d.render_character(smirk, 150, mouth=1)[0]
        self.assertNotEqual(shirt_img.tobytes(), jacket_img.tobytes())
        self.assertNotEqual(shirt_img.tobytes(), smirk_img.tobytes())
        self.assertEqual(smirk_img.tobytes(), mesh3d.render_character(smirk, 150, mouth=1)[0].tobytes())


if __name__ == "__main__":
    unittest.main()
