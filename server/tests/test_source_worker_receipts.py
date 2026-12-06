import unittest
from pathlib import Path
from subprocess import CalledProcessError
from unittest.mock import patch
from server import source_worker_receipts as worker


class SourceWorkerTests(unittest.TestCase):
    def test_plan_contains_50_unique_jobs_and_12_roles(self):
        self.assertEqual(len(worker.PLAN), 50)
        self.assertEqual(len({(a, c) for a, _, c in worker.PLAN}), 50)
        self.assertEqual(len({b for _, b, _ in worker.PLAN}), 12)

    def test_bad_pins_block_before_git_and_fanout(self):
        with patch.object(worker, "git") as git:
            with self.assertRaises(ValueError):
                worker.run({"kral": (Path("."), "main"),
                            "omega": (Path("."), "a" * 40)})
            git.assert_not_called()

    def test_concurrency_above_four_is_blocked(self):
        with self.assertRaises(ValueError):
            worker.run({}, workers=5)

    def test_missing_blob_has_no_digest(self):
        with patch.object(worker, "git", side_effect=CalledProcessError(128, "git")):
            r = worker.run_slot(1, worker.PLAN[0], {"kral": (Path("."), "a" * 40)})
            self.assertEqual(r["status"], "BLOCKED")
            self.assertNotIn("sha256", r)

    def test_symlink_is_not_inspected(self):
        with patch.object(worker, "git", return_value=b"120000 blob " + b"a" * 40 + b"\tserver/gateway.py\x00") as git:
            r = worker.run_slot(1, worker.PLAN[0], {"kral": (Path("."), "a" * 40)})
            self.assertEqual(r["status"], "BLOCKED")
            self.assertEqual(git.call_count, 1)

    def test_invalid_python_and_non_json_rejected(self):
        with self.assertRaises(SyntaxError):
            worker.inspect_blob("a.py", b"def x(")
        with self.assertRaises(ValueError):
            worker.inspect_blob("a.json", b"{")

    def test_text_source_has_no_syntax_or_execution_claim(self):
        self.assertEqual(worker.inspect_blob("a.mjs", b"not parsed"), "source_bytes")
