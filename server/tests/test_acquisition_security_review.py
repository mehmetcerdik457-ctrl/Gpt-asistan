"""Independent regression probes for source activation and owner revocation.

Uses actual SQLite/files and fault injection at the source/adapter boundary;
no provider, production deployment, or physical-device claim.
"""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from server.acquisition import Runtime, AcquisitionDenied
from server.capability_lifecycle import Registry, Refused
from server.gateway import Store, Denied


class AcquisitionSecurityReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.sources = root / "sources"
        self.sources.mkdir()
        self.store = Store(root / "private.sqlite3")
        self.runtime = Runtime(self.store, str(self.sources))
        self.recipe = self.sources / "filter.json"
        self.recipe.write_text(json.dumps({
            "version": 1, "id": "status.filter", "operation": "text.filter_lines",
            "needle": "ERROR", "case_sensitive": False, "limit": 5,
        }))
        self.sha = hashlib.sha256(self.recipe.read_bytes()).hexdigest()
        self.acquire = {"action": "acquire", "source_id": self.recipe.name,
                        "expected_sha256": self.sha, "request_id": "review-acquire-1"}

    def activate(self):
        self.assertEqual(self.runtime.acquire(self.acquire)["status"], "TESTED")

    def test_failed_activation_cannot_leave_reused_registry_enabled(self):
        with patch.object(Registry, "test_registered", side_effect=Refused("SELF_TEST_FAILURE")):
            result = self.runtime.acquire(self.acquire)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(any(row["active"] for row in self.runtime.capabilities()))
        with self.assertRaises(Refused):
            Registry(self.store.path).run_bytes("status.filter", b"ERROR must not run")

    def test_owner_disable_blocks_both_http_runtime_and_existing_registry(self):
        self.activate()
        self.runtime.acquire({"action": "disable", "capability_id": "status.filter"})
        with self.assertRaisesRegex(Refused, "DISABLED"):
            Registry(self.store.path).run_bytes("status.filter", b"ERROR blocked")

    def test_completed_task_retry_returns_receipt_after_owner_revocation(self):
        self.activate()
        (self.sources / "input.md").write_text("OK\nERROR first\n")
        request = {"action": "run", "source_id": "input.md",
                   "command": "Eşleşen satırları bul", "request_id": "review-task-123"}
        first = self.runtime.tasks(request)
        self.assertEqual(first["task"]["output"]["lines"], ["ERROR first"])
        self.runtime.acquire({"action": "disable", "capability_id": "status.filter"})
        restarted = Runtime(self.store, str(self.sources))
        self.assertEqual(restarted.tasks(request), first)
        self.assertEqual(len(restarted.tasks({"action": "list"})["tasks"]), 1)

    def test_source_disappearing_on_second_open_has_persisted_blocked_receipt(self):
        with patch("server.acquisition._open_beneath", side_effect=FileNotFoundError("private path")):
            first = self.runtime.acquire(self.acquire)
        self.assertEqual(first["status"], "BLOCKED")
        self.assertNotIn("private path", json.dumps(first))
        self.assertEqual(self.runtime.acquire(self.acquire), first)

    def test_unbound_existing_capabilities_do_not_silently_change_owner(self):
        self.activate()
        with self.assertRaises(Denied) as rejected:
            self.store.bind_owner("new-owner", "a" * 64)
        self.assertEqual(rejected.exception.code, "UNBOUND_EXISTING_STORE_REQUIRES_OWNER_MIGRATION")

    def test_malformed_inputs_are_rejected_before_request_reservation(self):
        task = {"action": "run", "source_id": "input.md", "command": "SHA-256 hesapla",
                "request_id": "review-invalid-request"}
        bad_sources = (None, [], {}, 7, "", "x" * 513, "line\nbreak.md")
        for value in bad_sources:
            with self.subTest(source_id=value):
                with self.assertRaisesRegex(AcquisitionDenied, "SOURCE_ID_INVALID"):
                    self.runtime.acquire({**self.acquire, "source_id": value})
                with self.assertRaisesRegex(AcquisitionDenied, "SOURCE_ID_INVALID"):
                    self.runtime.tasks({**task, "source_id": value})
        for value in (None, [], {}, 7, "", "x" * 501, "SHA-256\nhesapla"):
            with self.subTest(command=value):
                with self.assertRaisesRegex(AcquisitionDenied, "COMMAND_INVALID"):
                    self.runtime.tasks({**task, "command": value})
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kral_requests").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kral_tasks").fetchone()[0], 0)

    def test_task_listing_respects_count_and_utf8_byte_budget(self):
        self.activate()
        (self.sources / "input.md").write_text("ERROR " + "😀" * 3500)
        for index in range(25):
            result = self.runtime.tasks({"action": "run", "source_id": "input.md",
                                         "command": "Eşleşen satırları bul",
                                         "request_id": f"review-budget-{index:03d}"})
            self.assertEqual(result["task"]["state"], "COMPLETED")
        listed = self.runtime.tasks({"action": "list"})
        self.assertTrue(listed["truncated"])
        self.assertGreater(len(listed["tasks"]), 0)
        self.assertLessEqual(len(listed["tasks"]), 20)
        raw = json.dumps(listed, ensure_ascii=False, separators=(",", ":")).encode()
        self.assertLessEqual(len(raw), 98304)


if __name__ == "__main__":
    unittest.main()
