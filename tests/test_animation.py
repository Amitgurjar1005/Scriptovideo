import unittest
import copy
import math
from unittest import mock

import cartoon
import understand
import staging


class AnimationStagingTests(unittest.TestCase):
    def test_object_transfer_has_one_owner_and_survives_scene_change(self):
        plan = cartoon.parse("character: NINA, woman\ncharacter: AMIT, man\nscene: park, NINA, AMIT\n"
                             "stage: NINA hold book\nNINA: I have a book.\n"
                             "stage: NINA give AMIT\nNINA: Here is the book for you to read and enjoy.\n"
                             "AMIT: Thank you for sharing this lovely book with me.\n"
                             "scene: home, NINA, AMIT\nAMIT: I still have the book.\n"
                             "stage: AMIT drop book\nAMIT: I am putting it down.")
        tl = cartoon.build_timeline(plan, 640, 360, fake_audio=True, progress=lambda *_: None)
        r = cartoon.Renderer(plan, tl, 640, 360, progress=lambda *_: None)
        stage = r.stage(0)
        at, giver, recipient = stage.transfers[0]
        self.assertEqual(stage.held_item(giver, at - 0.01), "book")
        self.assertIsNone(stage.held_item(recipient, at - 0.01))
        self.assertIsNone(stage.held_item(giver, at + 0.01))
        self.assertEqual(stage.held_item(recipient, at + 0.01), "book")
        home = r.stage(1)
        self.assertEqual(home.held_item("AMIT", tl["scenes"][1]["start"] + 0.1), "book")
        self.assertIsNone(home.held_item("AMIT", tl["segs"][-1]["start"] + 0.1))

    def test_released_animal_is_no_longer_hidden(self):
        plan = cartoon.parse("character: NINA, woman\ncharacter: KITTY, cat\nscene: park, NINA, KITTY\n"
                             "stage: NINA hold KITTY\nNINA: Here is my cat.\n"
                             "stage: NINA release KITTY\nNINA: Go play now.")
        tl = cartoon.build_timeline(plan, 320, 180, fake_audio=True, progress=lambda *_: None)
        stage = cartoon.Renderer(plan, tl, 320, 180, progress=lambda *_: None).stage(0)
        self.assertTrue(stage.is_held("KITTY", tl["segs"][0]["start"] + 0.1))
        self.assertFalse(stage.is_held("KITTY", tl["segs"][1]["start"] + 0.1))

    def test_cpu_perspective_projection_scales_and_raises_distant_marks(self):
        scale_front, floor_front = cartoon._perspective(0.0, 720, 676)
        scale_back, floor_back = cartoon._perspective(0.5, 720, 676)
        self.assertEqual(scale_front, 1.0)
        self.assertEqual(floor_front, 676)
        self.assertAlmostEqual(scale_back, 0.79)
        self.assertLess(floor_back, floor_front)

    def test_two_bone_fabrik_reaches_hand_target_and_preserves_bone_lengths(self):
        points = cartoon._fabrik_2d((0, 0), (12, 7), (9, 8), (4, 3))
        self.assertAlmostEqual(math.dist(points[0], points[1]), 9.0, places=5)
        self.assertAlmostEqual(math.dist(points[1], points[2]), 8.0, places=5)
        self.assertAlmostEqual(math.dist(points[2], (12, 7)), 0.0, places=5)

    def test_two_bone_fabrik_clamps_targets_beyond_reach(self):
        points = cartoon._fabrik_2d((0, 0), (40, 0), (9, 8), (3, 2))
        self.assertAlmostEqual(math.dist(points[0], points[-1]), 17.0, places=5)

    def make_stage(self, actions, location="park"):
        body = ["character: RAVI, boy", "scene: " + location]
        for action, text in actions:
            body.extend(("stage: RAVI " + action, "RAVI: " + text))
        plan = cartoon.parse("\n".join(body))
        width, height = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        return timeline, renderer.stage(0)

    def test_group_layout_places_center_deeper_than_outer_cast_for_perspective(self):
        body = ("character: ARUN, boy\ncharacter: BINA, girl\ncharacter: CHIRAG, boy\n"
                "scene: park, ARUN, BINA, CHIRAG\nARUN: Let us explore together.")
        plan = cartoon.parse(body)
        width, height = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        pos = renderer.layout(0)
        self.assertGreater(pos["ARUN"]["z"], pos["BINA"]["z"])
        self.assertGreater(pos["CHIRAG"]["z"], pos["BINA"]["z"])
        self.assertEqual(pos["BINA"]["z"], 0.0)

    def test_non_staged_group_frame_renders_with_depth_aware_sprite_scale(self):
        body = ("character: ARUN, boy\ncharacter: BINA, girl\ncharacter: CHIRAG, boy\n"
                "scene: park, ARUN, BINA, CHIRAG\nARUN: Let us explore together.")
        plan = cartoon.parse(body)
        width, height = 320, 180
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        renderer.prepare_backgrounds()
        frame = renderer.frame(timeline["segs"][0]["start"] + 0.5, preview_mouth=0)
        self.assertEqual(frame.size, (width, height))

    def test_staged_idle_character_keeps_layout_depth(self):
        body = ("character: ARUN, boy\ncharacter: BINA, girl\ncharacter: CHIRAG, boy\nscene: park\n"
                "stage: ARUN walk\nARUN: I will come over.\nBINA: Okay.\nCHIRAG: I am waiting.")
        plan = cartoon.parse(body)
        width, height = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        stage = renderer.stage(0)
        pos = renderer.layout(0)
        state = stage.state("CHIRAG", timeline["scenes"][0]["start"] + 0.2)
        self.assertAlmostEqual(state["z"], pos["CHIRAG"]["z"])

    def test_centripetal_walk_curve_passes_through_segment_endpoints(self):
        p1, p2 = (120.0, 0.08), (680.0, 0.24)
        self.assertEqual(staging.centripetal_catmull_rom((0, 0), p1, p2, (900, 0.1), 0.0), p1)
        self.assertEqual(staging.centripetal_catmull_rom((0, 0), p1, p2, (900, 0.1), 1.0), p2)

    def test_arc_length_walk_mapping_keeps_speed_nearly_constant(self):
        controls = ((-5.0, 0.0), (0.0, 0.0), (10.0, 0.0), (10.0, 10.0))
        table = staging.centripetal_arc_table(*controls)
        points = [staging.centripetal_catmull_rom(*controls,
                                                  staging.arc_length_parameter(table, i / 10.0))
                  for i in range(11)]
        steps = [math.hypot(b[0] - a[0], (b[1] - a[1]) * 0.35) for a, b in zip(points, points[1:])]
        self.assertLess(max(steps) / min(steps), 1.05)

    def test_tail_verlet_samples_are_deterministic_with_out_of_order_requests(self):
        plan = cartoon.parse("character: TOTO, dog\nscene: park\nTOTO: Hello!")
        width, height = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        dog = plan["characters"]["TOTO"]
        later = renderer._tail_secondary(dog, 0.0, 1.0, 3.0)
        renderer._tail_secondary(dog, 0.0, 0.25, 3.0)
        self.assertAlmostEqual(renderer._tail_secondary(dog, 0.0, 1.0, 3.0), later)
        self.assertLessEqual(abs(later), 38.0)

    def test_plant_and_water_actions_pose_character_and_grow_cpu_prop(self):
        script = ("character: RAVI, boy\nscene: park\nstage: RAVI plant plant\nRAVI: I plant the seed.\n"
                  "stage: RAVI water plant\nRAVI: I water the seedling.")
        plan = cartoon.parse(script)
        width, height = 320, 180
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        stage = renderer.stage(0)
        plant = stage.props["plant"]
        self.assertIsNotNone(plant.planted_at)
        self.assertEqual(len(plant.watered_at), 1)
        first = timeline["segs"][0]["start"]
        state = stage.state("RAVI", first + 1.0)
        self.assertEqual(state["arm"], "reach")
        self.assertGreater(state["lean"], 0)
        self.assertTrue(plant.layers(plant.planted_at))
        self.assertTrue(plant.layers(plant.watered_at[0] + 0.1))

    def test_two_characters_keep_separate_sides_of_shared_plant(self):
        body = ("character: RAVI, boy\ncharacter: PRIYA, girl\nscene: park\n"
                "stage: RAVI plant plant\nRAVI: I plant the seed.\n"
                "stage: PRIYA plant plant\nPRIYA: I plant it too.\n"
                "stage: RAVI water plant\nRAVI: I water the plant.\n"
                "stage: PRIYA water plant\nPRIYA: I water it too.")
        plan = cartoon.parse(body)
        width, height = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        stage = renderer.stage(0)
        prop_x = stage.props["plant"].x
        final_t = timeline["segs"][-1]["until"]
        ravi_x = stage.position("RAVI", final_t)[0]
        priya_x = stage.position("PRIYA", final_t)[0]
        self.assertLess(ravi_x, prop_x)
        self.assertGreater(priya_x, prop_x)
        self.assertGreater(abs(ravi_x - priya_x), width * 0.1)

    def test_carried_animal_stays_with_actor_across_scene_transition(self):
        source = ("One morning, Minu went to the park. A kitten was there.\n"
                  "Minu: I see a kitten.\nMinu picked up the kitten.\n"
                  "That evening Minu reached home with the kitten.\nGrandma: Welcome home.")
        understood, notes = understand.understand(source, "story")
        plan = cartoon.parse(understood)
        plan["warnings"] = notes + plan["warnings"]
        width, height = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None,
                                    character_style="cpu3d")
        pickup = next(seg for seg in timeline["segs"] if any(event.get("target") == "KITTEN"
                                                              for event in seg.get("stage") or []))
        park_stage = renderer.stage(pickup["scene"])
        self.assertEqual(park_stage.state("MINU", pickup["start"] + 0.7)["hold"], "KITTEN")
        home_scene = next(i for i, scene in enumerate(timeline["scenes"]) if scene["bg"] == "home")
        home_stage = renderer.stage(home_scene)
        home_t = timeline["scenes"][home_scene]["start"] + 0.2
        self.assertEqual(home_stage.state("MINU", home_t)["hold"], "KITTEN")
        self.assertTrue(home_stage.is_held("KITTEN", home_t))
        renderer.prepare_backgrounds()
        cached_poses = []
        draw = cartoon.draw_character
        def track_pose(*args, **kwargs):
            result = draw(*args, **kwargs)
            cached_poses.append((result[0], result[0].tobytes()))
            return result
        with mock.patch.object(cartoon, "draw_character", side_effect=track_pose):
            renderer.frame(home_t)
        self.assertTrue(cached_poses)
        for image, before in cached_poses:
            self.assertEqual(image.tobytes(), before, "Carrying a pet must not modify cached actor poses")

    def test_walking_changes_position_and_swings_legs(self):
        timeline, stage = self.make_stage([("walk", "I am walking.")])
        start = timeline["segs"][0]["start"]
        first = stage.state("RAVI", start + 0.2)
        later = stage.state("RAVI", start + 0.4)
        self.assertTrue(first["moving"] and later["moving"])
        self.assertNotEqual(first["x"], later["x"])
        self.assertNotEqual(first["legs"], later["legs"])

    def test_walking_frames_change_as_the_character_moves(self):
        plan = cartoon.parse("character: RAVI, boy\nscene: park\nstage: RAVI walk\nRAVI: I am walking.")
        width, height = cartoon.SIZES["720p"]
        frame_timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, frame_timeline, width, height, "drawn", progress=lambda *_: None)
        renderer.prepare_backgrounds()
        start = frame_timeline["segs"][0]["start"]
        first = renderer.frame(start + 0.2).tobytes()
        second = renderer.frame(start + 0.4).tobytes()
        self.assertNotEqual(first, second)

    def test_spoken_walk_tag_moves_a_centered_character(self):
        script = ("character: RAVI, boy\nscene: park\n"
                  "RAVI: I can walk around the big tree and wave to my friends.")
        plan = cartoon.parse(understand.understand(script)[0])
        self.assertIn("walk", plan["scenes"][0]["lines"][0]["actions"])
        plain_plan = copy.deepcopy(plan)
        plain_plan["scenes"][0]["lines"][0]["actions"].remove("walk")
        outputs = []
        for current in (plan, plain_plan):
            current["anim"] = cartoon.anim_options("simple", current.get("style"))
            width, height = cartoon.SIZES["720p"]
            timeline = cartoon.build_timeline(current, width, height, progress=lambda *_: None, fake_audio=True)
            renderer = cartoon.Renderer(current, timeline, width, height, "drawn", progress=lambda *_: None)
            renderer.prepare_backgrounds()
            start = timeline["segs"][0]["start"]
            outputs.append(renderer.frame(start + 1.2, preview_mouth=0).tobytes())
        self.assertNotEqual(outputs[0], outputs[1])

    def test_running_moves_faster_than_walking(self):
        walk_tl, walk = self.make_stage([("walk", "I am walking.")])
        run_tl, run = self.make_stage([("run", "I am running.")])
        walk_start = walk_tl["segs"][0]["start"]
        run_start = run_tl["segs"][0]["start"]
        walk_distance = abs(walk.state("RAVI", walk_start + 0.5)["x"] - walk.state("RAVI", walk_start + 0.2)["x"])
        run_distance = abs(run.state("RAVI", run_start + 0.5)["x"] - run.state("RAVI", run_start + 0.2)["x"])
        self.assertGreater(run_distance, walk_distance)

    def test_sitting_uses_the_chair_position(self):
        timeline, stage = self.make_stage([("sit chair", "I sit down.")])
        state = stage.state("RAVI", timeline["segs"][0]["start"] + 0.2)
        self.assertEqual(state["pose"], "sit")
        self.assertEqual(state["prop"], "chair")
        self.assertAlmostEqual(state["x"], stage.props["chair"].x)

    def test_sleep_and_wake_have_distinct_states(self):
        timeline, stage = self.make_stage([("sleep bed", "I am asleep."), ("wake", "I wake up.")],
                                          location="bedroom")
        sleep_start = timeline["segs"][0]["start"]
        wake_start = timeline["segs"][1]["start"]
        self.assertTrue(stage.state("RAVI", sleep_start + 0.2)["sleeping"])
        self.assertFalse(stage.state("RAVI", wake_start + 1.1)["sleeping"])

    def test_waking_rotates_smoothly_from_lying_to_sitting(self):
        timeline, stage = self.make_stage([("sleep bed", "I am asleep."), ("wake", "I wake up.")],
                                          location="bedroom")
        wake_start = timeline["segs"][1]["start"]
        early = stage.state("RAVI", wake_start + 0.05)["rot"]
        middle = stage.state("RAVI", wake_start + 0.45)["rot"]
        late = stage.state("RAVI", wake_start + 0.85)["rot"]
        self.assertGreater(early, middle)
        self.assertGreater(middle, late)
        self.assertAlmostEqual(middle, 45.0, delta=1.0)

    def test_book_stays_attached_to_the_character(self):
        timeline, stage = self.make_stage([("hold book", "I am holding a book.")])
        start = timeline["segs"][0]["start"]
        self.assertEqual(stage.state("RAVI", start + 0.2)["hold"], "book")

    def test_walk_to_character_targets_the_other_character_position(self):
        plan = cartoon.parse("character: RAVI, boy\ncharacter: PRIYA, woman\nscene: park, RAVI, PRIYA\n"
                             "stage: RAVI walkto PRIYA\nRAVI: Hello, Priya!")
        width, height = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        stage = renderer.stage(0)
        start = timeline["segs"][0]["start"]
        state = stage.state("RAVI", start + 2.0)
        target_x = stage.position("PRIYA", start + 2.0)[0]
        self.assertLess(abs(state["x"] - target_x), width * 0.2)

    def test_enter_then_exit_eventually_hides_character(self):
        plan = cartoon.parse("character: RAVI, boy\nscene: park\nstage: RAVI enter\nRAVI: Hello!\n"
                             "stage: RAVI exit\nRAVI: Goodbye!")
        width, height = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        stage = renderer.stage(0)
        last = timeline["segs"][-1]
        state = stage.state("RAVI", last["start"] + last["dur"] + 1.0)
        self.assertTrue(state["hidden"])


if __name__ == "__main__":
    unittest.main()
