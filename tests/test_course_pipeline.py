"""The one-command pipeline (Phase 9): order, stops, resuming and the report, with stand-in steps."""

import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from preppath import course_pipeline as flow
from scripts import pipeline as script


class Steps:
    """Stand-in steps that record their calls; `plan` says what each one does."""

    def __init__(self, **plan):
        self.plan, self.calls = plan, []

    def __call__(self):
        return {name: (lambda name=name: self.step(name)) for name in flow.STEPS}

    def step(self, name):
        self.calls.append(name)
        outcome = self.plan.get(name, "done")
        if outcome == "fail":
            raise ConnectionError("Drive did not answer")
        if outcome == "wait":
            return flow.StepResult(flow.WAITING, ["3 files: 1 reviewed"], [("notes/L2.pdf", "not reviewed yet")],
                                   "review the files")
        return flow.StepResult(flow.DONE, [f"{name} ok"], [("bad.pdf", "could not be parsed")] if name == "index" else [])


class FlowTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name) / "pipeline" / "XY101.json"

    def test_all_steps_in_order(self):
        steps = Steps()
        state = flow.run("XY101", steps(), self.state)
        self.assertEqual(steps.calls, list(flow.STEPS))
        self.assertTrue(state.complete)
        self.assertEqual(flow.resume_point(flow.load_state(self.state)), "fetch")  # a new run starts again

    def test_waiting_for_review_stops_and_the_next_run_starts_there(self):
        steps = Steps(review="wait")
        state = flow.run("XY101", steps(), self.state)
        self.assertEqual(steps.calls, ["fetch", "review"])
        self.assertEqual((state.stopped_at, state.steps["review"].status), ("review", flow.WAITING))
        again = Steps()
        state = flow.run("XY101", again(), self.state)
        self.assertEqual(again.calls, ["review", "index", "upload"])  # fetch is not repeated
        self.assertTrue(state.steps["fetch"].earlier)
        self.assertTrue(state.complete)

    def test_a_failure_is_recorded_and_resumed(self):
        steps = Steps(index="fail")
        state = flow.run("XY101", steps(), self.state)
        self.assertEqual(state.steps["index"].status, flow.FAILED)
        self.assertIn("ConnectionError: Drive did not answer", state.steps["index"].summary[0])
        self.assertNotIn("upload", state.steps)
        again = Steps()
        flow.run("XY101", again(), self.state)
        self.assertEqual(again.calls, ["index", "upload"])

    def test_a_killed_run_starts_again_at_the_step_it_was_in(self):
        steps = Steps()
        flow.run("XY101", steps(), self.state)
        data = json.loads(self.state.read_text(encoding="utf-8"))
        data["stopped_at"], data["finished"] = "index", ""  # as left while index was running
        data["steps"]["index"]["status"] = flow.RUNNING
        self.state.write_text(json.dumps(data), encoding="utf-8")
        again = Steps()
        flow.run("XY101", again(), self.state)
        self.assertEqual(again.calls, ["index", "upload"])

    def test_start_at_a_chosen_step(self):
        steps = Steps()
        flow.run("XY101", steps(), self.state, start="upload")
        self.assertEqual(steps.calls, ["upload"])
        with self.assertRaises(ValueError):
            flow.run("XY101", steps(), self.state, start="parse")

    def test_report_lists_steps_problems_and_next_action(self):
        state = flow.run("XY101", Steps(review="wait")(), self.state)
        text = flow.report(state)
        self.assertIn("Stopped at **review** (waiting)", text)
        self.assertIn("## Owner's review: waiting", text)
        self.assertIn("- notes/L2.pdf: not reviewed yet", text)
        self.assertIn("**Next:** review the files", text)
        self.assertIn("## Parse, chunk and index", text)
        self.assertIn("- Not reached.", text)
        done = flow.report(flow.run("XY101", Steps()(), self.state))
        self.assertIn("- bad.pdf: could not be parsed", done)
        self.assertIn("(in an earlier run)", done)  # fetch came from the run before


class ReviewStepTest(unittest.TestCase):
    """The review step waits until every downloaded file has a saved decision."""

    def review(self, rows):
        files = types.SimpleNamespace(database=":memory:", review_csv=Path("XY101.csv"))
        args = types.SimpleNamespace(offline=True, permission_confirmed=False)
        course = types.SimpleNamespace(code="XY101")
        step = script.steps(args, course, files)["review"]
        with mock.patch.object(script, "Store", mock.MagicMock()), \
                mock.patch.object(script.ingest, "write_review", lambda *a: 0), \
                mock.patch.object(script, "load_review", lambda path: {r["path"]: r for r in rows}):
            return step()

    def row(self, path, reviewed="2026-12-03", approved="yes", status="downloaded"):
        return {"path": path, "reviewed": reviewed, "approved": approved, "status": status}

    def test_waits_for_unreviewed_files(self):
        result = self.review([self.row("a.pdf"), self.row("b.pdf", reviewed="", approved="no"),
                              self.row("gone.pdf", reviewed="", status="missing")])  # a missing file does not count
        self.assertEqual(result.status, flow.WAITING)
        self.assertEqual(result.problems, [("b.pdf", "not reviewed yet")])
        self.assertIn("2 files: 1 reviewed, 1 approved.", result.summary[0])
        self.assertIn("admin_app.py", result.next_action)

    def test_waits_when_nothing_is_approved(self):
        result = self.review([self.row("a.pdf", approved="no")])
        self.assertEqual(result.status, flow.WAITING)
        self.assertIn("no file is approved", result.next_action)

    def test_done_when_every_file_is_reviewed(self):
        self.assertEqual(self.review([self.row("a.pdf"), self.row("b.pdf", approved="no")]).status, flow.DONE)


class UploadStepTest(unittest.TestCase):
    """The upload step chooses files like scripts.upload_index, with the same options."""

    def upload(self, **options):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        files = types.SimpleNamespace(review_csv=Path("XY101.csv"))
        args = types.SimpleNamespace(**{"offline": True, "permission_confirmed": False, "include_scans": False,
                                        "include_flagged": False, **options})
        step = script.steps(args, types.SimpleNamespace(code="XY101"), files)["upload"]
        seen = {}

        def select(review, scans, flagged):
            seen.update(scans=scans, flagged=flagged)
            return script.upload.Selection()

        with mock.patch.object(script, "load_review", lambda path: {}), \
                mock.patch.object(script.upload, "select_files", select), \
                mock.patch.object(config, "REPORTS_DIR", Path(folder.name)):
            result = step()
        return seen, result

    def test_flagged_files_only_when_asked(self):
        seen, result = self.upload()
        self.assertEqual(seen, {"scans": False, "flagged": False})
        self.assertIn("Dry run", " ".join(result.summary))
        seen, result = self.upload(include_flagged=True)
        self.assertEqual(seen, {"scans": False, "flagged": True})
        self.assertIn("privacy-flagged files included", result.summary[0])


class CommandTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        courses = self.root / "courses.json"
        courses.write_text(json.dumps({"courses": [
            {"code": "XY101", "name": "X", "drive_folders": ["https://drive.google.com/drive/folders/abc"]}]}),
            encoding="utf-8")
        for name, value in (("COURSES_FILE", courses), ("PIPELINE_DIR", self.root / "pipeline"),
                            ("REPORTS_DIR", self.root / "reports"), ("DATA_DIR", self.root)):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_unknown_course(self):
        self.assertEqual(script.main(["run", "--course", "ZZ999"]), 1)

    def test_run_writes_state_and_report_and_waits(self):
        with mock.patch.object(script, "steps", lambda *a: Steps(review="wait")()):
            self.assertEqual(script.main(["run", "--course", "XY101"]), 0)  # waiting for the owner is not an error
        self.assertTrue((self.root / "pipeline" / "XY101.json").exists())
        self.assertIn("Stopped at **review**", (self.root / "reports" / "XY101_pipeline.md").read_text(encoding="utf-8"))
        with mock.patch.object(script, "steps", lambda *a: Steps(index="fail")()):
            self.assertEqual(script.main(["run", "--course", "XY101"]), 1)  # a failure is
        self.assertEqual(script.main(["status", "--course", "XY101"]), 0)


if __name__ == "__main__":
    unittest.main()
