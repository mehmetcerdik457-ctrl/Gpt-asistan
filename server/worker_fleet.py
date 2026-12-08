"""Fixed PR #132 role registry, with bounded local owner-read adapters only."""
from contextlib import closing
import hashlib
import json
import os

GROUPS = {
    "github": ["repo_inventory", "pr_triage", "issue_triage", "branch_audit", "release_audit"],
    "drive_owner": ["drive_index", "owner_policy", "secret_hygiene", "access_review", "evidence_ledger"],
    "coding": ["python_build", "android_build", "module_scaffold", "dependency_audit", "refactor_check", "api_contract", "migration_check", "code_search", "lint", "type_check"],
    "analysis_test": ["test_unit", "test_integration", "test_regression", "static_security", "coverage", "benchmark", "log_analysis", "failure_triage", "doctor", "reporting"],
    "youtube": ["youtube_metadata", "youtube_download", "youtube_subtitles", "youtube_transcript", "youtube_chapters"],
    "media": ["audio_probe", "audio_convert", "audio_cleanup", "video_probe", "video_transcode", "video_trim", "image_process", "thumbnail", "subtitle_sync", "media_qc"],
    "studio_automation": ["scene_manifest", "timeline", "render_queue", "asset_catalog", "studio_export"],
}
ROLES = tuple((group, role) for group, roles in GROUPS.items() for role in roles)
LOCAL = {"owner_policy", "secret_hygiene", "evidence_ledger", "migration_check", "doctor", "reporting"}
CONFIG_NAMES = ("OPENAI_API_KEY", "KRAL_OPENAI_API_KEY", "OPENAI_PROJECT_ID", "OPENAI_MODEL", "OPENAI_ALLOWED_MODELS")
TABLES = ("owner_binding", "chat", "memory", "owner_tasks", "task_submissions", "idempotency_ledger")
assert len(ROLES) == 50


def _read(store, role):
    if role == "secret_hygiene":
        return {"scope": "configuration_presence_only", "present": {name: bool(os.getenv(name, "").strip()) for name in CONFIG_NAMES}}
    with closing(store.connect()) as db:
        db.execute("PRAGMA query_only=ON")
        remaining = 1000
        def budget():
            nonlocal remaining
            remaining -= 1
            return int(remaining <= 0)
        db.set_progress_handler(budget, 1000)
        db.execute("BEGIN")
        if role == "owner_policy":
            return {"scope": "owner_binding_metadata_only", "binding_present": db.execute("SELECT EXISTS(SELECT 1 FROM owner_binding WHERE singleton=1)").fetchone()[0] == 1}
        if role == "migration_check":
            found = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            return {"scope": "required_tables_only", "required_tables_present": set(TABLES) <= found, "missing_tables": [t for t in TABLES if t not in found]}
        if role == "doctor":
            return {"scope": "sqlite_quick_check", "integrity_ok": db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",), "wal_enabled": db.execute("PRAGMA journal_mode").fetchone() == ("wal",)}
        if role == "reporting":
            return {"scope": "local_counts_only", "chat_count": db.execute("SELECT COUNT(*) FROM chat").fetchone()[0], "memory_count": db.execute("SELECT COUNT(*) FROM memory").fetchone()[0], "task_count": db.execute("SELECT COUNT(*) FROM owner_tasks").fetchone()[0]}
        if role == "evidence_ledger":
            rows = db.execute("SELECT result, result_sha256 FROM owner_tasks WHERE status='completed' ORDER BY task_id LIMIT 101").fetchall()
            verified = sum(isinstance(value, str) and hashlib.sha256(value.encode()).hexdigest() == digest for value, digest in rows[:100])
            return {"scope": "up_to_100_completed_task_results", "verified_result_hashes": verified, "mismatched_result_hashes": len(rows[:100]) - verified, "truncated": len(rows) > 100}
    raise ValueError("FLEET_ROLE_DENIED")


def run_role(gateway, ident):
    group, role = ROLES[int(ident[1:]) - 1]
    row = {"id": ident, "group": group, "role": role}
    if role not in LOCAL:
        return {**row, "status": "NOT_CONFIGURED"}
    try:
        result = _read(gateway.store, role)
        raw = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        return {**row, "status": "COMPLETED_LOCAL_READ", "result": result, "result_sha256": hashlib.sha256(raw).hexdigest()}
    except Exception:
        return {**row, "status": "BLOCKED_LOCAL_READ"}
