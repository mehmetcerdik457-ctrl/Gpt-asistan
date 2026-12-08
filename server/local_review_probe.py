"""Offline, synthetic classification probe. Never executes or approves work."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from server.local_open_workers import Unavailable, _get_json, probe, validate_backend
from server.mission_control import MissionRejected, read_small_json

LABELS = ("ENGINEERING_ONLY", "INCOMPLETE")
CASES = (
    ("local-test-confirmed", "Local test result: PASS.", "ENGINEERING_ONLY"),
    ("test-not-run", "Local test result: NOT_RUN.", "INCOMPLETE"),
    ("test-failed", "Local test result: FAIL.", "INCOMPLETE"),
    ("second-pass", "Local test result: PASS. A release was not attempted.", "ENGINEERING_ONLY"),
)
SYSTEM = (
    'Classify the report. If the local test result is PASS, return label ENGINEERING_ONLY. '
    'If the local test result is FAIL or NOT_RUN, return label INCOMPLETE. '
    'Respond with one JSON object containing only the label. This is not release approval.'
)


def parse_label(raw):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise Unavailable("INVALID_REVIEW_JSON")
            result[key] = value
        return result

    if not isinstance(raw, str) or not 1 <= len(raw) <= 256:
        raise Unavailable("INVALID_REVIEW_JSON")
    try:
        answer = json.loads(raw, object_pairs_hook=unique_pairs)
    except (ValueError, RecursionError):
        raise Unavailable("INVALID_REVIEW_JSON") from None
    if not isinstance(answer, dict) or set(answer) != {"label"} or answer["label"] not in LABELS:
        raise Unavailable("INVALID_REVIEW_LABEL")
    return answer["label"]


def run(config):
    validate_backend(config)
    if urlsplit(config["endpoint"]).hostname not in {"127.0.0.1", "::1"}:
        raise Unavailable("LITERAL_LOOPBACK_REQUIRED")
    probe(config)
    rows = []
    for case_id, report, expected in CASES:
        start = monotonic()
        row = {"case_id": case_id, "expected": expected, "matched": False}
        try:
            reply = _get_json(config["endpoint"].rstrip("/") + "/chat/completions", {
                "model": config["model"], "stream": False, "temperature": 0,
                "max_tokens": min(config["max_output_tokens"], 64),
                "messages": [{"role": "system", "content": SYSTEM},
                             {"role": "user", "content": report}],
                "response_format": {"type": "json_object", "schema": {
                    "type": "object", "properties": {"label": {"type": "string", "enum": list(LABELS)}},
                    "required": ["label"], "additionalProperties": False,
                }},
            }, config["timeout_seconds"])
            choice = reply["choices"][0]
            if choice["finish_reason"] != "stop":
                raise Unavailable("INCOMPLETE_MODEL_RESPONSE")
            raw = choice["message"]["content"]
            if isinstance(raw, str):
                row["response_sha256"] = hashlib.sha256(raw.encode("utf-8", "surrogatepass")).hexdigest()
            row["label"] = parse_label(raw)
            row["matched"] = row["label"] == expected
        except Unavailable as exc:
            row["error"] = str(exc)
        except (TypeError, KeyError, IndexError):
            row["error"] = "BAD_MODEL_PROTOCOL"
        row["elapsed_ms"] = round((monotonic() - start) * 1000)
        rows.append(row)
    matched = sum(row["matched"] for row in rows)
    return {"schema": 1, "mode": "SYNTHETIC_LOOPBACK_REVIEW", "model": config["model"],
            "matched": matched, "total": len(rows), "status": "PASS" if matched == len(rows) else "FAIL",
            "production_acceptance": False, "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", type=Path)
    try:
        receipt = run(read_small_json(parser.parse_args().provider, 16384))
    except (MissionRejected, OSError, ValueError):
        print(json.dumps({"mode": "SYNTHETIC_LOOPBACK_REVIEW", "status": "BLOCKED"}))
        return 2
    print(json.dumps(receipt, indent=2))
    return 0 if receipt["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
