import hashlib
import threading
import unittest
from types import SimpleNamespace
from server.owner_workers import run_batch


class UnifiedOwnerWorkerTests(unittest.TestCase):
    def run_jobs(self, jobs):
        return run_batch(SimpleNamespace(execution_slots=threading.BoundedSemaphore(4)),
                         {"tasks": jobs, "max_parallel": 3})

    def test_signed_batch_local_adapters(self):
        receipt = self.run_jobs([
            {"id": "W10", "kind": "evidence.sha256", "args": {"text": "KRAL"}},
            {"id": "W11", "kind": "python.syntax", "args": {"text": "x = 42"}},
            {"id": "W18", "kind": "code.search", "args": {"text": "abc\ndef\nabc", "query": "abc"}},
        ])
        self.assertEqual(receipt["executed_tasks"], 3)
        self.assertEqual(receipt["provider_calls"], 0)
        self.assertEqual(receipt["results"][0]["result"]["sha256"], hashlib.sha256(b"KRAL").hexdigest())
        self.assertEqual(receipt["results"][1]["status"], "COMPLETED_LOCAL_READ")
        self.assertEqual(receipt["results"][2]["result"]["matching_lines"], [1, 3])

    def test_role_scope_and_payload_bounds(self):
        for job in [
            {"id": "W01", "kind": "python.syntax", "args": {"text": "x = 42"}},
            {"id": "W11", "kind": "python.syntax", "args": {"text": "x" * 8193}},
            {"id": "W18", "kind": "code.search", "args": {"text": "x", "query": ""}},
        ]:
            with self.subTest(job=job["kind"]), self.assertRaises(ValueError):
                self.run_jobs([job])

    def test_invalid_python_is_not_success(self):
        receipt = self.run_jobs([{"id": "W11", "kind": "python.syntax", "args": {"text": "def :"}}])
        self.assertEqual(receipt["results"][0]["status"], "BLOCKED_LOCAL_READ")
