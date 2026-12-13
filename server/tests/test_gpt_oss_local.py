import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from server import gateway


class LocalGptOssTest(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.model = gateway.GptOssLocalProvider.model
        self.answer = {"model": self.model, "done": True, "done_reason": "stop",
                       "message": {"role": "assistant", "content": "Merhaba", "thinking": "internal"}}
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.requests.append((self.path, self.headers.get("Authorization"), body))
                if test.answer is None:
                    self.send_response(302)
                    self.send_header("Location", "/must-not-follow")
                    self.end_headers()
                    return
                raw = json.dumps(test.answer).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/api/chat"
        self.provider = gateway.GptOssLocalProvider()
        self.provider._url = self.url

    def test_signed_gateway_model_discovery_uses_local_inference(self):
        with tempfile.TemporaryDirectory() as folder:
            svc = gateway.Gateway(gateway.Store(str(Path(folder) / "data.sqlite")), self.provider)
            self.assertEqual(svc.verified_models()["models"][0]["id"], self.model)
        self.assertEqual(len(self.requests), 1)
        path, key, body = self.requests[0]
        self.assertEqual((path, key), ("/api/chat", None))
        self.assertEqual(body["model"], self.model)
        self.assertFalse(body["stream"])
        self.assertNotIn("tools", body)
        self.assertIn("Türkçe", body["messages"][0]["content"])

    def test_reply_omits_reasoning_and_provider_metadata(self):
        text, model, _, meta = self.provider.reply_with_metadata(
            self.model, "Selam", request_metadata={"private": "not for transport"},
        )
        self.assertEqual((text, model), ("Merhaba", self.model))
        self.assertTrue(meta["response_id"].startswith("kral_local_"))
        self.assertIsNone(meta["request_id"])
        self.assertNotIn("private", self.requests[0][2])

    def test_invalid_actual_model_is_not_accepted(self):
        self.answer["model"] = "other"
        with self.assertRaisesRegex(gateway.Denied, "PROVIDER_MODEL_CHANGED"):
            self.provider.reply(self.model, "Selam")

    def test_truncation_is_not_a_success(self):
        self.answer["done_reason"] = "length"
        with self.assertRaisesRegex(gateway.Denied, "PROVIDER_RESPONSE_INCOMPLETE"):
            self.provider.reply(self.model, "Selam")

    def test_redirect_is_not_followed(self):
        self.answer = None
        with self.assertRaisesRegex(gateway.Denied, "PROVIDER_REDIRECT_DENIED"):
            self.provider.reply(self.model, "Selam")
        self.assertEqual(len(self.requests), 1)

    def test_wrong_model_or_saturated_slot_never_contacts_runtime(self):
        with self.assertRaisesRegex(gateway.Denied, "MODEL_CONFIGURATION_INVALID"):
            self.provider.reply("another", "Selam")
        self.assertTrue(self.provider._slot.acquire(blocking=False))
        try:
            with self.assertRaisesRegex(gateway.Denied, "LOCAL_MODEL_BUSY"):
                self.provider.reply(self.model, "Selam")
        finally:
            self.provider._slot.release()
        self.assertEqual(self.requests, [])

    def test_signed_http_from_android_contract_to_ollama_fixture(self):
        from server.tests.test_gateway import GatewayHttpTests
        harness = GatewayHttpTests()
        harness.setUp()
        self.addCleanup(harness.tearDown)
        harness.gateway.provider = self.provider

        denied, _ = harness.post("models", {}, headers={"Content-Type": "application/json"})
        self.assertEqual(denied, 403)
        self.assertEqual(self.requests, [])

        status, models = harness.post("models", {})
        self.assertEqual(status, 200)
        self.assertEqual(models["models"][0]["provider"], "ollama")
        self.assertEqual(models["models"][0]["id"], self.model)

        status, response = harness.post("chat", {"model": self.model, "message": "Selam",
                                                "include_memory": False})
        self.assertEqual(status, 200)
        self.assertEqual((response["model"], response["provider"], response["text"]),
                         (self.model, "ollama", "Merhaba"))
        self.assertEqual(len(self.requests), 2)
        self.assertNotIn("thinking", response)

    def test_opt_in_leaves_cloud_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIs(type(gateway.configured_provider()), gateway.OpenAIProvider)
        with patch.dict(os.environ, {"KRAL_LOCAL_GPT_OSS_120B": "1"}):
            provider = gateway.configured_provider()
            self.assertEqual(provider.candidates(), ("gpt-oss:120b",))
            self.assertEqual(provider._url, "http://127.0.0.1:11434/api/chat")
        with patch.dict(os.environ, {"KRAL_LOCAL_GPT_OSS_120B": "maybe"}):
            with self.assertRaisesRegex(gateway.Denied, "PROVIDER_CONFIGURATION_INVALID"):
                gateway.configured_provider()
