import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

# The job tests cover app.py's queue and file-publish boundary, not the renderer.
# Keep them runnable without the optional rendering dependencies installed.
sys.modules.setdefault("cartoon", types.ModuleType("cartoon"))
sys.modules.setdefault("script2video", types.ModuleType("script2video"))
sys.modules["script2video"].DEFAULT_VOICE = "test-voice"
import app


class RenderJobTests(unittest.TestCase):
    def test_render_is_published_after_success_with_unique_name(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "OUT_DIR", folder):
            def build_video(script, output, **kwargs):
                with open(output, "wb") as stream:
                    stream.write(b"video")

            with patch.object(app.s2v, "build_video", side_effect=build_video, create=True):
                jobs = []
                for job_id in ("a" * 32, "b" * 32):
                    app.JOBS[job_id] = {"state": "running", "log": []}
                    app.run_job(job_id, {"script": "A test script", "name": "test"})
                    jobs.append(app.JOBS.pop(job_id))

            self.assertEqual([job["state"] for job in jobs], ["done", "done"])
            self.assertNotEqual(jobs[0]["file"], jobs[1]["file"])
            self.assertTrue(all(os.path.isfile(os.path.join(folder, job["file"])) for job in jobs))
            self.assertFalse(any("partial" in name for name in os.listdir(folder)))

    def test_failed_render_does_not_leave_library_video(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "OUT_DIR", folder):
            def fail_after_partial(script, output, **kwargs):
                with open(output, "wb") as stream:
                    stream.write(b"partial")
                raise RuntimeError("render failed")

            app.JOBS["failure"] = {"state": "running", "log": []}
            with patch.object(app.s2v, "build_video", side_effect=fail_after_partial, create=True), \
                    patch.object(app.traceback, "print_exc"):
                app.run_job("failure", {"script": "A test script", "name": "test"})
            self.assertEqual(app.JOBS.pop("failure")["state"], "error")
            self.assertEqual(os.listdir(folder), [])

    def test_render_queue_is_bounded(self):
        self.assertEqual(app.JOB_QUEUE.maxsize, 3)


if __name__ == "__main__":
    unittest.main()
