"""Local configuration check; never reads or prints credential values."""
import argparse
import json
import os

REQUIRED = (
    "ORBA_PLAY_ENABLE_LIVE", "ORBA_PLAY_PACKAGE", "ORBA_PLAY_API_RATE_UNIT",
    "ORBA_PLAY_WIF_PROVIDER", "ORBA_PLAY_REPORTING_SA",
)


def inspect(config, private):
    missing = [key for key in REQUIRED if not config.get(key, "").strip()]
    blockers = []
    if not private:
        blockers.append("PUBLIC_REPOSITORY")
    if config.get("ORBA_PLAY_ENABLE_LIVE") != "true":
        blockers.append("LIVE_DISABLED")
    if config.get("ORBA_PLAY_API_RATE_UNIT") not in ("fraction", "percent"):
        blockers.append("INVALID_RATE_UNIT")
    return {
        "state": "HOLD" if blockers or missing else "READY_FOR_AUTH_TEST",
        "blockers": blockers,
        "missing": missing,
        "live_api_verified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository-visibility", choices=("public", "private", "unknown"), default="unknown")
    args = parser.parse_args()
    result = inspect(os.environ, private=args.repository_visibility == "private")
    print(json.dumps(result, sort_keys=True))
    return 2 if result["state"] == "HOLD" else 0


if __name__ == "__main__":
    raise SystemExit(main())
