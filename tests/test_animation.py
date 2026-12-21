import unittest
import copy

import cartoon
import understand


class AnimationStagingTests(unittest.TestCase):
    def test_cpu_perspective_projection_scales_and_raises_distant_marks(self):
        scale_front, floor_front = cartoon._perspective(0.0, 720, 676)
        scale_back, floor_back = cartoon._perspective(0.5, 720, 676)
        self.assertEqual(scale_front, 1.0)
        self.assertEqual(floor_front, 676)
        self.assertAlmostEqual(scale_back, 0.79)
        self.assertLess(floor_back, floor_front)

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
