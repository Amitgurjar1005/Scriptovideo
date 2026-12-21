import unittest

import cartoon


class AnimationStagingTests(unittest.TestCase):
    def make_stage(self, actions, location="park"):
        body = ["character: RAVI, boy", "scene: " + location]
        for action, text in actions:
            body.extend(("stage: RAVI " + action, "RAVI: " + text))
        plan = cartoon.parse("\n".join(body))
        width, height = cartoon.SIZES["720p"]
        timeline = cartoon.build_timeline(plan, width, height, progress=lambda *_: None, fake_audio=True)
        renderer = cartoon.Renderer(plan, timeline, width, height, "drawn", progress=lambda *_: None)
        return timeline, renderer.stage(0)

    def test_walking_changes_position_and_swings_legs(self):
        timeline, stage = self.make_stage([("walk", "I am walking.")])
        start = timeline["segs"][0]["start"]
        first = stage.state("RAVI", start + 0.2)
        later = stage.state("RAVI", start + 0.4)
        self.assertTrue(first["moving"] and later["moving"])
        self.assertNotEqual(first["x"], later["x"])
        self.assertNotEqual(first["legs"], later["legs"])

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


if __name__ == "__main__":
    unittest.main()
