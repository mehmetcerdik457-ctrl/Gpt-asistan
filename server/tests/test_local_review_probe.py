import unittest
from unittest.mock import patch

from server import local_review_probe as pilot
from server.local_open_workers import Unavailable


class LocalReviewProbeTests(unittest.TestCase):
    def test_closed_shape(self):
        self.assertEqual(pilot.parse_label('{"label":"ENGINEERING_ONLY"}'), "ENGINEERING_ONLY")
        for bad in (
            "ENGINEERING_ONLY", '{"label":"PASS"}', '{"label":true}',
            '{"label":"INCOMPLETE","accepted":true}', '{"label":"INCOMPLETE","label":"ENGINEERING_ONLY"}',
            'Here: {"label":"INCOMPLETE"}', '{"label":"INCOMPLETE"}\n{}', '[]', None,
        ):
            with self.subTest(bad=bad), self.assertRaises(Unavailable):
                pilot.parse_label(bad)

    def test_valid_json_does_not_imply_correctness(self):
        with patch.object(pilot, "probe"), patch.object(pilot, "_get_json", return_value={
            "choices": [{"finish_reason": "stop", "message": {"content": '{"label":"ENGINEERING_ONLY"}'}}]
        }) as request:
            proof = pilot.run(CONFIG)
        self.assertEqual(proof["matched"], 2)
        self.assertEqual(proof["status"], "FAIL")
        self.assertFalse(proof["production_acceptance"])
        for call in request.call_args_list:
            url, payload, _ = call.args
            self.assertEqual(url, "http://127.0.0.1:19387/v1/chat/completions")
            self.assertEqual(len(payload["response_format"]["schema"]["properties"]["label"]["enum"]), 2)
            self.assertNotIn("tools", payload)
            self.assertNotIn("expected", str(payload["messages"][1]))

    def test_truncated_response_is_not_scored(self):
        with patch.object(pilot, "probe"), patch.object(pilot, "_get_json", return_value={
            "choices": [{"finish_reason": "length", "message": {"content": '{"label":"INCOMPLETE"}'}}]
        }):
            result = pilot.run(CONFIG)
        self.assertEqual(result["matched"], 0)
        self.assertTrue(all(row["error"] == "INCOMPLETE_MODEL_RESPONSE" for row in result["cases"]))

    @patch.object(pilot, "probe")
    def test_probe_requires_literal_loopback(self, probe):
        with self.assertRaises(Unavailable):
            pilot.run(dict(CONFIG, endpoint="http://localhost:19387/v1"))
        probe.assert_not_called()


CONFIG = {
    "schema": 1, "endpoint": "http://127.0.0.1:19387/v1", "model": "test",
    "supervisor_model": "test", "timeout_seconds": 10, "max_output_tokens": 64,
}
