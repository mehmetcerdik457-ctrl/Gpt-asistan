import unittest
from automation.orba_google_preflight import inspect

class PreflightTests(unittest.TestCase):
    def test_public_repository_is_blocked_even_with_configuration(self):
        config = {"ORBA_PLAY_ENABLE_LIVE": "true", "ORBA_PLAY_PACKAGE": "com.example.app", "ORBA_PLAY_API_RATE_UNIT": "fraction", "ORBA_PLAY_WIF_PROVIDER": "configured", "ORBA_PLAY_REPORTING_SA": "configured"}
        result = inspect(config, private=False)
        self.assertEqual(result["state"], "HOLD")
        self.assertIn("PUBLIC_REPOSITORY", result["blockers"])
        self.assertNotIn("configured", str(result))
    def test_missing_configuration_is_named_without_values(self):
        result = inspect({}, private=True)
        self.assertEqual(result["state"], "HOLD")
        self.assertIn("ORBA_PLAY_WIF_PROVIDER", result["missing"])
        self.assertIn("ORBA_PLAY_REPORTING_SA", result["missing"])
    def test_complete_configuration_is_not_live_verification(self):
        config = {"ORBA_PLAY_ENABLE_LIVE": "true", "ORBA_PLAY_PACKAGE": "com.example.app", "ORBA_PLAY_API_RATE_UNIT": "fraction", "ORBA_PLAY_WIF_PROVIDER": "configured", "ORBA_PLAY_REPORTING_SA": "configured"}
        result = inspect(config, private=True)
        self.assertEqual(result["state"], "READY_FOR_AUTH_TEST")
        self.assertFalse(result["live_api_verified"])
    def test_invalid_rate_unit_blocks(self):
        self.assertIn("INVALID_RATE_UNIT", inspect({"ORBA_PLAY_API_RATE_UNIT": "unknown"}, private=True)["blockers"])
