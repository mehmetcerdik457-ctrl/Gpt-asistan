"""Local HTTP checks for opt-in CORS limited to KRAL health."""
import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

from server import gateway

ORIGIN = "https://panel.example.test"


class ForbiddenGateway:
    def __getattr__(self, name):
        raise AssertionError("Health handler must not read providers or credentials")


class PanelHealthCorsTests(unittest.TestCase):
    def call(self, config, origins=(), path="/api/health"):
        with ThreadingHTTPServer(("127.0.0.1", 0), gateway.handler_for(
                ForbiddenGateway(), panel_health_origin=config)) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
            thread.start()
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                conn.putrequest("GET", path)
                for origin in origins:
                    conn.putheader("Origin", origin)
                conn.endheaders()
                res = conn.getresponse()
                return res.status, dict(res.getheaders()), json.loads(res.read())
            finally:
                conn.close()
                server.shutdown()
                thread.join(3)

    def test_default_off_and_allowed_origin(self):
        for config, expected in ((None, None), (ORIGIN, ORIGIN)):
            with self.subTest(config=config):
                code, headers, payload = self.call(config, (ORIGIN,))
                self.assertEqual(code, 200)
                self.assertEqual(headers.get("Access-Control-Allow-Origin"), expected)
                self.assertEqual(headers["Vary"], "Origin")
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertNotIn("Access-Control-Allow-Credentials", headers)
                self.assertEqual(payload, {"contract": "OMEGA-OWNER-API-V1", "status": "ok",
                    "provider_verified": False, "authentication": "dual-p256-request-signature"})

    def test_nonmatching_or_duplicate_origin(self):
        for origins in ((), ("null",), ("https://other.example.test",), (ORIGIN, ORIGIN)):
            with self.subTest(origins=origins):
                _, headers, _ = self.call(ORIGIN, origins)
                self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_invalid_config_fails_closed(self):
        for value in ("*", "http://panel.example.test", ORIGIN + "/", ORIGIN + "?x=1", " " + ORIGIN,
                      "https://name@panel.example.test", ORIGIN + ":445", ORIGIN + "\n"):
            with self.subTest(value=value):
                _, headers, _ = self.call(value, (ORIGIN,))
                self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_cors_not_emitted_outside_health(self):
        code, headers, payload = self.call(ORIGIN, (ORIGIN,), path="/api/v1/owner/")
        self.assertEqual(code, 404)
        self.assertEqual(payload["error"], "ROUTE_NOT_FOUND")
        self.assertNotIn("Access-Control-Allow-Origin", headers)
