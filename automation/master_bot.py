#!/usr/bin/env python3
"""ORBA Play gate: normalized CSVs in, one JSON report out."""
import argparse
import csv
import json
import os
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

DAILY = ("date", "impressions", "clicks", "acquisitions", "first_opens", "activated")
VITALS = ("date", "crash_rate_pct", "anr_rate_pct", "crash_sample", "anr_sample")
RETENTION = ("cohort_date", "cohort_size", "d1_retained", "d7_retained")


SCOPE = "https://www.googleapis.com/auth/playdeveloperreporting"
ENDPOINT = "https://playdeveloperreporting.googleapis.com/v1beta1/apps"
PLAY_TZ = "America/Los_Angeles"
PACKAGE_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")
IMPERSONATE_RE = re.compile(r"[A-Za-z0-9_-]+@[A-Za-z0-9.-]+\.iam\.gserviceaccount\.com")
API_TYPES = {"crash": ("crashRateMetricSet", "userPerceivedCrashRate"),
             "anr": ("anrRateMetricSet", "userPerceivedAnrRate")}
LIMITS = {"crash": (Decimal("0.80"), Decimal("1.09")),
          "anr": (Decimal("0.35"), Decimal("0.47"))}
MAX_PAGES = 5
PAGE_SIZE = 100
MAX_RESPONSE_BYTES = 256 * 1024


class APIHold(Exception):
    """A sanitized external-source failure. Never embed response or auth details."""


def google_transport(impersonate=None):
    try:
        import google.auth
        from google.auth import impersonated_credentials
        from google.auth.exceptions import DefaultCredentialsError, RefreshError, GoogleAuthError
        from google.auth.transport.requests import AuthorizedSession
        from requests.exceptions import RequestException
    except ImportError as exc:
        raise APIHold("adc_dependency_missing") from exc
    try:
        source_scopes = ["https://www.googleapis.com/auth/cloud-platform"] if impersonate else [SCOPE]
        creds, _project = google.auth.default(scopes=source_scopes)
        if impersonate:
            creds = impersonated_credentials.Credentials(
                source_credentials=creds, target_principal=impersonate,
                target_scopes=[SCOPE], lifetime=600,
            )
        session = AuthorizedSession(creds, max_refresh_attempts=1, refresh_timeout=10)
    except DefaultCredentialsError as exc:
        raise APIHold("adc_unavailable") from exc
    except (GoogleAuthError, OSError, ValueError) as exc:
        raise APIHold("adc_initialization_failed") from exc

    def query(url, body):
        try:
            with session.post(url, json=body, timeout=(5, 15), max_allowed_time=20,
                              allow_redirects=False, stream=True) as response:
                if response.status_code == 401:
                    raise APIHold("api_authentication_failed")
                if response.status_code == 403:
                    raise APIHold("api_permission_or_policy_denied")
                if response.status_code == 404:
                    raise APIHold("api_package_unavailable")
                if response.status_code == 429:
                    raise APIHold("api_rate_or_quota_limited")
                if response.status_code >= 500:
                    raise APIHold("api_unavailable")
                if response.status_code != 200:
                    raise APIHold("api_request_rejected")
                data = bytearray()
                for chunk in response.iter_content(chunk_size=16 * 1024):
                    data.extend(chunk)
                    if len(data) > MAX_RESPONSE_BYTES:
                        raise APIHold("api_response_too_large")
                try:
                    return json.loads(data)
                except (UnicodeError, ValueError) as exc:
                    raise APIHold("api_response_invalid") from exc
        except RefreshError as exc:
            raise APIHold("adc_refresh_failed") from exc
        except (RequestException, GoogleAuthError) as exc:
            raise APIHold("api_transport_failed") from exc
    return query


def day_json(day):
    return {"year": day.year, "month": day.month, "day": day.day,
            "timeZone": {"id": PLAY_TZ}}


def api_day(obj):
    if not isinstance(obj, dict) or obj.get("timeZone", {"id": PLAY_TZ}) != {"id": PLAY_TZ}:
        raise APIHold("api_response_invalid")
    if any(obj.get(field, 0) != 0 for field in ("hours", "minutes", "seconds", "nanos")) or "utcOffset" in obj:
        raise APIHold("api_response_invalid")
    try:
        parts = [obj[k] for k in ("year", "month", "day")]
        if any(type(x) is not int for x in parts):
            raise ValueError
        return date(*parts)
    except (KeyError, ValueError) as exc:
        raise APIHold("api_response_invalid") from exc


def api_decimal(obj):
    value = obj.get("decimalValue")
    value = value.get("value") if isinstance(value, dict) else None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,13}(?:\.[0-9]{1,18})?(?:[eE][+-]?[0-9]{1,2})?", value):
        raise APIHold("api_response_invalid")
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise APIHold("api_response_invalid") from exc


def query_metric(transport, package, name, start, end, unit):
    resource, metric = API_TYPES[name]
    url = f"{ENDPOINT}/{package}/{resource}:query"
    base_body = {"timelineSpec": {"aggregationPeriod": "DAILY",
                                  "startTime": day_json(start), "endTime": day_json(end)},
                 "metrics": [metric, "distinctUsers"], "pageSize": PAGE_SIZE,
                 "userCohort": "OS_PUBLIC"}
    token, seen, values = "", set(), {}
    for _ in range(MAX_PAGES):
        payload = transport(url, dict(base_body, pageToken=token) if token else dict(base_body))
        if not isinstance(payload, dict):
            raise APIHold("api_response_invalid")
        rows = payload.get("rows", [])
        if not isinstance(rows, list) or len(rows) > PAGE_SIZE:
            raise APIHold("api_response_invalid")
        for row in rows:
            if (not isinstance(row, dict) or row.get("aggregationPeriod") != "DAILY"
                    or row.get("dimensions", []) != []):
                raise APIHold("api_response_invalid")
            day = api_day(row.get("startTime"))
            if day in values or not start <= day < end:
                raise APIHold("api_response_invalid")
            metrics = row.get("metrics")
            if not isinstance(metrics, list) or len(metrics) > 2:
                raise APIHold("api_response_invalid")
            extracted = {}
            for item in metrics:
                key = item.get("metric") if isinstance(item, dict) else None
                if not isinstance(key, str) or key not in (metric, "distinctUsers") or key in extracted:
                    raise APIHold("api_response_invalid")
                extracted[key] = api_decimal(item)
            rate, sample = extracted.get(metric), extracted.get("distinctUsers")
            if rate is not None:
                if not 0 <= rate <= (1 if unit == "fraction" else 100):
                    raise APIHold("api_response_invalid")
                if unit == "fraction":
                    rate *= 100
            if sample is not None and (sample > 10**12 or sample != sample.to_integral_value()):
                raise APIHold("api_response_invalid")
            if sample == 0 and rate is not None:
                if rate != 0:
                    raise APIHold("api_response_invalid")
                rate = None  # zero sample cannot prove a zero error rate
            values[day] = (rate, None if sample is None else int(sample))
        token = payload.get("nextPageToken", "")
        if not token:
            if token != "":
                raise APIHold("api_response_invalid")
            return values
        if not isinstance(token, str) or len(token) > 4096 or token in seen:
            raise APIHold("api_pagination_invalid")
        seen.add(token)
    raise APIHold("api_pagination_limit")


def api_vitals(package, as_of, max_lag, unit, transport):
    start = as_of - timedelta(days=max(14, max_lag))
    values = {name: query_metric(transport, package, name, start, as_of, unit)
              for name in API_TYPES}
    latest = max((day for series in values.values() for day in series), default=None)
    if latest is None:
        return None, {}, ["api_vitals_no_data"]
    if any(latest not in series for series in values.values()):
        return latest, {}, ["api_vitals_unaligned_latest_day"]
    return latest, {name: series[latest] for name, series in values.items()}, []


def read_table(folder, filename, columns, as_of):
    path = folder / filename
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        if not reader.fieldnames:
            return []
        if len(reader.fieldnames) != len(columns) or set(reader.fieldnames) != set(columns):
            raise ValueError(f"{filename}: invalid CSV header")
        result, seen = [], set()
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"{filename}:{reader.line_num}: invalid column count")
            row = {k: v.strip() for k, v in row.items()}
            if not any(row.values()):
                continue
            day = date.fromisoformat(row[columns[0]])
            if day in seen or day >= as_of:
                raise ValueError(f"{filename}:{reader.line_num}: duplicate or unclosed day")
            seen.add(day)
            result.append((day, row))
        return sorted(result)


def integer(value):
    if not value:
        return None
    if not re.fullmatch(r"[0-9]{1,12}", value):
        raise ValueError("counts must be non-negative integers")
    return int(value)


def percent(value):
    if not value:
        return None
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,12})?", value):
        raise ValueError("invalid percentage points")
    n = Decimal(value)
    if n > 100:
        raise ValueError("percentage points exceed 100")
    return n


def ratio(n, d):
    if n is not None and d is not None and n > d:
        raise ValueError("numerator exceeds its own denominator")
    return round(100 * n / d, 4) if n is not None and d else None


def inspect(folder, as_of, min_sample=100, max_lag=3, *, source="csv",
            package=None, unit=None, impersonate=None, transport=None):
    if not folder.is_dir() or min_sample < 1 or not 1 <= max_lag <= 31:
        raise ValueError("valid directory, min_sample >= 1 and 1 <= max_lag <= 31 required")
    reasons, metrics, days = [], {}, {}

    def latest(filename, columns, max_age, mature=0):
        eligible = [(d, row) for d, row in read_table(folder, filename, columns, as_of)
                    if (as_of - d).days > mature]
        label = filename.removesuffix(".csv") + (f"_D{mature}" if mature else "")
        if not eligible:
            reasons.append(label + "_missing")
            return dict.fromkeys(columns, "")
        d, row = eligible[-1]
        days[label] = d.isoformat()
        if (as_of - d).days > max_age:
            reasons.append(label + "_stale")
        return row

    daily = latest("daily.csv", DAILY, max_lag)
    imp, clicks, acquisitions, opens, active = (integer(daily[k]) for k in DAILY[1:])
    metrics.update(ctr_pct=ratio(clicks, imp), acquisitions=acquisitions,
                   activation_pct=ratio(active, opens))
    for key in ("ctr_pct", "acquisitions", "activation_pct"):
        if metrics[key] is None:
            reasons.append(key + "_missing")

    for n in (1, 7):
        row = latest("retention.csv", RETENTION, max_lag + n, mature=n)
        key = f"d{n}_retention_pct"
        metrics[key] = ratio(integer(row[f"d{n}_retained"]), integer(row["cohort_size"]))
        if metrics[key] is None:
            reasons.append(key + "_missing")

    if source == "csv":
        vitals = latest("vitals.csv", VITALS, max_lag)
        values = {name: (percent(vitals[name + "_rate_pct"]),
                         integer(vitals[name + "_sample"])) for name in LIMITS}
    elif source == "google":
        if not package or not PACKAGE_RE.fullmatch(package) or package != os.getenv("ORBA_PLAY_ALLOWED_PACKAGE"):
            reasons.append("api_package_not_allowlisted")
            values = {}
        elif unit not in ("fraction", "percent"):
            reasons.append("api_rate_unit_unverified")
            values = {}
        elif impersonate and not IMPERSONATE_RE.fullmatch(impersonate):
            reasons.append("adc_impersonation_target_invalid")
            values = {}
        else:
            try:
                day, values, problems = api_vitals(package, as_of, max_lag, unit,
                                                  transport or google_transport(impersonate))
                reasons.extend(problems)
                if day:
                    days["vitals"] = day.isoformat()
                    if (as_of - day).days > max_lag:
                        reasons.append("vitals_stale")
            except APIHold as exc:
                values = {}
                reasons.append(str(exc))
    else:
        raise ValueError("unsupported Vitals source")

    for name, (limit, official) in LIMITS.items():
        value, sample = values.get(name, (None, None))
        metrics[name + "_rate_pct"] = None if value is None else float(value)
        metrics[name + "_sample"] = sample
        if value is None or sample is None:
            reasons.append(name + "_missing")
        if sample is not None and sample < min_sample:
            reasons.append(name + "_low_sample")
        if value is not None and value >= limit:
            reasons.append(name + "_threshold_reached")
        if value is not None and value >= official:
            reasons.append(name + "_official_overall_threshold_reached")

    return {"decision": "HOLD" if reasons else "PASS", "as_of": as_of.isoformat(),
            "days": days, "metrics": metrics, "reasons": reasons,
            "vitals_source": source, "writes_to_google_play": False,
            "package": (package if source == "google" and package and PACKAGE_RE.fullmatch(package)
                        and package == os.getenv("ORBA_PLAY_ALLOWED_PACKAGE") else None),
            "vitals_sample_policy": "approximate distinct users for API mode",
            "threshold_scope": "local daily evaluation, not Play rolling or per-device assessment",
            "thresholds_pct": {n: {"internal": float(v[0]), "official_overall": float(v[1])}
                               for n, v in LIMITS.items()},
            "official_threshold_source": "https://developer.android.com/google/play/vitals"}


def atomic_log(path, report):
    payload = json.dumps(report, allow_nan=False)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS play_gate_runs (
            id INTEGER PRIMARY KEY, recorded_utc TEXT NOT NULL
            DEFAULT CURRENT_TIMESTAMP, decision TEXT NOT NULL, report TEXT NOT NULL
        )""")
        db.execute("INSERT INTO play_gate_runs(decision, report) VALUES (?, ?)",
                   (report["decision"], payload))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


class CLI(argparse.ArgumentParser):
    def error(self, message):
        # Do not echo CLI argument values (which could include misplaced credentials).
        print(json.dumps({"decision": "ERROR", "reasons": ["invalid_cli_arguments"]}))
        self.exit(1)


def main(argv=None, *, transport=None):
    parser = CLI()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat,
                        default=datetime.now(ZoneInfo(PLAY_TZ)).date())
    parser.add_argument("--db", type=Path, help="local SQLite decision history; required in google mode")
    parser.add_argument("--min-vitals-sample", type=int, default=100)
    parser.add_argument("--max-data-lag-days", type=int, default=3)
    parser.add_argument("--vitals-source", choices=("csv", "google"), default="csv")
    parser.add_argument("--package", default=None)
    parser.add_argument("--api-rate-unit", choices=("fraction", "percent"))
    parser.add_argument("--impersonate-service-account", default=None)
    args = parser.parse_args(argv)
    output_code = 0
    if args.vitals_source == "google" and not args.db:
        print(json.dumps({"decision": "ERROR", "reasons": ["sqlite_history_required"]}))
        return 1
    try:
        report = inspect(args.input, args.as_of, args.min_vitals_sample, args.max_data_lag_days,
                         source=args.vitals_source, package=args.package,
                         unit=args.api_rate_unit, impersonate=args.impersonate_service_account,
                         transport=transport)
        output_code = 0 if report["decision"] == "PASS" else 2
    except (OSError, UnicodeError, csv.Error, ValueError):
        report = {"decision": "ERROR", "as_of": args.as_of.isoformat(),
                  "vitals_source": args.vitals_source, "reasons": ["invalid_input_or_io"]}
        output_code = 1
    if args.db:
        try:
            atomic_log(args.db, report)
        except (sqlite3.Error, OSError):
            print(json.dumps({"decision": "ERROR", "reasons": ["sqlite_persistence_failed"]}))
            return 1
    print(json.dumps(report, allow_nan=False))
    return output_code


if __name__ == "__main__":
    sys.exit(main())
