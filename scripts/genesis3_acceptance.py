#!/usr/bin/env python3
"""Run a bounded local source→skill→restart→independent-task acceptance.

Uses a real supplied APK for structure evidence, never installs or executes it.
Output is test evidence, not production/phone/model acceptance.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.gateway import Store
from server.acquisition import Runtime, CAPABILITY


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apk", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    original = sha(args.apk)
    args.output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "sources"
        root.mkdir()
        shutil.copyfile(args.apk, root / "owner.apk")
        shutil.copyfile(repo / "server/apk_static_inventory.py", root / "reviewed_adapter.py")
        recipe = {"version": 1, "id": "status.filter", "operation": "text.filter_lines",
                  "needle": "ERROR", "case_sensitive": False, "limit": 5}
        (root / "filter.json").write_text(json.dumps(recipe))
        (root / "first.md").write_text("OK\nERROR first task\n")
        (root / "next.md").write_text("ok\nerror second independent task\n")
        store = Store(Path(folder) / "test.sqlite3")
        runtime = Runtime(store, str(root))
        receipts = []
        for identifier in ("reviewed_adapter.py", "filter.json"):
            result = runtime.acquire({"action": "acquire", "source_id": identifier,
                                      "expected_sha256": sha(root / identifier), "request_id": identifier.replace(".", "_") + "-acquire"})
            assert result["status"] == "TESTED", result
            receipts.append(result)
        first = runtime.tasks({"action": "run", "command": "Eşleşen satırları bul",
                               "source_id": "first.md", "request_id": "first-task-001"})
        assert first["task"]["output"]["lines"] == ["ERROR first task"]
        runtime = Runtime(Store(store.path), str(root))
        later_request = {"action": "run", "command": "Eşleşen satırları bul",
                         "source_id": "next.md", "request_id": "later-task-002"}
        later = runtime.tasks(later_request)
        assert later["task"]["output"]["lines"] == ["error second independent task"]
        assert runtime.tasks(later_request) == later
        apk = runtime.tasks({"action": "run", "command": "APK bileşenlerini incele",
                             "source_id": "owner.apk", "request_id": "real-apk-structure-003"})
        assert apk["task"]["verified"] is True, apk
        assert apk["task"]["source_sha256"] == original
        before_disable = runtime.snapshot()
        runtime.acquire({"action": "disable", "capability_id": CAPABILITY})
        fallback = runtime.tasks({"action": "run", "command": "SHA-256 hesapla",
                                  "source_id": "owner.apk", "request_id": "after-disable-004"})
        assert fallback["task"]["output"]["sha256"] == original
        snapshot = runtime.snapshot()
        assert sha(args.apk) == original and sha(root / "owner.apk") == original
        output = {"schema": "kral.local-acceptance.v1", "environment": "isolated-local-files-sqlite",
                  "production_acceptance": False, "physical_device_tested": False,
                  "live_model_tested": False, "original_apk_sha256": original,
                  "original_preserved": True, "acquisitions": receipts,
                  "first_task": first["task"]["task_id"], "later_task": later["task"]["task_id"],
                  "restart_reuse": True, "idempotent_replay": True,
                  "real_apk_structure_task": apk["task"], "disable_isolated": True,
                  "snapshot": snapshot, "active_before_disable": before_disable["capabilities"]}
    target = args.output / "local-acceptance.json"
    target.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"evidence": str(target), "sha256": sha(target), "restart_reuse": True,
                      "actual_apk_structure": True, "production_acceptance": False}))


if __name__ == "__main__":
    main()
