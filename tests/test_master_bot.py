import contextlib
import csv
import io
import os
import sqlite3
from unittest.mock import patch
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from automation.master_bot import APIHold, DAILY, RETENTION, VITALS, inspect, main

AS_OF = date(2026, 12, 3)
SCRIPT = Path(__file__).resolve().parents[1] / "automation" / "master_bot.py"


class PlayGateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.put("daily.csv", DAILY, ["2026-12-02", 1000, 50, 80, 40, 20])
        self.put("vitals.csv", VITALS, ["2026-12-02", "0.10", "0.20", 200, 200])
        self.put("retention.csv", RETENTION, ["2026-11-25", 100, 40, 15],
                 ["2026-11-30", 100, 40, ""])

    def put(self, filename, header, *rows):
        with (self.root / filename).open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([header, *rows])

    def run_cli(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--input", str(self.root),
             "--as-of", AS_OF.isoformat()],
            text=True, capture_output=True, timeout=10, check=False,
        )

    def test_valid(self):
        report = inspect(self.root, AS_OF)
        self.assertEqual(report["decision"], "PASS")
        self.assertEqual(report["metrics"]["ctr_pct"], 5)
        self.assertEqual(report["metrics"]["activation_pct"], 50)
        self.assertEqual(report["metrics"]["d7_retention_pct"], 15)

    def test_missing_file_is_hold_exit_two(self):
        (self.root / "vitals.csv").unlink()
        result = self.run_cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn("vitals_missing", json.loads(result.stdout)["reasons"])

    def test_empty_and_header_only_are_hold(self):
        for filename, header in (("daily.csv", DAILY), ("vitals.csv", VITALS),
                                 ("retention.csv", RETENTION)):
            with self.subTest(filename=filename):
                p = self.root / filename
                original = p.read_bytes()
                for data in (b"", (",".join(header) + "\n").encode()):
                    p.write_bytes(data)
                    self.assertEqual(inspect(self.root, AS_OF)["decision"], "HOLD")
                p.write_bytes(original)

    def test_blank_fields_and_immature_d7_hold(self):
        self.put("daily.csv", DAILY, ["2026-12-02", 1000, 50, "", 40, ""])
        self.put("retention.csv", RETENTION, ["2026-12-01", 100, 40, ""])
        report = inspect(self.root, AS_OF)
        self.assertEqual(report["decision"], "HOLD")
        self.assertIn("activation_pct_missing", report["reasons"])
        self.assertIn("acquisitions_missing", report["reasons"])
        self.assertIn("d7_retention_pct_missing", report["reasons"])

    def test_threshold_equality_holds(self):
        self.put("vitals.csv", VITALS, ["2026-12-02", "0.80", "0.35", 200, 200])
        needs = {"crash_threshold_reached", "anr_threshold_reached"}
        self.assertTrue(needs.issubset(inspect(self.root, AS_OF)["reasons"]))

    def test_zero_is_valid_with_denominator(self):
        self.put("daily.csv", DAILY, ["2026-12-02", 1000, 0, 0, 40, 0])
        self.put("vitals.csv", VITALS, ["2026-12-02", 0, 0, 200, 200])
        self.assertEqual(inspect(self.root, AS_OF)["decision"], "PASS")

    def test_stale_data_holds(self):
        self.put("vitals.csv", VITALS, ["2026-11-25", "0.10", "0.20", 200, 200])
        self.assertIn("vitals_stale", inspect(self.root, AS_OF)["reasons"])

    def test_bad_csv_fails_closed(self):
        self.put("daily.csv", ("bad_header",), ("value",))
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["decision"], "ERROR")


PACKAGE = "com.example.orba"


def api_row(day, metric, rate, sample):
    return {"aggregationPeriod": "DAILY",
            "startTime": {"year": 2026, "month": 12, "day": day,
                          "timeZone": {"id": "America/Los_Angeles"}},
            "metrics": [{"metric": metric, "decimalValue": {"value": str(rate)}},
                        {"metric": "distinctUsers", "decimalValue": {"value": str(sample)}}]}


class LiveAPITests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name, lines in {
            "daily.csv": "date,impressions,clicks,acquisitions,first_opens,activated\n2026-12-02,1000,50,80,40,20\n",
            "retention.csv": "cohort_date,cohort_size,d1_retained,d7_retained\n2026-11-25,100,40,15\n2026-11-30,100,40,\n",
        }.items():
            (self.root / name).write_text(lines, encoding="utf-8")
        self.db = self.root / "gate.sqlite"
        self.env = patch.dict(os.environ, ORBA_PLAY_ALLOWED_PACKAGE=PACKAGE)
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_api(self, transport=None, *, unit="fraction", package=PACKAGE, db=None):
        args = ["--input", str(self.root), "--as-of", AS_OF.isoformat(), "--db",
                str(db or self.db), "--vitals-source", "google", "--package", package]
        if unit:
            args.extend(["--api-rate-unit", unit])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = main(args, transport=transport)
        return code, json.loads(out.getvalue())

    def history(self):
        with sqlite3.connect(self.db) as db:
            return [(decision, json.loads(payload)) for decision, payload in
                    db.execute("SELECT decision, report FROM play_gate_runs ORDER BY id")]

    def test_pagination_uses_fixed_urls_and_pairs_same_day(self):
        calls = []

        def query(url, body):
            calls.append((url, body))
            if "crashRateMetricSet" in url and "pageToken" not in body:
                return {"rows": [api_row(1, "userPerceivedCrashRate", "0.003", "200")],
                        "nextPageToken": "page-2"}
            if "crashRateMetricSet" in url:
                self.assertEqual(body["pageToken"], "page-2")
                return {"rows": [api_row(2, "userPerceivedCrashRate", "0.004", "300")]}
            return {"rows": [api_row(2, "userPerceivedAnrRate", "0.002", "200")]}

        code, report = self.run_api(query)
        self.assertEqual(code, 0)
        self.assertEqual(report["days"]["vitals"], "2026-12-02")
        self.assertEqual(report["metrics"]["crash_rate_pct"], 0.4)
        self.assertEqual(report["metrics"]["anr_rate_pct"], 0.2)
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0][0], "https://playdeveloperreporting.googleapis.com/v1beta1/apps/com.example.orba/crashRateMetricSet:query")
        self.assertEqual(calls[2][0], "https://playdeveloperreporting.googleapis.com/v1beta1/apps/com.example.orba/anrRateMetricSet:query")
        self.assertEqual(calls[0][1]["timelineSpec"]["endTime"]["day"], 3)
        self.assertEqual(self.history(), [("PASS", report)])

    def test_unaligned_latest_never_falls_back_to_adjacent_day(self):
        def query(url, _):
            if "crashRateMetricSet" in url:
                return {"rows": [api_row(1, "userPerceivedCrashRate", "0.1", "200"),
                                 api_row(2, "userPerceivedCrashRate", "0.1", "200")]}
            return {"rows": [api_row(1, "userPerceivedAnrRate", "0.1", "200")]}
        code, report = self.run_api(query, unit="percent")
        self.assertEqual(code, 2)
        self.assertIn("api_vitals_unaligned_latest_day", report["reasons"])
        self.assertIsNone(report["metrics"]["anr_rate_pct"])
        self.assertEqual(self.history(), [("HOLD", report)])

    def test_no_data_denied_adc_and_ambiguous_unit_are_logged(self):
        code, report = self.run_api(lambda *_: {})
        self.assertEqual(code, 2)
        self.assertIn("api_vitals_no_data", report["reasons"])

        def denied(*_):
            raise APIHold("api_permission_or_policy_denied")
        code, report = self.run_api(denied)
        self.assertEqual(code, 2)
        self.assertIn("api_permission_or_policy_denied", report["reasons"])
        with patch("automation.master_bot.google_transport", side_effect=APIHold("adc_unavailable")):
            code, report = self.run_api()
        self.assertEqual(code, 2)
        self.assertIn("adc_unavailable", report["reasons"])

        def no_network(*_):
            self.fail("Unverified unit or package must not access API")
        code, report = self.run_api(no_network, unit=None)
        self.assertEqual(code, 2)
        self.assertIn("api_rate_unit_unverified", report["reasons"])
        self.assertEqual(self.run_api(no_network, package="com.example.other")[0], 2)
        self.assertEqual([x[0] for x in self.history()], ["HOLD"] * 5)

    def test_official_threshold_and_pagination_loop_fail_closed(self):
        def reached(url, _):
            metric = "userPerceivedCrashRate" if "crashRateMetricSet" in url else "userPerceivedAnrRate"
            return {"rows": [api_row(2, metric, "1.09", "200")]}
        code, report = self.run_api(reached, unit="percent")
        self.assertEqual(code, 2)
        self.assertIn("crash_official_overall_threshold_reached", report["reasons"])
        code, report = self.run_api(lambda *_: {"nextPageToken": "loop"})
        self.assertEqual(code, 2)
        self.assertIn("api_pagination_invalid", report["reasons"])

    def test_bad_row_is_hold_and_db_failure_overrides_pass(self):
        def bad(url, _):
            return {"rows": [api_row(3, "userPerceivedCrashRate", "0", "100")]}
        code, report = self.run_api(bad)
        self.assertEqual(code, 2)
        self.assertIn("api_response_invalid", report["reasons"])
        code, report = self.run_api(lambda *_: {}, db=self.root / "missing" / "broken.sqlite")
        self.assertEqual(code, 1)
        self.assertEqual(report["reasons"], ["sqlite_persistence_failed"])



class ReportingTransportStatusTests(unittest.TestCase):
    def test_auth_policy_quota_and_service_failures_are_distinct(self):
        from types import ModuleType, SimpleNamespace
        from unittest.mock import MagicMock, Mock
        from automation.master_bot import google_transport

        google = ModuleType("google")
        auth = ModuleType("google.auth")
        google.auth = auth
        auth.default = Mock(return_value=(object(), None))
        auth.impersonated_credentials = SimpleNamespace()
        class FakeAuthError(Exception):
            pass
        requests = ModuleType("requests")
        requests.exceptions = SimpleNamespace(RequestException=type("RequestError", (Exception,), {}))
        session = MagicMock()
        modules = {
            "google": google, "google.auth": auth,
            "google.auth.exceptions": SimpleNamespace(
                DefaultCredentialsError=type("NoCredentials", (FakeAuthError,), {}),
                RefreshError=type("RefreshError", (FakeAuthError,), {}),
                GoogleAuthError=FakeAuthError),
            "google.auth.transport": ModuleType("google.auth.transport"),
            "google.auth.transport.requests": SimpleNamespace(AuthorizedSession=Mock(return_value=session)),
            "requests": requests, "requests.exceptions": requests.exceptions,
        }
        with patch.dict(sys.modules, modules):
            transport = google_transport()
            for status, reason in (
                (401, "api_authentication_failed"), (403, "api_permission_or_policy_denied"),
                (429, "api_rate_or_quota_limited"), (500, "api_unavailable"),
                (404, "api_package_unavailable"),
            ):
                with self.subTest(status=status):
                    response = session.post.return_value.__enter__.return_value
                    response.status_code = status
                    with self.assertRaises(APIHold) as result:
                        transport("https://playdeveloperreporting.googleapis.com/test", {})
                    self.assertEqual(str(result.exception), reason)
                    response.iter_content.assert_not_called()

if __name__ == "__main__":
    unittest.main()
