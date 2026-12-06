import asyncio
import hashlib
import unittest
from worker_fleet.registry import run_worker, WORKERS


class UnifiedWorkerTests(unittest.TestCase):
    def invoke(self, role, payload):
        worker = next(w for w in WORKERS if w.role == role)
        return asyncio.run(run_worker(worker.id, payload))["result"]

    def test_python_syntax(self):
        result = self.invoke("python_build", {"text": "def answer():\n    return 42\n"})
        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["operation"], "python_syntax_check")
        self.assertEqual(self.invoke("python_build", {"text": "def :"})["status"], "FAILED")

    def test_evidence_digest(self):
        result = self.invoke("evidence_ledger", {"text": "KRAL"})
        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["sha256"], hashlib.sha256(b"KRAL").hexdigest())

    def test_code_search_literal(self):
        result = self.invoke("code_search", {"text": "abc\ndef\nabc\n", "query": "abc"})
        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["matching_lines"], [1, 3])

    def test_bounds_and_unconfigured(self):
        self.assertEqual(self.invoke("python_build", {"text": "x" * 65537})["status"], "DENIED")
        self.assertEqual(self.invoke("repo_inventory", {"text": "x"})["status"], "NOT_CONFIGURED")
        self.assertEqual(self.invoke("code_search", {"text": "x", "query": ""})["status"], "DENIED")
