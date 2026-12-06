"""Execute the fixed KRAL/OMEGA read-only Git source audit; never grants acceptance."""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess

BLOB_LIMIT = 512 * 1024
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
KOTLIN = "app/src/main/java/com/example/gptasistan/"
# Every slot is a different, explicit source file. No arbitrary task strings,
# credentials, remote API requests or repository-provided code execution.
PLAN = (
    ("kral", "chief-engineer", "server/gateway.py"),
    ("kral", "security-auditor", "server/owner_auth_v1.py"),
    ("kral", "security-auditor", "server/openai_config.py"),
    ("kral", "ai-ml-engineer", "server/openai_model_inventory.py"),
    ("kral", "ai-ml-engineer", "server/local_open_workers.py"),
    ("kral", "chief-engineer", "server/mission_control.py"),
    ("kral", "github-master-ai", "server/mission_dispatch.py"),
    ("kral", "github-master-ai", "server/mission_supervisor.py"),
    ("kral", "code-reviewer", "server/owner_workers.py"),
    ("kral", "code-reviewer", "server/task_runtime.py"),
    ("kral", "code-reviewer", "server/idempotency.py"),
    ("kral", "code-reviewer", "server/kral_memory.py"),
    ("kral", "apk-forensic", "scripts/android_release_artifact.py"),
    ("kral", "release-engineer", "config/android-release-target.json"),
    ("kral", "android-engineer", KOTLIN + "MainActivity.kt"),
    ("kral", "android-engineer", KOTLIN + "KralAndroidCore.kt"),
    ("kral", "security-auditor", KOTLIN + "OwnerExecutionPolicy.kt"),
    ("kral", "android-engineer", KOTLIN + "OwnerGateway.kt"),
    ("kral", "security-auditor", KOTLIN + "OmegaMultiModelClient.kt"),
    ("kral", "android-engineer", KOTLIN + "KralBackup.kt"),
    ("kral", "android-engineer", KOTLIN + "SpeechDraft.kt"),
    ("kral", "test-engineer", "server/tests/test_kral_mission_control.py"),
    ("kral", "test-engineer", "server/tests/test_kral_mission_dispatch.py"),
    ("kral", "test-engineer", "server/tests/test_worker_fleet.py"),
    ("kral", "ci-cd-engineer", ".github/workflows/ci.yml"),
    ("omega", "chief-engineer", "backend/server.py"),
    ("omega", "cloud-engineer", "backend/hosted_server.py"),
    ("omega", "mcp-engineer", "backend/provider_registry.py"),
    ("omega", "code-reviewer", "backend/metadata.py"),
    ("omega", "security-auditor", "backend/owner_auth_v1.py"),
    ("omega", "code-reviewer", "backend/hybrid_retrieval.py"),
    ("omega", "ai-ml-engineer", "backend/hybrid_embedding.py"),
    ("omega", "cloud-engineer", "backend/hybrid_qdrant.py"),
    ("omega", "code-reviewer", "backend/retrieval.py"),
    ("omega", "code-reviewer", "backend/web_console.py"),
    ("omega", "code-reviewer", "backend/local_console.py"),
    ("omega", "test-engineer", "scripts/kral_omega_receipt.py"),
    ("omega", "release-engineer", "evidence/omega-100-acceptance.json"),
    ("omega", "ai-ml-engineer", "local-model/model-assets.mjs"),
    ("omega", "ai-ml-engineer", "local-model/candidate-assets.mjs"),
    ("omega", "ai-ml-engineer", "local-model/local-worker.mjs"),
    ("omega", "ai-ml-engineer", "local-model/embedding.mjs"),
    ("omega", "test-engineer", "local-model/embedding.test.mjs"),
    ("omega", "test-engineer", "local-model/browser-proof.mjs"),
    ("omega", "ci-cd-engineer", ".github/workflows/ci.yml"),
    ("omega", "ci-cd-engineer", ".github/workflows/omega-source-index.yml"),
    ("omega", "cloud-engineer", ".github/workflows/omega-pg18-restore.yml"),
    ("omega", "mcp-engineer", ".github/workflows/omega-external-routing.yml"),
    ("omega", "release-engineer", ".github/workflows/omega-100-acceptance-gate.yml"),
    ("omega", "security-auditor", ".github/workflows/privacy-guard.yml"),
)


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "--no-replace-objects", "-C", str(repo), *args],
        env={"PATH": "/usr/bin:/bin", "GIT_NO_LAZY_FETCH": "1",
             "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1",
             "GIT_CONFIG_GLOBAL": "/dev/null"},
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=10, check=True,
    ).stdout


def inspect_blob(path: str, data: bytes) -> str:
    text = data.decode("utf-8", errors="strict")
    if not text.strip():
        raise ValueError("empty source")
    if path.endswith(".py"):
        ast.parse(text, filename=path)
        return "python_ast"
    if path.endswith(".json"):
        json.loads(text)
        return "json_parse"
    if path.endswith(".kt"):
        if not re.search(r"(?m)^package com\.example\.gptasistan(?:[.\w]*)\s*$", text):
            raise ValueError("package declaration")
        return "kotlin_package_declaration"
    # YAML/JS text hash only: neither syntax nor execution/acceptance claimed.
    return "source_bytes"


def run_slot(number, task, checkouts):
    repo, role, path = task
    checkout, pin = checkouts[repo]
    row = {"worker": f"worker-{number:02}", "role": role, "repo": repo,
           "source_commit": pin, "path": path}
    try:
        tree = git(checkout, "ls-tree", "-z", pin, "--", path)
        match = re.fullmatch(rb"(?:100644|100755) blob ([0-9a-f]{40})\t"
                             + re.escape(path.encode()) + rb"\x00", tree)
        if not match:
            raise ValueError("not one regular blob")
        oid = match[1].decode()
        size = int(git(checkout, "cat-file", "-s", oid))
        if not 0 < size <= BLOB_LIMIT:
            raise ValueError("size out of bounds")
        data = git(checkout, "cat-file", "blob", oid)
        if len(data) != size:
            raise ValueError("blob size mismatch")
        return dict(row, status="INSPECTED", check=inspect_blob(path, data),
                    bytes=size, sha256=hashlib.sha256(data).hexdigest())
    except (OSError, ValueError, TimeoutError, subprocess.SubprocessError,
            SyntaxError, RecursionError):
        return dict(row, status="BLOCKED", reason="SOURCE_INSPECTION_FAILED")


def run(checkouts, workers=4):
    if type(workers) is not int or not 1 <= workers <= 4:
        raise ValueError("concurrency must be 1–4")
    if set(checkouts) != {"kral", "omega"} or len(PLAN) != 50:
        raise ValueError("invalid checkout set or plan")
    if len({(repo, path) for repo, _, path in PLAN}) != 50:
        raise ValueError("duplicate task")
    for checkout, pin in checkouts.values():
        if not COMMIT.fullmatch(pin) or git(checkout, "cat-file", "-t", pin).strip() != b"commit":
            raise ValueError("source commit not available")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(lambda entry: run_slot(*entry, checkouts), enumerate(PLAN, 1)))
    return {"schema": "kral-readonly-source-workers-v1", "parallel_cap": workers,
            "requested": len(rows), "inspected": sum(x["status"] == "INSPECTED" for x in rows),
            "live_model_calls": 0, "acceptance": "NOT_EVALUATED", "receipts": rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for repo in ("kral", "omega"):
        p.add_argument("--" + repo + "-checkout", type=Path, required=True)
        p.add_argument("--" + repo + "-commit", required=True)
    args = p.parse_args()
    try:
        r = run({"kral": (args.kral_checkout, args.kral_commit),
                 "omega": (args.omega_checkout, args.omega_commit)})
    except (OSError, ValueError, subprocess.SubprocessError):
        print(json.dumps({"status": "BLOCKED", "reason": "CHECKOUT_OR_PLAN_INVALID"}))
        return 2
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0 if r["inspected"] == r["requested"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
