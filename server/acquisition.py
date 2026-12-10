"""Owner-scoped durable source acquisition, with reviewed adapters only.

No uploaded Python is imported. A byte-identical, reviewed adapter source can
activate its already deployed implementation after a deterministic self-test.
Other files remain inspected data. This is not a general code/model learner.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import time
import unicodedata
import uuid
import tempfile
import zipfile
import os

from .source_owner_tool import inspect_source, SourceInspectionDenied, _open_beneath
from .source_owner_list import list_sources
from .apk_static_inventory import inspect_apk
from .idempotency import request_digest

CAPABILITY = "source.apk_structure.v1"
REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{8,80}\Z")
SHA = re.compile(r"[a-f0-9]{64}\Z")


class AcquisitionDenied(ValueError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value):
    return request_digest(value)


class Runtime:
    def __init__(self, store, root):
        self.store, self.root = store, root
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS kral_sources (
                    source_id TEXT PRIMARY KEY, sha256 TEXT NOT NULL,
                    evidence TEXT NOT NULL, observed_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS kral_capabilities (
                    id TEXT PRIMARY KEY, source_id TEXT NOT NULL,
                    sha256 TEXT NOT NULL, active INTEGER NOT NULL,
                    tested_at INTEGER NOT NULL, reason TEXT);
                CREATE TABLE IF NOT EXISTS kral_requests (
                    request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
                    kind TEXT NOT NULL, result TEXT);
                CREATE TABLE IF NOT EXISTS kral_tasks (
                    task_id TEXT PRIMARY KEY, request_id TEXT UNIQUE NOT NULL,
                    record TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS kral_events (
                    seq INTEGER PRIMARY KEY, record TEXT NOT NULL,
                    previous_sha256 TEXT NOT NULL, sha256 TEXT NOT NULL);
            """)

    def event(self, kind, reference, code):
        # No source bodies, model prompts, secrets, URLs or exception strings.
        row = {"at": int(time.time()), "kind": kind, "reference": reference, "code": code}
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            last = db.execute("SELECT sha256 FROM kral_events ORDER BY seq DESC LIMIT 1").fetchone()
            previous = last[0] if last else "0" * 64
            digest = hashlib.sha256((previous + canonical(row)).encode()).hexdigest()
            db.execute("INSERT INTO kral_events(record,previous_sha256,sha256) VALUES(?,?,?)",
                       (canonical(row), previous, digest))

    def _claim(self, request_id, kind, payload):
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            raise AcquisitionDenied("REQUEST_ID_INVALID")
        digest = fingerprint({"kind": kind, **payload})
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT fingerprint,result FROM kral_requests WHERE request_id=?", (request_id,)).fetchone()
            if row:
                if row[0] != digest:
                    raise AcquisitionDenied("IDEMPOTENCY_CONFLICT")
                if row[1] is None:
                    # Never blindly rerun after a crash or concurrent request.
                    raise AcquisitionDenied("REQUEST_OUTCOME_PENDING")
                return json.loads(row[1])
            db.execute("INSERT INTO kral_requests VALUES(?,?,?,NULL)", (request_id, digest, kind))
        return None

    def _finish(self, request_id, result):
        with self.store.connect() as db:
            db.execute("UPDATE kral_requests SET result=? WHERE request_id=?", (canonical(result), request_id))
        return result

    def inspect(self, source_id):
        evidence = inspect_source(self.root, source_id, include_apk_structure=False)
        with self.store.connect() as db:
            db.execute("INSERT OR REPLACE INTO kral_sources VALUES(?,?,?,?)",
                       (source_id, evidence["sha256"], canonical(evidence), int(time.time())))
        return evidence

    def source_bytes(self, source_id, expected, limit):
        # Validate ID/type/size first, then pin again and match exact bytes.
        evidence = inspect_source(self.root, source_id, max_file_bytes=limit, include_apk_structure=False)
        if evidence["sha256"] != expected:
            raise AcquisitionDenied("SOURCE_HASH_MISMATCH")
        try:
            with _open_beneath(Path(self.root), source_id.split("/")) as stream:
                before = os.fstat(stream.fileno())
                raw = stream.read(limit + 1)
                after = os.fstat(stream.fileno())
        except OSError:
            raise SourceInspectionDenied("SOURCE_READ_DENIED") from None
        if len(raw) > limit or len(raw) != before.st_size or (
            before.st_size, before.st_mtime_ns, before.st_ctime_ns
        ) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns) or hashlib.sha256(raw).hexdigest() != expected:
            raise AcquisitionDenied("SOURCE_CHANGED")
        return raw

    def sources(self, data):
        if data == {"action": "list"}:
            return list_sources(self.root)
        if set(data) == {"action", "source_id"} and data["action"] == "inspect":
            # Existing Android parser expects APK ZIP structure on inspection.
            return {"source": inspect_source(self.root, data["source_id"])}
        raise AcquisitionDenied("SOURCE_FIELDS_INVALID")

    @staticmethod
    def adapter_sha():
        return hashlib.sha256(Path(__file__).with_name("apk_static_inventory.py").read_bytes()).hexdigest()

    @staticmethod
    def adapter_test():
        with tempfile.TemporaryDirectory() as folder:
            apk = Path(folder) / "probe.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"synthetic manifest")
                archive.writestr("classes.dex", b"synthetic dex")
                archive.writestr("lib/arm64-v8a/test.so", b"synthetic library")
            result = inspect_apk(apk, expected_sha256=hashlib.sha256(apk.read_bytes()).hexdigest())
            if (result.get("status"), result.get("dex_count"), result.get("native_abis")) != (
                "ZIP_STRUCTURE_VERIFIED", 1, ["arm64-v8a"]):
                raise AcquisitionDenied("ADAPTER_SELF_TEST_FAILED")
            return {"kind": "synthetic_zip_structure", "passed": True}

    def acquire(self, data):
        if data == {"action": "capabilities"}:
            return {"capabilities": self.capabilities()}
        if set(data) == {"action", "capability_id"} and data["action"] == "disable":
            name = data["capability_id"]
            if not isinstance(name, str) or name not in {r["id"] for r in self.capabilities()}:
                raise AcquisitionDenied("CAPABILITY_UNKNOWN")
            self.disable("OWNER_DISABLED", name)
            return {"capability_id": name, "active": False}
        if set(data) != {"action", "source_id", "expected_sha256", "request_id"} or data["action"] != "acquire":
            raise AcquisitionDenied("ACQUISITION_FIELDS_INVALID")
        source_id, expected, request_id = data["source_id"], data["expected_sha256"], data["request_id"]
        self._source_id(source_id)
        if not isinstance(expected, str) or not SHA.fullmatch(expected):
            raise AcquisitionDenied("SOURCE_HASH_INVALID")
        old = self._claim(request_id, "acquire", {"source_id": source_id, "expected_sha256": expected})
        if old is not None:
            return old
        result = {"source_id": source_id, "sha256": expected, "status": "BLOCKED", "capability_id": None, "reason": None}
        try:
            evidence = self.inspect(source_id)
            if evidence["sha256"] != expected:
                raise AcquisitionDenied("SOURCE_HASH_MISMATCH")
            if source_id.endswith(".json"):
                from .capability_lifecycle import Registry, Refused, _recipe
                raw = self.source_bytes(source_id, expected, 16384)
                registry = Registry(self.store.path)
                try:
                    name = _recipe(raw)["id"]
                    if name == CAPABILITY or name == "source.sha256.v1":
                        raise AcquisitionDenied("CAPABILITY_ID_RESERVED")
                    registry.register_bytes(raw, expected)
                    # Known expected outputs are checked without enabling first.
                    registry.test_registered(name)
                except Refused as error:
                    raise AcquisitionDenied(str(error)) from None
                with self.store.connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if db.execute("UPDATE capability SET enabled=1 WHERE id=? AND source_sha=?",
                                  (name, expected)).rowcount != 1:
                        raise AcquisitionDenied("CAPABILITY_ACTIVATION_CONFLICT")
                    db.execute("INSERT OR REPLACE INTO kral_capabilities VALUES(?,?,?,?,?,?)",
                               (name, source_id, expected, 1, int(time.time()), None))
                result.update(status="TESTED", capability_id=name)
            elif expected != self.adapter_sha():
                result.update(status="ANALYZED", reason="NO_REVIEWED_ADAPTER_FOR_SOURCE")
            else:
                self.adapter_test()
                with self.store.connect() as db:
                    db.execute("INSERT OR REPLACE INTO kral_capabilities VALUES(?,?,?,?,?,?)",
                               (CAPABILITY, source_id, expected, 1, int(time.time()), None))
                result.update(status="TESTED", capability_id=CAPABILITY)
        except (AcquisitionDenied, SourceInspectionDenied) as error:
            result["reason"] = str(error)
        self.event("acquisition", request_id, result["reason"] or "ADAPTER_ACTIVATED")
        return self._finish(request_id, result)

    def disable(self, reason, name=CAPABILITY):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE kral_capabilities SET active=0,reason=? WHERE id=?", (reason, name))
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='capability'").fetchone():
                db.execute("UPDATE capability SET enabled=0 WHERE id=?", (name,))

    def capabilities(self):
        with self.store.connect() as db:
            rows = db.execute("SELECT id,source_id,sha256,active,tested_at,reason FROM kral_capabilities").fetchall()
        return [dict(zip(("id", "source_id", "sha256", "active", "tested_at", "reason"), row)) for row in rows]

    def _adapter(self, name=CAPABILITY):
        rows = [r for r in self.capabilities() if r["id"] == name and r["active"]]
        if not rows:
            raise AcquisitionDenied("CAPABILITY_NOT_ACTIVE")
        row = rows[0]
        try:
            evidence = self.inspect(row["source_id"])
            if evidence["sha256"] != row["sha256"] or (name == CAPABILITY and row["sha256"] != self.adapter_sha()):
                raise AcquisitionDenied("CAPABILITY_SOURCE_CHANGED")
        except (AcquisitionDenied, SourceInspectionDenied):
            self.disable("CAPABILITY_SOURCE_UNAVAILABLE_OR_CHANGED", name)
            raise AcquisitionDenied("CAPABILITY_SOURCE_UNAVAILABLE_OR_CHANGED") from None
        return row

    def select(self, command):
        if not isinstance(command, str) or not 0 < len(command) <= 500:
            raise AcquisitionDenied("COMMAND_INVALID")
        value = unicodedata.normalize("NFKC", command).casefold().replace("i\u0307", "i")
        if value.strip() in {"apk bileşenlerini incele", "apk yapısını incele", "apk incele"}:
            return CAPABILITY
        if value.strip() in {"sha-256 hesapla", "dosyanın hash değerini hesapla"}:
            return "source.sha256.v1"
        if value.strip() in {"eşleşen satırları bul", "eşleşen satırları getir"}:
            candidates = [r for r in self.capabilities() if r["active"] and r["id"] != CAPABILITY]
            if len(candidates) != 1:
                raise AcquisitionDenied("FILTER_CAPABILITY_AMBIGUOUS_OR_MISSING")
            return candidates[0]["id"]
        raise AcquisitionDenied("TASK_NOT_SUPPORTED")

    def tasks(self, data):
        if data == {"action": "list"}:
            with self.store.connect() as db:
                rows = db.execute("SELECT record FROM kral_tasks ORDER BY rowid DESC LIMIT 30").fetchall()
            selected, size = [], 0
            for row in rows:
                cost = len(row[0].encode("utf-8")) + 1
                if len(selected) == 20 or size + cost > 98304:
                    break
                selected.append(json.loads(row[0]))
                size += cost
            return {"tasks": selected, "truncated": len(selected) < len(rows)}
        if set(data) == {"action", "task_id"} and data["action"] == "get":
            if not isinstance(data["task_id"], str):
                raise AcquisitionDenied("TASK_ID_INVALID")
            with self.store.connect() as db:
                row = db.execute("SELECT record FROM kral_tasks WHERE task_id=?", (data["task_id"],)).fetchone()
            if row is None:
                raise AcquisitionDenied("TASK_NOT_FOUND")
            return {"task": json.loads(row[0])}
        if set(data) != {"action", "command", "source_id", "request_id"} or data["action"] != "run":
            raise AcquisitionDenied("TASK_FIELDS_INVALID")
        self._source_id(data["source_id"])
        if not isinstance(data["command"], str) or not 0 < len(data["command"]) <= 500 or any(ord(c) < 32 for c in data["command"]):
            raise AcquisitionDenied("COMMAND_INVALID")
        payload = {k: data[k] for k in ("command", "source_id")}
        old = self._claim(data["request_id"], "task", payload)
        if old is not None:
            return old
        task = {"task_id": uuid.uuid4().hex, "request_id": data["request_id"], **payload,
                "state": "RUNNING", "capability_id": None, "source_sha256": None,
                "output": None, "error": None, "verified": False, "started_at": int(time.time())}
        self._save_task(task)
        try:
            capability = self.select(data["command"])
            task["capability_id"] = capability
            if capability != "source.sha256.v1":
                self._adapter(capability)
            source = inspect_source(self.root, data["source_id"], include_apk_structure=capability == CAPABILITY)
            task["source_sha256"] = source["sha256"]
            if capability == CAPABILITY:
                if source["format_hint"] != "android_apk":
                    raise AcquisitionDenied("TASK_REQUIRES_APK")
                output = source["apk_structure"]
                if output["status"] != "ZIP_STRUCTURE_VERIFIED":
                    raise AcquisitionDenied("APK_STRUCTURE_REJECTED")
            elif capability == "source.sha256.v1":
                output = {"sha256": source["sha256"], "size_bytes": source["size_bytes"]}
            else:
                from .capability_lifecycle import Registry, Refused
                raw = self.source_bytes(data["source_id"], source["sha256"], 65536)
                try:
                    output = Registry(self.store.path).run_bytes(capability, raw)
                except Refused as error:
                    raise AcquisitionDenied(str(error)) from None
            task.update(state="COMPLETED", output=output, verified=True)
        except (AcquisitionDenied, SourceInspectionDenied) as error:
            task.update(state="BLOCKED", error=str(error))
        task["completed_at"] = int(time.time())
        self._save_task(task)
        self.event("task", task["task_id"], task["error"] or "OUTPUT_VERIFIED")
        return self._finish(data["request_id"], {"task": task})

    def _save_task(self, task):
        with self.store.connect() as db:
            db.execute("INSERT OR REPLACE INTO kral_tasks VALUES(?,?,?)",
                       (task["task_id"], task["request_id"], canonical(task)))

    @staticmethod
    def _source_id(value):
        if not isinstance(value, str) or not 0 < len(value) <= 512 or any(ord(c) < 32 for c in value):
            raise AcquisitionDenied("SOURCE_ID_INVALID")

    def snapshot(self):
        with self.store.connect() as db:
            sources = [json.loads(r[0]) for r in db.execute("SELECT evidence FROM kral_sources")]
            events = [dict(zip(("seq", "record", "previous_sha256", "sha256"), r)) for r in
                      db.execute("SELECT seq,record,previous_sha256,sha256 FROM kral_events ORDER BY seq")]
        return {"sources": sources, "capabilities": self.capabilities(),
                "tasks": self.tasks({"action": "list"})["tasks"], "events": events}
