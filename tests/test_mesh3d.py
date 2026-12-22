import unittest

import cartoon
import mesh3d


class CpuMeshTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
