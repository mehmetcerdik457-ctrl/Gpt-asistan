"""Signed source acquisition through real loopback HTTP and fresh P-256 keys.

No enrolled production user, provider, physical device or TLS deployment is
used. Source/task responses are checked against actual local file bytes.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
import uuid
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import ec

from server import gateway as gateway
from server import acquisition
from server.tests import test_gateway as owner_fixture
from server.tests.test_acquisition import apk_fixture, sha


SOURCE_ROUTE = "sources"
ACQUIRE_ROUTE = "sources/acquisition"
TASK_ROUTE = "sources/tasks"


class ForbiddenProvider:
    """Any model use in these source-only tasks is an acceptance failure."""
    name = "forbidden"

    def __init__(self):
        self.calls = []

    def configured(self):
        return False

    def candidates(self):
        self.calls.append("candidates")
        raise AssertionError("Source tasks must not ask a model for candidates")

    def reply(self, *_args, **_kwargs):
        self.calls.append("reply")
        raise AssertionError("Source tasks must not call a model")


class AcquisitionHttpTests(unittest.TestCase):
    # Reuse signing and transport helpers without inheriting the existing
    # gateway test class (which would execute its tests a second time).
    signed = owner_fixture.GatewayHttpTests.signed
    post = owner_fixture.GatewayHttpTests.post

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.root = self.home / "sources"
        self.root.mkdir()
        self.owner = ec.generate_private_key(ec.SECP256R1())
        self.device = ec.generate_private_key(ec.SECP256R1())
        self.identity = hashlib.sha256(owner_fixture.der(self.device)).hexdigest()
        self.env = patch.dict(os.environ, {
            "OMEGA_OWNER_ID": "owner-test", "OMEGA_DEVICE_ID": self.identity,
            "OMEGA_OWNER_PUBLIC_DER_B64": owner_fixture.b64(owner_fixture.der(self.owner)),
            "OMEGA_DEVICE_PUBLIC_DER_B64": owner_fixture.b64(owner_fixture.der(self.device)),
            "OMEGA_NONCE_DB": str(self.home / "nonces.sqlite3"),
            "KRAL_SOURCE_ROOT": str(self.root),
        })
        self.env.start()
        self.provider = ForbiddenProvider()
        self.db = str(self.home / "state.sqlite3")
        self.store = gateway.Store(self.db)
        self.gateway = gateway.Gateway(self.store, self.provider)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), gateway.handler_for(self.gateway))
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)
        self.adapter = self.root / "reviewed_inventory.py"
        shutil.copyfile(Path(acquisition.__file__).with_name("apk_static_inventory.py"), self.adapter)
        self.apk = self.root / "selected.apk"
        apk_fixture(self.apk, dex_count=3, abi="armeabi-v7a")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.gateway.tasks.close()
        self.env.stop()
        self.tmp.cleanup()

    def request_acquire(self, request_id=None):
        return {"action": "acquire", "source_id": self.adapter.name,
                "expected_sha256": sha(self.adapter), "request_id": request_id or uuid.uuid4().hex}

    def request_task(self, request_id=None):
        return {"action": "run", "command": "APK bileşenlerini incele", "source_id": self.apk.name,
                "request_id": request_id or uuid.uuid4().hex}

    def restart_gateway(self):
        # Handler swaps only between synchronous completed requests. The
        # original listening socket stays so the test exercises fresh state.
        self.gateway.tasks.close()
        self.gateway = gateway.Gateway(gateway.Store(self.db), self.provider)
        self.server.RequestHandlerClass = gateway.handler_for(self.gateway)

    def test_signed_source_to_acquired_capability_to_later_task_survives_restart(self):
        original_hashes = {p.name: sha(p) for p in self.root.iterdir()}
        status, listed = self.post(SOURCE_ROUTE, {"action": "list"})
        self.assertEqual(status, 200)
        self.assertEqual(listed["contract"], gateway.CONTRACT)
        self.assertEqual({x["source_id"] for x in listed["sources"]}, set(original_hashes))
        status, inspected = self.post(SOURCE_ROUTE, {"action": "inspect", "source_id": self.adapter.name})
        self.assertEqual((status, inspected["source"]["sha256"]), (200, original_hashes[self.adapter.name]))
        status, learned = self.post(ACQUIRE_ROUTE, self.request_acquire())
        self.assertEqual((status, learned["status"]), (200, "TESTED"))
        self.assertEqual(learned["capability_id"], "source.apk_structure.v1")

        self.restart_gateway()
        payload = self.request_task()
        status, ran = self.post(TASK_ROUTE, payload)
        task = ran["task"]
        self.assertEqual((status, task["state"], task["verified"]), (200, "COMPLETED", True))
        self.assertEqual(task["source_sha256"], sha(self.apk))
        self.assertEqual(task["output"]["dex_count"], 3)
        self.assertEqual(task["output"]["native_abis"], ["armeabi-v7a"])
        self.assertIs(task["output"]["signature_verified"], False)
        self.assertIs(task["output"]["install_tested"], False)
        self.assertEqual(self.post(TASK_ROUTE, payload), (200, ran))
        status, tasks = self.post(TASK_ROUTE, {"action": "list"})
        self.assertEqual((status, len(tasks["tasks"])), (200, 1))
        self.assertEqual({p.name: sha(p) for p in self.root.iterdir()}, original_hashes)
        self.assertEqual(self.provider.calls, [])

    def test_unsigned_requests_cannot_list_acquire_run_or_read_task_results(self):
        for route, payload in ((SOURCE_ROUTE, {"action": "list"}),
                               (ACQUIRE_ROUTE, self.request_acquire()),
                               (ACQUIRE_ROUTE, {"action": "capabilities"}),
                               (TASK_ROUTE, self.request_task()),
                               (TASK_ROUTE, {"action": "list"})):
            with self.subTest(route=route, action=payload["action"]):
                status, response = self.post(route, payload, headers={"Content-Type": "application/json"})
                self.assertEqual(status, 403)
                self.assertEqual(response["error"], "OWNER_AUTH_REQUIRED")
                self.assertNotIn("sources", response)
                self.assertNotIn("task", response)
                self.assertNotIn("capabilities", response)
        with self.store.connect() as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='kral_capabilities'").fetchone())
        self.assertEqual(self.provider.calls, [])

    def test_replayed_valid_signature_cannot_create_second_acquisition(self):
        payload = self.request_acquire()
        raw = gateway.json_bytes(payload)
        headers = self.signed(gateway.PREFIX + ACQUIRE_ROUTE, raw)
        self.assertEqual(self.post(ACQUIRE_ROUTE, raw, headers=headers)[0], 200)
        status, denied = self.post(ACQUIRE_ROUTE, raw, headers=headers)
        self.assertEqual((status, denied["error"]), (403, "OWNER_AUTH_REPLAY_OR_STORAGE_DENIED"))
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kral_capabilities").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kral_requests").fetchone()[0], 1)

    def test_signatures_bind_source_body_and_route(self):
        original = self.request_acquire()
        raw = gateway.json_bytes(original)
        for attack in ("body", "route"):
            with self.subTest(attack=attack):
                headers = self.signed(gateway.PREFIX + ACQUIRE_ROUTE, raw)
                route, sent = ACQUIRE_ROUTE, raw
                if attack == "body":
                    sent = gateway.json_bytes({**original, "expected_sha256": "0" * 64})
                else:
                    route = TASK_ROUTE
                status, response = self.post(route, sent, headers=headers)
                self.assertEqual((status, response["error"]), (403, "OWNER_AUTH_DENIED"))
        self.assertEqual(self.provider.calls, [])

    def test_fresh_signature_with_duplicate_request_id_reuses_receipt_after_restart(self):
        payload = self.request_acquire("http-acquire-repeat-0001")
        first = self.post(ACQUIRE_ROUTE, payload)
        self.assertEqual(first[0], 200)
        self.restart_gateway()
        self.assertEqual(self.post(ACQUIRE_ROUTE, payload), first)
        status, conflict = self.post(ACQUIRE_ROUTE, {**payload, "source_id": self.apk.name})
        self.assertEqual((status, conflict["error"]), (409, "IDEMPOTENCY_CONFLICT"))
        self.assertEqual(self.provider.calls, [])

    def test_failed_source_cannot_claim_completion_and_does_not_disable_builtin_hash(self):
        self.assertEqual(self.post(ACQUIRE_ROUTE, self.request_acquire())[0], 200)
        self.adapter.write_bytes(b"# source replaced\n")
        status, result = self.post(TASK_ROUTE, self.request_task())
        self.assertEqual((status, result["task"]["state"], result["task"]["verified"]), (200, "BLOCKED", False))
        self.assertIsNone(result["task"]["output"])
        status, capabilities = self.post(ACQUIRE_ROUTE, {"action": "capabilities"})
        self.assertEqual((status, capabilities["capabilities"][0]["active"]), (200, 0))
        payload = {**self.request_task(), "command": "SHA-256 hesapla"}
        status, result = self.post(TASK_ROUTE, payload)
        self.assertEqual((status, result["task"]["state"], result["task"]["output"]["sha256"]),
                         (200, "COMPLETED", sha(self.apk)))
        self.assertEqual(self.provider.calls, [])

    def test_http_rejects_mount_override_and_critical_actions(self):
        for route, payload in ((SOURCE_ROUTE, {"action": "list", "root": "/etc"}),
                               (ACQUIRE_ROUTE, {**self.request_acquire(), "execute": True})):
            with self.subTest(route=route):
                status, result = self.post(route, payload)
                self.assertEqual(status, 409)
                self.assertIn("error", result)
                self.assertNotIn("task", result)
        before = {p.name: sha(p) for p in self.root.iterdir()}
        status, result = self.post(TASK_ROUTE, {**self.request_task(), "command": "sil bütün dosyaları"})
        self.assertEqual((status, result["task"]["state"], result["task"]["verified"]), (200, "BLOCKED", False))
        self.assertEqual(result["task"]["error"], "TASK_NOT_SUPPORTED")
        self.assertIsNone(result["task"]["output"])
        self.assertEqual({p.name: sha(p) for p in self.root.iterdir()}, before)
        self.assertEqual(self.provider.calls, [])

    def test_signed_declarative_source_becomes_skill_then_routes_next_task_without_model(self):
        recipe = self.root / "errors.json"
        recipe.write_text(json.dumps({"version": 1, "id": "status.filter", "operation": "text.filter_lines",
                                      "needle": "ERROR", "case_sensitive": False, "limit": 5}), encoding="utf-8")
        first, next_input = self.root / "first.md", self.root / "next.md"
        first.write_bytes(b"normal\nERROR first")
        next_input.write_bytes(b"normal\nerror later\nokay")
        acquire = {"action": "acquire", "source_id": recipe.name, "expected_sha256": sha(recipe),
                   "request_id": uuid.uuid4().hex}
        status, learned = self.post(ACQUIRE_ROUTE, acquire)
        self.assertEqual((status, learned["status"], learned["capability_id"]), (200, "TESTED", "status.filter"))
        task_request = {"action": "run", "command": "Eşleşen satırları bul", "source_id": first.name,
                        "request_id": uuid.uuid4().hex}
        status, first_result = self.post(TASK_ROUTE, task_request)
        self.assertEqual((status, first_result["task"]["output"]["lines"]), (200, ["ERROR first"]))
        self.restart_gateway()
        later_request = {**task_request, "source_id": next_input.name, "request_id": uuid.uuid4().hex}
        status, later = self.post(TASK_ROUTE, later_request)
        task = later["task"]
        self.assertEqual((status, task["state"], task["verified"]), (200, "COMPLETED", True))
        self.assertEqual(task["capability_id"], "status.filter")
        self.assertEqual(task["output"]["lines"], ["error later"])
        self.assertEqual(task["source_sha256"], sha(next_input))
        self.assertEqual(task["output"]["source_sha256"], sha(recipe))
        self.assertEqual(task["output"]["input_sha256"], sha(next_input))
        self.assertEqual(self.provider.calls, [])
        self.assertEqual((task["output"]["external_actions"], task["output"]["provider_calls"]), (0, 0))

    def test_populated_unbound_source_store_cannot_silently_bind_to_first_http_identity(self):
        # Simulate a copied local DB whose source history has no owner binding.
        # The first incoming valid signature is not proof it owns that history.
        runtime = acquisition.Runtime(self.store, str(self.root))
        receipt = runtime.acquire(self.request_acquire())
        self.assertEqual(receipt["status"], "TESTED")
        status, response = self.post(ACQUIRE_ROUTE, {"action": "capabilities"})
        self.assertEqual((status, response["error"]),
                         (503, "UNBOUND_EXISTING_STORE_REQUIRES_OWNER_MIGRATION"))
        self.assertNotIn("capabilities", response)
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM owner_binding").fetchone()[0], 0)
        self.assertEqual(self.provider.calls, [])

    def test_unsigned_requests_cannot_read_or_mutate_existing_source_and_task_records(self):
        self.assertEqual(self.post(ACQUIRE_ROUTE, self.request_acquire())[0], 200)
        status, result = self.post(TASK_ROUTE, self.request_task())
        self.assertEqual((status, result["task"]["state"]), (200, "COMPLETED"))
        before = self.gateway.source_runtime().snapshot()
        for route, payload in ((ACQUIRE_ROUTE, {"action": "capabilities"}),
                               (ACQUIRE_ROUTE, {"action": "disable", "capability_id": "source.apk_structure.v1"}),
                               (TASK_ROUTE, {"action": "list"}),
                               (TASK_ROUTE, {"action": "get", "task_id": result["task"]["task_id"]})):
            with self.subTest(route=route, action=payload["action"]):
                status, response = self.post(route, payload, headers={"Content-Type": "application/json"})
                self.assertEqual((status, response["error"]), (403, "OWNER_AUTH_REQUIRED"))
                self.assertNotIn("task", response)
                self.assertNotIn("tasks", response)
                self.assertNotIn("capabilities", response)
        self.assertEqual(self.gateway.source_runtime().snapshot(), before)
        self.assertEqual(self.provider.calls, [])


if __name__ == "__main__":
    unittest.main()
