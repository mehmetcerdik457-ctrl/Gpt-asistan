"""Real HTTP and P-256 crypto, synthetic upstream. No live provider/device claim."""
import base64
import hashlib
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from server import gateway as g
from server import owner_auth_v1 as auth
from server.enroll import validated_env


def b64(value):
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def der(key):
    return key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


class SyntheticProvider:
    name = "openai"
    available = True
    actual = "synthetic-snapshot-001"
    answer = "Sentetik Türkçe yanıt"

    def __init__(self):
        self.calls = []
        self.last_request_metadata = None
        self.last_client_request_id = None

    def configured(self):
        return self.available

    def candidates(self):
        return ("synthetic-alias",)

    def reply(self, model, message, *, probe=False):
        self.calls.append((model, message, probe))
        return self.answer, self.actual, 2

    def reply_with_metadata(self, model, message, *, probe=False,
                            request_metadata=None, client_request_id=None):
        self.last_request_metadata = request_metadata
        self.last_client_request_id = client_request_id
        answer, actual, elapsed = self.reply(model, message, probe=probe)
        return answer, actual, elapsed, {
            "response_id": "resp_gateway_synthetic_001",
            "request_id": "req_gateway_synthetic_001",
            "http_status": 200,
            "provider_error_code": None,
            "retryable": False,
            "retry_after_seconds": None,
        }


class GatewayHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.owner = ec.generate_private_key(ec.SECP256R1())
        self.device = ec.generate_private_key(ec.SECP256R1())
        self.identity = hashlib.sha256(der(self.device)).hexdigest()
        self.env = patch.dict(os.environ, {
            "OMEGA_OWNER_ID": "owner-test", "OMEGA_DEVICE_ID": self.identity,
            "OMEGA_OWNER_PUBLIC_DER_B64": b64(der(self.owner)),
            "OMEGA_DEVICE_PUBLIC_DER_B64": b64(der(self.device)),
            "OMEGA_NONCE_DB": self.tmp.name + "/nonces.sqlite3",
        })
        self.env.start()
        self.provider = SyntheticProvider()
        self.db = self.tmp.name + "/data.sqlite3"
        self.gateway = g.Gateway(g.Store(self.db), self.provider)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), g.handler_for(self.gateway))
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.httpd.server_port)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=3)
        self.gateway.tasks.close()
        self.env.stop()
        self.tmp.cleanup()

    def signed(self, path, raw, timestamp=None, owner=None, device=None):
        ts = str(int(time.time()) if timestamp is None else timestamp)
        nonce = uuid.uuid4().hex
        owner_id = owner or "owner-test"
        device_id = device or self.identity
        msg = auth.canonical("POST", path, raw, ts, nonce, owner_id, device_id)
        return {"Content-Type": "application/json", "X-Omega-Owner-Id": owner_id,
                "X-Omega-Device-Id": device_id, "X-Omega-Timestamp": ts, "X-Omega-Nonce": nonce,
                "X-Omega-Owner-Proof": b64(self.owner.sign(msg, ec.ECDSA(hashes.SHA256()))),
                "X-Omega-Device-Proof": b64(self.device.sign(msg, ec.ECDSA(hashes.SHA256())))}

    def post(self, route, data, headers=None, **sign_options):
        path = g.PREFIX + route
        raw = data if isinstance(data, bytes) else g.json_bytes(data)
        headers = self.signed(path, raw, **sign_options) if headers is None else headers
        req = urllib.request.Request(self.url + path, data=raw, method="POST", headers=headers)
        try:
            response = urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def verify_model(self):
        status, data = self.post("models", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["contract"], g.CONTRACT)
        self.assertEqual(data["models"][0]["id"], self.provider.actual)
        return data["models"][0]["id"]

    def test_signed_task_control_stop_and_resume(self):
        self.assertEqual(self.post("tasks/control/status", {}),
                         (200, {"contract": g.CONTRACT, "scope": "gateway_dispatch_admission", "stopped": False, "generation": 0}))
        status, stopped = self.post("tasks/control/stop", {})
        self.assertEqual((status, stopped["stopped"], stopped["generation"]), (200, True, 1))
        status, resumed = self.post("tasks/control/resume", {"expected_generation": 1})
        self.assertEqual((status, resumed["stopped"], resumed["generation"]), (200, False, 2))
        self.assertEqual(self.provider.calls, [])

    def test_unsigned_or_wrong_identity_cannot_stop_tasks(self):
        code, _ = self.post("tasks/control/stop", {}, headers={"Content-Type": "application/json"})
        self.assertEqual(code, 403)
        code, _ = self.post("tasks/control/stop", {}, owner="not-owner")
        self.assertEqual(code, 403)
        self.assertFalse(self.post("tasks/control/status", {})[1]["stopped"])

    def test_task_control_replay_cannot_increment_generation(self):
        raw = g.json_bytes({})
        headers = self.signed(g.PREFIX + "tasks/control/stop", raw)
        self.assertEqual(self.post("tasks/control/stop", raw, headers=headers)[0], 200)
        code, error = self.post("tasks/control/stop", raw, headers=headers)
        self.assertEqual((code, error["error"]), (403, "OWNER_AUTH_REPLAY_OR_STORAGE_DENIED"))
        self.assertEqual(self.post("tasks/control/status", {})[1]["generation"], 1)

    def test_task_control_path_tampering_is_denied(self):
        raw = g.json_bytes({})
        headers = self.signed(g.PREFIX + "tasks/control/status", raw)
        self.assertEqual(self.post("tasks/control/stop", raw, headers=headers)[0], 403)
        self.assertFalse(self.post("tasks/control/status", {})[1]["stopped"])

    def test_task_control_stale_resume_and_extra_fields(self):
        first = self.post("tasks/control/stop", {})[1]
        second = self.post("tasks/control/stop", {})[1]
        code, error = self.post("tasks/control/resume", {"expected_generation": first["generation"]})
        self.assertEqual((code, error["error"]), (409, "TASK_CONTROL_GENERATION_CONFLICT"))
        code, error = self.post("tasks/control/resume", {"expected_generation": second["generation"], "force": True})
        self.assertEqual((code, error["error"]), (400, "TASK_CONTROL_FIELDS_DENIED"))
        self.assertEqual(self.post("tasks/control/status", {})[1], second)
        self.assertEqual(self.provider.calls, [])

    def test_stop_blocks_new_chat_probe_and_worker_dispatch(self):
        model = self.verify_model()
        calls_before = list(self.provider.calls)
        self.assertEqual(self.post("tasks/control/stop", {})[0], 200)
        for route, data in (
                ("chat", {"message": "blocked", "model": model}),
                ("models", {}),
                ("workers", {"tasks": [{"id": "W01", "kind": "status", "args": {}}], "max_parallel": 1})):
            with self.subTest(route=route):
                code, body = self.post(route, data)
                self.assertEqual((code, body["error"]), (503, "TASK_EMERGENCY_STOP"))
        self.assertEqual(self.provider.calls, calls_before)
        self.assertEqual(self.post("history", {})[0], 200)
        self.assertEqual(self.post("tasks/control/resume", {"expected_generation": 1})[0], 200)
        self.assertEqual(self.post("chat", {"message": "new request", "model": model})[0], 200)

    def test_stop_resume_during_chat_preparation_blocks_old_request(self):
        model = self.verify_model()
        calls_before = list(self.provider.calls)
        def recall(*args, **kwargs):
            self.assertEqual(self.post("tasks/control/stop", {})[0], 200)
            self.assertEqual(self.post("tasks/control/resume", {"expected_generation": 1})[0], 200)
            return [{"text": "synthetic memory"}]
        with patch.object(self.gateway.store, "recall", side_effect=recall):
            code, body = self.post("chat", {"message": "waiting", "model": model, "include_memory": True})
        self.assertEqual((code, body["error"]), (503, "TASK_DISPATCH_GENERATION_CHANGED"))
        self.assertEqual(self.provider.calls, calls_before)

    def test_signed_live_probe_contract_and_actual_id(self):
        actual = self.verify_model()
        self.assertNotEqual(actual, self.provider.candidates()[0])
        self.assertTrue(self.provider.calls[0][2])
        client_request_id = "a" * 32
        status, data = self.post("chat", {
            "message": "Merhaba", "model": actual, "include_memory": False,
            "client_request_id": client_request_id
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["text"], self.provider.answer)
        self.assertEqual(data["model"], actual)
        self.assertEqual(data["response_id"], "resp_gateway_synthetic_001")
        self.assertEqual(data["provider_request_id"], "req_gateway_synthetic_001")
        self.assertEqual(data["client_request_id"], client_request_id)
        self.assertEqual(self.provider.last_client_request_id, client_request_id)
        self.assertEqual(self.provider.last_request_metadata, {"kral_runtime": "v1"})

    def test_chat_rejects_invalid_client_request_id_before_provider_call(self):
        actual = self.verify_model()
        calls_before = len(self.provider.calls)
        status, data = self.post("chat", {
            "message": "Merhaba", "model": actual, "client_request_id": "bad id"
        })
        self.assertEqual((status, data["error"]), (400, "CLIENT_REQUEST_ID_INVALID"))
        self.assertEqual(len(self.provider.calls), calls_before)

    def test_signed_readonly_catalog_and_rate_limit(self):
        import io
        from unittest.mock import Mock
        response = io.BytesIO(g.json_bytes({"object": "list", "data": [
            {"id": "gpt-6.2-astra"}, {"id": "private-model-example"}]}))
        response.status = 200
        transport = Mock()
        transport.open.return_value = response
        from server import openai_model_inventory as inv
        real_collect = inv.collect_inventory
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-catalog-key",
                                      "OPENAI_PROJECT_ID": "proj_synthetic",
                                      "OPENAI_ALLOWED_MODELS": "gpt-6.2-astra"}), patch(
                "server.openai_model_inventory.collect_inventory",
                side_effect=lambda **kw: real_collect(opener=transport, **kw)):
            status, body = self.post("models/catalog", {},
                                     headers={"Content-Type": "application/json"})
            self.assertEqual(status, 403)
            status, body = self.post("models/catalog", {"unexpected": True})
            self.assertEqual(status, 400)
            transport.open.assert_not_called()
            status, body = self.post("models/catalog", {})
            self.assertEqual(status, 200)
            self.assertEqual(body["catalog_result"], "READ_ONLY_GET_SUCCEEDED_NOT_LIVE_VERIFIED")
            self.assertEqual(body["listed_model_count"], 2)
            self.assertEqual(body["live_responses_calls_made"], 0)
            self.assertNotIn("private-model-example", json.dumps(body))
            self.assertNotIn("synthetic-catalog-key", json.dumps(body))
            request = transport.open.call_args.args[0]
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.full_url, "https://api.openai.com/v1/models")
            self.assertEqual(request.get_header("Openai-project"), "proj_synthetic")
            status, body = self.post("models/catalog", {})
            self.assertEqual((status, body["error"]), (429, "OWNER_CATALOG_RATE_LIMIT"))
            transport.open.assert_called_once()
            self.assertEqual(self.provider.calls, [])

    def test_no_provider_calls_without_auth(self):
        status, _ = self.post("models", {}, headers={"Content-Type": "application/json"})
        self.assertEqual(status, 403)
        self.assertEqual(self.provider.calls, [])

    def test_expired_and_future_proof_denied(self):
        for delta in (-120, 120):
            status, data = self.post("models", {}, timestamp=int(time.time()) + delta)
            self.assertEqual((status, data["error"]), (403, "OWNER_AUTH_EXPIRED"))
        self.assertEqual(self.provider.calls, [])

    def test_replay_rejected_after_gateway_recreation(self):
        raw = b"{}"
        headers = self.signed(g.PREFIX + "models", raw)
        self.assertEqual(self.post("models", raw, headers=headers)[0], 200)
        # Nonces belong to SQLite, not Gateway process state.
        self.httpd.RequestHandlerClass = g.handler_for(g.Gateway(g.Store(self.db), self.provider))
        status, data = self.post("models", raw, headers=headers)
        self.assertEqual((status, data["error"]), (403, "OWNER_AUTH_REPLAY_OR_STORAGE_DENIED"))
        self.assertEqual(len(self.provider.calls), 1)

    def test_path_and_body_binding(self):
        raw = b"{}"
        headers = self.signed(g.PREFIX + "chat", raw)
        self.assertEqual(self.post("models", raw, headers=headers)[0], 403)
        headers = self.signed(g.PREFIX + "models", raw)
        self.assertEqual(self.post("models", b'{"other":1}', headers=headers)[0], 403)
        self.assertEqual(self.provider.calls, [])

    def test_both_signatures_required(self):
        for key in ("X-Omega-Owner-Proof", "X-Omega-Device-Proof"):
            headers = self.signed(g.PREFIX + "models", b"{}")
            headers[key] = b64(b"invalid signature")
            self.assertEqual(self.post("models", b"{}", headers=headers)[0], 403)
        self.assertEqual(self.provider.calls, [])

    def test_wrong_owner_and_device_denied(self):
        self.assertEqual(self.post("models", {}, owner="other-owner")[0], 403)
        self.assertEqual(self.post("models", {}, device="f" * 64)[0], 403)
        self.assertEqual(self.provider.calls, [])

    def test_missing_identity_fails_closed(self):
        with patch.dict(os.environ, {"OMEGA_OWNER_PUBLIC_DER_B64": ""}):
            status, data = self.post("models", {})
        self.assertEqual((status, data["error"]), (503, "OWNER_IDENTITY_NOT_PROVISIONED"))
        self.assertEqual(self.provider.calls, [])

    def test_key_identity_must_match_and_keys_must_differ(self):
        with patch.dict(os.environ, {"OMEGA_DEVICE_ID": "f" * 64}):
            self.assertEqual(self.post("models", {}, device="f" * 64)[0], 503)
        with patch.dict(os.environ, {"OMEGA_OWNER_PUBLIC_DER_B64": b64(der(self.device))}):
            self.assertEqual(self.post("models", {})[0], 503)
        self.assertEqual(self.provider.calls, [])

    def test_unverified_model_cannot_make_chat_request(self):
        status, data = self.post("chat", {"message": "Merhaba", "model": "invented"})
        self.assertEqual((status, data["error"]), (409, "MODEL_NOT_VERIFIED"))
        self.assertEqual(self.provider.calls, [])

    def test_expired_verified_model_cannot_make_chat_request(self):
        actual = self.verify_model()
        self.gateway.models[actual][0]["verified_at"] -= g.MODEL_TTL + 1
        status, data = self.post("chat", {"message": "Merhaba", "model": actual})
        self.assertEqual((status, data["error"]), (409, "MODEL_NOT_VERIFIED"))
        self.assertEqual(len(self.provider.calls), 1)

    def test_expert_tasks_share_existing_ten_per_minute_provider_limit(self):
        actual = self.verify_model()
        task_ids = []
        for _ in range(10):
            status, data = self.post("tasks", {
                "input": "Kısa değerlendirme", "model": actual,
                "expert": "code-reviewer", "tools": []
            })
            self.assertEqual(status, 200)
            task_ids.append(data["task_id"])
        deadline = time.time() + 5
        while time.time() < deadline:
            if all(self.gateway.tasks.get(task_id)["status"] == "completed" for task_id in task_ids):
                break
            time.sleep(0.01)
        self.assertTrue(all(self.gateway.tasks.get(task_id)["status"] == "completed" for task_id in task_ids))
        status, data = self.post("tasks", {
            "input": "On birinci görev", "model": actual,
            "expert": "code-reviewer", "tools": []
        })
        self.assertEqual((status, data["error"]), (429, "OWNER_RATE_LIMIT"))

    def test_signed_task_status_cancel_and_approval_routes_are_owner_bound(self):
        actual = self.verify_model()
        status, created = self.post("tasks", {
            "input": "Sentetik uzman görevi", "model": actual,
            "expert": "security-auditor", "tools": [], "requires_approval": True
        })
        self.assertEqual(status, 200)
        self.assertEqual(created["status"], "awaiting_approval")
        task_id = created["task_id"]
        self.assertEqual(len(self.provider.calls), 1, "approval-only task must not call the model")

        raw = g.json_bytes({"task_id": task_id})
        unsigned = self.post("tasks/status", raw, headers={"Content-Type": "application/json"})
        self.assertEqual(unsigned[0], 403)
        self.assertEqual(self.gateway.tasks.get(task_id)["status"], "awaiting_approval")

        status, current = self.post("tasks/status", {"task_id": task_id})
        self.assertEqual(status, 200)
        self.assertEqual(current["task_id"], task_id)
        self.assertEqual(current["tools_executed"], 0)

        status, approved = self.post("tasks/approve", {"task_id": task_id})
        self.assertEqual(status, 200)
        self.assertEqual(approved["status"], "approved_not_executed")
        self.assertEqual(approved["external_actions"], 0)
        self.assertEqual(len(self.provider.calls), 1, "approval is recorded but never executes")

        status, final = self.post("tasks/status", {"task_id": task_id})
        self.assertEqual(status, 200)
        self.assertEqual(final["status"], "approved_not_executed")

    def test_signed_cancel_route_cancels_approval_waiting_task(self):
        actual = self.verify_model()
        status, created = self.post("tasks", {
            "input": "İptal edilebilir onay bekleyen görev", "model": actual,
            "expert": "test-engineer", "tools": [], "requires_approval": True
        })
        self.assertEqual(status, 200)
        self.assertEqual(created["status"], "awaiting_approval")
        status, cancelled = self.post("tasks/cancel", {"task_id": created["task_id"]})
        self.assertEqual(status, 200)
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertTrue(cancelled["cancel_requested"])
        self.assertEqual(len(self.provider.calls), 1)

    def test_task_routes_reject_unknown_tools_and_malformed_task_ids(self):
        actual = self.verify_model()
        status, denied = self.post("tasks", {
            "input": "Do not run shell", "model": actual,
            "expert": "code-reviewer", "tools": ["shell"]
        })
        self.assertEqual((status, denied["error"]), (403, "TASK_TOOL_CAPABILITY_DENIED"))
        status, denied = self.post("tasks/status", {"task_id": "not-a-task-id"})
        self.assertEqual((status, denied["error"]), (400, "TASK_ID_INVALID"))
        self.assertEqual(len(self.provider.calls), 1, "only the explicit model probe ran")

    def test_model_change_invalidates_selection(self):
        actual = self.verify_model()
        self.provider.actual = "different-snapshot"
        self.assertEqual(self.post("chat", {"message": "Merhaba", "model": actual})[0], 409)
        self.assertNotIn(actual, self.gateway.models)
        self.assertEqual(self.gateway.store.history(), [])

    def test_missing_provider_returns_empty_list(self):
        self.verify_model()
        self.provider.available = False
        status, data = self.post("models", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["models"], [])
        self.assertEqual(data["errors"][0]["code"], "PROVIDER_NOT_CONFIGURED")

    def test_empty_probe_text_never_verifies(self):
        self.provider.answer = " "
        status, data = self.post("models", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["models"], [])

    def test_chat_persists_after_store_reopen(self):
        actual = self.verify_model()
        self.post("chat", {"message": "Türkçe: ğüşiöç", "model": actual})
        reopened = g.Store(self.db)
        self.assertEqual(reopened.history()[0]["question"], "Türkçe: ğüşiöç")
        self.assertEqual(reopened.history()[0]["answer"], self.provider.answer)
        status, data = self.post("history", {"limit": 10})
        self.assertEqual(status, 200)
        self.assertEqual(data["messages"][0]["model"], actual)

    def test_memory_recall_after_reopen_and_no_silent_upload(self):
        status, _ = self.post("memory", {"action": "save", "text": "Kahvem şekersiz olsun"})
        self.assertEqual(status, 200)
        self.assertEqual(g.Store(self.db).recall("şekersiz")[0]["text"], "Kahvem şekersiz olsun")
        self.assertEqual(g.Store(self.db).recall("' OR 1=1 --"), [])
        actual = self.verify_model()
        self.post("chat", {"message": "Merhaba", "model": actual})
        self.assertNotIn("şekersiz", self.provider.calls[-1][1])
        self.post("chat", {"message": "Ne biliyorsun?", "model": actual, "include_memory": True})
        self.assertIn("şekersiz", self.provider.calls[-1][1])

    def test_cost_and_body_bounds(self):
        actual = self.verify_model()
        self.assertEqual(self.post("chat", {"message": "a" * 8001, "model": actual})[0], 400)
        self.assertEqual(self.post("models", b"x" * (g.MAX_BODY + 1))[0], 413)
        for _ in range(10):
            self.assertEqual(self.post("chat", {"message": "Merhaba", "model": actual})[0], 200)
        self.assertEqual(self.post("chat", {"message": "Merhaba", "model": actual})[0], 429)

    def test_no_tools_or_unknown_fields(self):
        actual = self.verify_model()
        self.assertEqual(self.post("chat", {"message": "Merhaba", "model": actual, "tools": ["shell"]})[0], 400)
        self.assertEqual(len(self.provider.calls), 1)

    def test_public_registration_validates_distinct_public_keys(self):
        data = {"contract": g.CONTRACT, "owner_id": "owner-test", "device_id": self.identity,
                "owner_public_der_b64": b64(der(self.owner)), "device_public_der_b64": b64(der(self.device))}
        self.assertEqual(validated_env(data)["OMEGA_DEVICE_ID"], self.identity)
        data["device_id"] = "f" * 64
        with self.assertRaises(ValueError):
            validated_env(data)

    def test_reconfigured_owner_cannot_access_stored_chats(self):
        actual = self.verify_model()
        self.post("chat", {"message": "private first owner", "model": actual})
        with patch.dict(os.environ, {"OMEGA_OWNER_ID": "other-owner"}):
            status, data = self.post("history", {}, owner="other-owner")
        self.assertEqual((status, data["error"]), (403, "PERSISTENT_STORE_OWNER_MISMATCH"))
        self.assertNotIn("messages", data)

    def test_unbound_populated_database_needs_explicit_migration(self):
        self.gateway.store.remember("Existing data must not be silently assigned")
        status, data = self.post("history", {})
        self.assertEqual((status, data["error"]), (503, "UNBOUND_EXISTING_STORE_REQUIRES_OWNER_MIGRATION"))


class ProviderTests(unittest.TestCase):
    def response(self, data, status=200):
        from io import BytesIO
        response = BytesIO(g.json_bytes(data))
        response.status = status
        response.headers = {}
        return response

    def invoke(self, response):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-test-key"}), patch("urllib.request.build_opener") as mock:
            mock.return_value.open.return_value = response
            result = g.OpenAIProvider().reply("requested", "Merhaba")
            request = mock.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
            self.assertFalse(json.loads(request.data)["store"])
            return result

    def test_completed_response_requires_text_and_actual_model(self):
        payload = {"id": "resp_synthetic_001", "status": "completed",
                   "model": "actual-snapshot", "output": [
            {"type": "message", "content": [{"type": "output_text", "text": "Merhaba"}]}]}
        self.assertEqual(self.invoke(self.response(payload))[:2], ("Merhaba", "actual-snapshot"))
        for missing in ("id", "model", "output", "status"):
            changed = dict(payload)
            del changed[missing]
            with self.assertRaises(g.Denied):
                self.invoke(self.response(changed))

    def test_responses_task_metadata_and_request_ids_are_captured_without_prompt_leakage(self):
        payload = {"id": "resp_synthetic_123", "status": "completed", "model": "actual-snapshot",
                   "output": [{"type": "message", "content": [
                       {"type": "output_text", "text": "Merhaba"}]}]}
        response = self.response(payload)
        response.headers = {"x-request-id": "req_synthetic_123"}
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-test-key"}), \
             patch("urllib.request.build_opener") as mock:
            mock.return_value.open.return_value = response
            result = g.OpenAIProvider().reply_with_metadata(
                "requested", "private prompt text",
                request_metadata={"kral_task_id": "a" * 32, "kral_expert": "code-reviewer"},
                client_request_id="a" * 32,
            )
            request = mock.return_value.open.call_args.args[0]
            sent = json.loads(request.data)
            self.assertEqual(sent["store"], False)
            self.assertEqual(sent["metadata"], {
                "kral_task_id": "a" * 32, "kral_expert": "code-reviewer"
            })
            self.assertNotIn("private prompt text", json.dumps(sent["metadata"]))
            self.assertEqual(request.get_header("X-client-request-id"), "a" * 32)
        self.assertEqual(result[3]["response_id"], "resp_synthetic_123")
        self.assertEqual(result[3]["request_id"], "req_synthetic_123")
        self.assertEqual(result[3]["http_status"], 200)
        self.assertFalse(result[3]["retryable"])

    def test_retryability_distinguishes_transient_errors_from_billing_quota(self):
        from io import BytesIO
        cases = [
            (429, "rate_limit_exceeded", True),
            (429, "slow_down", True),
            (429, "insufficient_quota", False),
            (429, "project_spend_limit_exceeded", False),
            (503, "server_is_overloaded", True),
            (500, "server_error", True),
        ]
        for status, error_code, expected_retryable in cases:
            headers = {"x-request-id": "req_" + error_code, "Retry-After": "3"}
            body = g.json_bytes({"error": {"code": error_code, "type": "test"}})
            with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-test-key"}), \
                 patch("urllib.request.build_opener") as mock:
                mock.return_value.open.side_effect = urllib.error.HTTPError(
                    "https://api.openai.com/v1/responses", status, "private", headers, BytesIO(body))
                with self.assertRaises(g.Denied) as context:
                    g.OpenAIProvider().reply_with_metadata(
                        "requested", "private prompt", client_request_id="client-test"
                    )
            error = context.exception
            self.assertEqual(error.provider_http_status, status)
            self.assertEqual(error.provider_request_id, "req_" + error_code)
            self.assertEqual(error.provider_error_code, error_code)
            self.assertEqual(error.retry_after_seconds, 3)
            self.assertEqual(error.retryable, expected_retryable)
            self.assertNotIn("private", str(error))

    def test_invalid_request_metadata_is_rejected_before_network(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-test-key"}), \
             patch("urllib.request.build_opener") as mock:
            with self.assertRaises(g.Denied) as context:
                g.OpenAIProvider().reply_with_metadata(
                    "requested", "private prompt", request_metadata={"bad key": "x"}
                )
            self.assertEqual(context.exception.code, "PROVIDER_METADATA_INVALID")
            mock.assert_not_called()

    def test_http_200_incomplete_is_not_verified(self):
        with self.assertRaises(g.Denied):
            self.invoke(self.response({"status": "incomplete", "model": "actual", "output": []}))

    def test_oversize_response_is_bounded(self):
        with self.assertRaises(g.Denied) as context:
            self.invoke(self.response({"text": "x" * (g.MAX_RESPONSE + 1)}))
        self.assertEqual(context.exception.code, "PROVIDER_RESPONSE_TOO_LARGE")

    def test_redirect_is_denied(self):
        with self.assertRaises(g.Denied):
            g.NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://evil.invalid")

    def test_empty_allowlist_never_invents_models(self):
        with patch.dict(os.environ, {"OPENAI_ALLOWED_MODELS": ""}):
            self.assertEqual(g.OpenAIProvider().candidates(), ())

    def test_upstream_error_body_and_key_are_never_relayed(self):
        from io import BytesIO
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-sensitive-key"}), patch("urllib.request.build_opener") as mock:
            mock.return_value.open.side_effect = urllib.error.HTTPError(
                "https://api.openai.com/v1/responses", 401, "sensitive error", {},
                BytesIO(b"synthetic-sensitive-key private upstream details"))
            with self.assertRaises(g.Denied) as context:
                g.OpenAIProvider().reply("requested", "Merhaba")
            self.assertEqual(str(context.exception), "PROVIDER_AUTH_DENIED")


    def test_model_permission_and_unknown_model_errors_are_typed_and_redacted(self):
        from io import BytesIO
        for status, expected in (
            (403, "PROVIDER_MODEL_OR_PERMISSION_DENIED"),
            (404, "PROVIDER_MODEL_NOT_AVAILABLE"),
            (429, "PROVIDER_QUOTA_OR_RATE_LIMIT"),
        ):
            with self.subTest(status=status):
                with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-secret-for-test"}), patch(
                    "urllib.request.build_opener"
                ) as mock:
                    mock.return_value.open.side_effect = urllib.error.HTTPError(
                        "https://api.openai.com/v1/responses", status,
                        "not public", {}, BytesIO(b"synthetic-secret-for-test hidden details"))
                    with self.assertRaises(g.Denied) as error:
                        g.OpenAIProvider().reply("gpt-6.1-sol", "hello")
                    self.assertEqual(error.exception.code, expected)
                    self.assertNotIn("synthetic-secret-for-test", str(error.exception))



if __name__ == "__main__":
    unittest.main()
