"""Single-owner HTTP service. Deploy behind HTTPS with a persistent private volume.

Provider access is server-only. Every protected request needs both enrolled EC
signatures and a fresh nonce; an email, device identifier or health response is
never authentication. No private OMEGA runtime is represented by this service.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import owner_auth_v1 as auth
from .play_gateway_boundary import PlayBoundaryError
from .play_rtdn import ENDPOINT as RTDN_PATH, RtdnDenied, RtdnRetry
from . import email_otp, kral_memory, idempotency, owner_workers, task_runtime, openai_config, openai_model_inventory

CONTRACT = "OMEGA-OWNER-API-V1"
# CORS health exposure is opt-in and accepts one exact serialized HTTPS origin.
PANEL_HEALTH_ORIGIN_RE = re.compile(
    r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}"
)
PREFIX = "/api/v1/owner/"
MAX_BODY = 65536
MAX_RESPONSE = 262144
MODEL_TTL = 900
CHAT_PREPARATION_BUDGET = 8.0
MODEL_PROBE_TIMEOUT_SECONDS = 12
MODEL_ID = re.compile(r"[A-Za-z0-9._:/-]{1,160}")


class Denied(Exception):
    def __init__(self, code, status=400, *, provider_http_status=None,
                 provider_request_id=None, provider_error_code=None,
                 retryable=False, retry_after_seconds=None):
        self.code, self.status = code, status
        self.provider_http_status = provider_http_status
        self.provider_request_id = provider_request_id
        self.provider_error_code = provider_error_code
        self.retryable = bool(retryable)
        self.retry_after_seconds = retry_after_seconds
        super().__init__(code)


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Denied("PROVIDER_REDIRECT_DENIED", 502)


class OpenAIProvider:
    """Fixed official endpoint; arbitrary upstream URLs are not accepted."""
    name = "openai"

    def configured(self):
        return bool(openai_config.api_key())

    def candidates(self):
        models = [m.strip() for m in os.getenv("OPENAI_ALLOWED_MODELS", "").split(",") if m.strip()]
        if len(models) > 4 or any(not MODEL_ID.fullmatch(m) or openai_config.contains_credential(m) for m in models):
            raise Denied("MODEL_CONFIGURATION_INVALID", 503)
        preferred = os.getenv("OPENAI_MODEL_PREFERRED", "").strip() or os.getenv("OPENAI_MODEL", "").strip()
        ordered = list(dict.fromkeys(models))
        if preferred and preferred in ordered:
            ordered.remove(preferred)
            ordered.insert(0, preferred)
        return tuple(ordered)

    @staticmethod
    def _safe_header(headers, name, limit=160, *, secret=None):
        try:
            value = headers.get(name)
        except Exception:
            return None
        if not isinstance(value, str) or not value.isascii() or not 1 <= len(value) <= limit:
            return None
        if secret and secret in value:
            return None
        return value

    @staticmethod
    def _retry_after(headers):
        value = OpenAIProvider._safe_header(headers, "Retry-After", 16)
        if value is None or not value.isdigit():
            return None
        seconds = int(value)
        return seconds if 0 <= seconds <= 86400 else None

    @staticmethod
    def _safe_error_code(raw, *, secret=None):
        try:
            value = json.loads(raw)
            error = value.get("error", {}) if isinstance(value, dict) else {}
            code = error.get("code") if isinstance(error, dict) else None
            if (isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code)
                    and not (secret and secret in code)):
                return code
        except (ValueError, TypeError):
            pass
        return None

    def reply(self, model, message, *, probe=False):
        text, returned_model, elapsed, _metadata = self.reply_with_metadata(
            model, message, probe=probe
        )
        return text, returned_model, elapsed

    def reply_with_metadata(self, model, message, *, probe=False,
                            request_metadata=None, client_request_id=None):
        key = openai_config.api_key()
        if not key:
            raise Denied("PROVIDER_NOT_CONFIGURED", 503)
        try:
            project_headers = openai_config.project_headers()
        except openai_config.ProjectConfigurationError:
            raise Denied("OPENAI_PROJECT_CONFIGURATION_INVALID", 503) from None
        payload = {"model": model, "input": message,
                   "max_output_tokens": 64 if probe else 1024, "store": False}
        if request_metadata is not None:
            if (not isinstance(request_metadata, dict) or len(request_metadata) > 16 or
                    any(not isinstance(k, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", k)
                        or not isinstance(v, str) or len(v) > 512
                        for k, v in request_metadata.items())):
                raise Denied("PROVIDER_METADATA_INVALID", 400)
            payload["metadata"] = request_metadata
        headers = {
            "Authorization": "Bearer " + key, "Content-Type": "application/json",
            "User-Agent": "kral-owner-gateway/1.0"}
        headers.update(project_headers)
        if client_request_id is not None:
            if (not isinstance(client_request_id, str) or not client_request_id.isascii()
                    or not 1 <= len(client_request_id) <= 512):
                raise Denied("PROVIDER_CLIENT_REQUEST_ID_INVALID", 400)
            headers["X-Client-Request-Id"] = client_request_id
        body = json_bytes(payload)
        req = urllib.request.Request("https://api.openai.com/v1/responses", data=body,
                                     method="POST", headers=headers)
        started = time.monotonic()
        try:
            with urllib.request.build_opener(NoRedirect()).open(
                    req, timeout=MODEL_PROBE_TIMEOUT_SECONDS if probe else 30) as response:
                status = getattr(response, "status", 200)
                response_headers = getattr(response, "headers", {}) or {}
                request_id = self._safe_header(response_headers, "x-request-id", secret=key)
                if status != 200:
                    raise Denied("PROVIDER_HTTP_FAILURE", 502,
                                 provider_http_status=status, provider_request_id=request_id)
                raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise Denied("PROVIDER_RESPONSE_TOO_LARGE", 502,
                             provider_http_status=200, provider_request_id=request_id)
            data = json.loads(raw)
            if not isinstance(data, dict) or data.get("status") != "completed":
                raise Denied("PROVIDER_RESPONSE_INCOMPLETE", 502,
                             provider_http_status=200, provider_request_id=request_id)
            returned_model = data.get("model")
            if (not isinstance(returned_model, str) or not MODEL_ID.fullmatch(returned_model)
                    or openai_config.contains_credential(returned_model)):
                raise Denied("PROVIDER_MODEL_MISSING", 502,
                             provider_http_status=200, provider_request_id=request_id)
            response_id = data.get("id")
            if (not isinstance(response_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", response_id)
                    or openai_config.contains_credential(response_id)):
                raise Denied("PROVIDER_RESPONSE_ID_INVALID", 502,
                             provider_http_status=200, provider_request_id=request_id)
            chunks = [part["text"] for item in data.get("output", []) if isinstance(item, dict)
                      and item.get("type") == "message" for part in item.get("content", [])
                      if isinstance(part, dict) and part.get("type") == "output_text"
                      and isinstance(part.get("text"), str)]
            text = "\n".join(chunks).strip()
            if not text or len(text) > 16000 or openai_config.contains_credential(text):
                raise Denied("PROVIDER_TEXT_INVALID", 502,
                             provider_http_status=200, provider_request_id=request_id)
            elapsed = max(0, round((time.monotonic() - started) * 1000))
            return text, returned_model, elapsed, {
                "response_id": response_id, "request_id": request_id,
                "http_status": 200, "provider_error_code": None,
                "retryable": False, "retry_after_seconds": None,
            }
        except urllib.error.HTTPError as exc:
            # Read only a small bounded error body to classify retryability; never relay it.
            response_headers = exc.headers or {}
            request_id = self._safe_header(response_headers, "x-request-id", secret=key)
            retry_after = self._retry_after(response_headers)
            try:
                error_body = exc.read(8193)
                error_code = self._safe_error_code(error_body[:8192], secret=key)
            except Exception:
                error_code = None
            finally:
                exc.close()
            retryable = (
                exc.code == 429 and error_code in {"rate_limit_exceeded", "slow_down"} or
                exc.code == 503 and error_code in {"server_is_overloaded", "server_overloaded"} or
                exc.code == 500 and error_code in {"server_error", "internal_server_error"}
            )
            code = ("PROVIDER_AUTH_DENIED" if exc.code == 401 else
                    "PROVIDER_MODEL_OR_PERMISSION_DENIED" if exc.code == 403 else
                    "PROVIDER_MODEL_NOT_AVAILABLE" if exc.code == 404 else
                    "PROVIDER_QUOTA_OR_RATE_LIMIT" if exc.code == 429 else
                    "PROVIDER_HTTP_FAILURE")
            raise Denied(code, 502, provider_http_status=exc.code,
                         provider_request_id=request_id, provider_error_code=error_code,
                         retryable=retryable, retry_after_seconds=retry_after) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise Denied("PROVIDER_CONNECTION_FAILED", 502, retryable=True) from None
        except (ValueError, TypeError, KeyError):
            raise Denied("PROVIDER_RESPONSE_INVALID", 502) from None



class CometAPIProvider(OpenAIProvider):
    """Explicit server-only opt-in to CometAPI; never automatically fail over."""
    name = "cometapi"

    @staticmethod
    def _key():
        return os.getenv("COMETAPI_API_KEY", "").strip()

    def configured(self):
        return bool(self._key())

    def candidates(self):
        key = self._key()
        models = tuple(dict.fromkeys(m.strip() for m in
                       os.getenv("COMETAPI_ALLOWED_MODELS", "").split(",") if m.strip()))
        if len(models) > 4 or any(not MODEL_ID.fullmatch(m) or m.lower() == "auto"
                                 or (key and key in m) or openai_config.contains_credential(m)
                                 for m in models):
            raise Denied("MODEL_CONFIGURATION_INVALID", 503)
        return models

    def reply_with_metadata(self, model, message, *, probe=False,
                            request_metadata=None, client_request_id=None):
        key = self._key()
        if not key:
            raise Denied("PROVIDER_NOT_CONFIGURED", 503)
        if model not in self.candidates():
            raise Denied("MODEL_CONFIGURATION_INVALID", 400)
        if not isinstance(message, str) or key in message or openai_config.contains_credential(message):
            raise Denied("PROVIDER_TEXT_INVALID", 400)
        payload = {"model": model, "messages": [{"role": "user", "content": message}],
                   "max_tokens": 64 if probe else 1024, "stream": False}
        headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json",
                   "User-Agent": "kral-owner-gateway/1.0"}
        # Internal task metadata stays local.
        if client_request_id is not None:
            if not isinstance(client_request_id, str) or not re.fullmatch(
                    r"[A-Za-z0-9_-]{1,160}", client_request_id) or key in client_request_id:
                raise Denied("PROVIDER_CLIENT_REQUEST_ID_INVALID", 400)
            headers["X-Client-Request-Id"] = client_request_id
        req = urllib.request.Request("https://api.cometapi.com/v1/chat/completions",
                                     data=json_bytes(payload), method="POST", headers=headers)
        started = time.monotonic()
        try:
            with urllib.request.build_opener(NoRedirect()).open(
                    req, timeout=MODEL_PROBE_TIMEOUT_SECONDS if probe else 30) as response:
                status = getattr(response, "status", 200)
                request_id = self._safe_header(getattr(response, "headers", {}) or {},
                                               "x-request-id", secret=key)
                if request_id and (not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", request_id)
                                   or openai_config.contains_credential(request_id)):
                    request_id = None
                if status != 200:
                    raise Denied("PROVIDER_HTTP_FAILURE", 502, provider_http_status=status)
                raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise Denied("PROVIDER_RESPONSE_TOO_LARGE", 502, provider_http_status=200)
            data = json.loads(raw)
            if not isinstance(data, dict) or data.get("model") != model:
                raise Denied("PROVIDER_MODEL_CHANGED", 502, provider_http_status=200)
            ident = data.get("id")
            if (not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", ident)
                    or key in ident or openai_config.contains_credential(ident)):
                raise Denied("PROVIDER_RESPONSE_ID_INVALID", 502, provider_http_status=200)
            choices = data.get("choices")
            if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
                raise Denied("PROVIDER_RESPONSE_INVALID", 502)
            choice = choices[0]
            if choice.get("finish_reason") != "stop" or not isinstance(choice.get("message"), dict):
                raise Denied("PROVIDER_RESPONSE_INCOMPLETE", 502, provider_http_status=200)
            answer = choice["message"].get("content")
            if (not isinstance(answer, str) or not answer.strip() or len(answer) > 16000
                    or key in answer or openai_config.contains_credential(answer)):
                raise Denied("PROVIDER_TEXT_INVALID", 502, provider_http_status=200)
            return answer.strip(), model, max(0, round((time.monotonic()-started)*1000)), {
                "response_id": ident, "request_id": request_id, "http_status": 200,
                "provider_error_code": None, "retryable": False, "retry_after_seconds": None}
        except urllib.error.HTTPError as exc:
            status = exc.code
            retry_after = self._retry_after(exc.headers or {})
            exc.close()
            code = {401:"PROVIDER_AUTH_DENIED",403:"PROVIDER_MODEL_OR_PERMISSION_DENIED",
                    404:"PROVIDER_MODEL_NOT_AVAILABLE",429:"PROVIDER_QUOTA_OR_RATE_LIMIT"}.get(
                        status, "PROVIDER_HTTP_FAILURE")
            raise Denied(code, 502, provider_http_status=status,
                         retry_after_seconds=retry_after) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise Denied("PROVIDER_CONNECTION_FAILED", 502) from None
        except (ValueError, TypeError, KeyError):
            raise Denied("PROVIDER_RESPONSE_INVALID", 502) from None


def configured_provider():
    selected = os.getenv("KRAL_AI_PROVIDER", "openai").strip()
    if selected == "openai":
        return OpenAIProvider()
    if selected == "cometapi":
        return CometAPIProvider()
    raise Denied("PROVIDER_CONFIGURATION_INVALID", 503)


class Store:
    def __init__(self, path):
        self.path = Path(path)
        if not self.path.is_absolute() or not self.path.parent.is_dir():
            raise ValueError("OMEGA_DATA_DB must use an existing private absolute directory")
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS chat (
                    id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, question TEXT NOT NULL,
                    answer TEXT NOT NULL, model TEXT NOT NULL, provider TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS memory (
                    id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, text TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS owner_binding (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    owner_id TEXT NOT NULL, public_key_sha256 TEXT NOT NULL);
            """)
            kral_memory.initialize(db)
            idempotency.initialize(db)
        os.chmod(self.path, 0o600)

    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=3)
        db.execute("PRAGMA busy_timeout=3000")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        kral_memory.load_vector_extension(db)
        return db

    def bind_owner(self, owner_id, public_key_sha256):
        """An identity configuration change cannot silently inherit another owner DB."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT owner_id,public_key_sha256 FROM owner_binding WHERE singleton=1").fetchone()
            if row is None:
                populated = db.execute("SELECT EXISTS(SELECT 1 FROM chat) OR EXISTS(SELECT 1 FROM memory)").fetchone()[0]
                for table in ("kral_sources", "kral_capabilities", "kral_tasks", "capability"):
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                        populated = populated or db.execute("SELECT EXISTS(SELECT 1 FROM " + table + ")").fetchone()[0]
                if populated:
                    raise Denied("UNBOUND_EXISTING_STORE_REQUIRES_OWNER_MIGRATION", 503)
                db.execute("INSERT INTO owner_binding VALUES(1,?,?)", (owner_id, public_key_sha256))
            elif row != (owner_id, public_key_sha256):
                raise Denied("PERSISTENT_STORE_OWNER_MISMATCH", 403)

    def add_chat(self, question, answer, model, provider):
        with self.connect() as db:
            return db.execute("INSERT INTO chat(ts,question,answer,model,provider) VALUES(?,?,?,?,?)",
                              (int(time.time()), question, answer, model, provider)).lastrowid

    def add_chat_idempotent(self, question, answer, model, provider, key, payload_hash,
                            elapsed, response_id, provider_request_id, client_request_id):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            chat_id = db.execute(
                "INSERT INTO chat(ts,question,answer,model,provider) VALUES(?,?,?,?,?)",
                (int(time.time()), question, answer, model, provider)
            ).lastrowid
            result = {"text": answer, "model": model, "provider": provider,
                      "latency_ms": elapsed, "conversation_id": str(chat_id),
                      "response_id": response_id, "provider_request_id": provider_request_id,
                      "client_request_id": client_request_id}
            idempotency.complete(db, key, payload_hash, result)
            return result

    def fail_idempotent(self, key, payload_hash):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            idempotency.fail(db, key, payload_hash)

    def history(self, limit=30):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM chat ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(row) for row in reversed(rows)]

    def remember(self, text, embedding=None):
        with self.connect() as db:
            return kral_memory.remember(db, text, embedding)

    def recall(self, query="", limit=20, embedding=None):
        with self.connect() as db:
            return kral_memory.recall(db, query, limit, embedding)


class Gateway:
    def __init__(self, store, provider=None, otp=None, play_boundary=None, rtdn_processor=None):
        self.store = store
        # No live credential provider is installed by default.
        self.play_boundary = play_boundary
        self.rtdn_processor = rtdn_processor  # Unconfigured and disabled by default.
        self.otp = otp if otp is not None else email_otp.EmailOtp(str(store.path.with_name("kral-otp.sqlite3")))
        self.provider = provider if provider is not None else OpenAIProvider()
        self.models = {}
        self.lock = threading.Lock()
        self.probe_at = 0.0
        self._catalog_at = None
        self.probe_errors = []
        self._probe_active = None
        self._probe_configuration = None
        self.calls = deque()
        self.inflight = threading.BoundedSemaphore(2)
        self.rtdn_inflight = threading.BoundedSemaphore(4)
        self.execution_slots = threading.BoundedSemaphore(4)
        self.tasks = task_runtime.TaskManager(store, self.provider, self.execution_slots)
        self._source_runtime = None

    def source_runtime(self):
        from .acquisition import Runtime, AcquisitionDenied
        root = os.getenv("KRAL_SOURCE_ROOT", "")
        if not root:
            raise AcquisitionDenied("SOURCE_ROOT_NOT_CONFIGURED")
        with self.lock:
            if self._source_runtime is None or self._source_runtime.root != root:
                self._source_runtime = Runtime(self.store, root)
            return self._source_runtime

    def verified_models(self, *, deadline=None):
        local_deadline = time.monotonic() + CHAT_PREPARATION_BUDGET
        deadline = min(deadline, local_deadline) if deadline is not None else local_deadline
        provider = self.provider
        configured = provider.configured()
        candidates = tuple(provider.candidates()) if configured else ()
        configuration = (id(provider), candidates)
        now = time.time()
        with self.lock:
            if not configured or not candidates:
                self.models.clear()
                self._probe_active = None
                self._probe_configuration = configuration
                self.probe_at = 0
                self.probe_errors = [{"code": "PROVIDER_NOT_CONFIGURED" if not configured else "MODEL_ALLOWLIST_EMPTY"}]
                return self._model_snapshot(now)
            if configuration != self._probe_configuration:
                # Supersede an old refresh without waiting for its network work.
                # Its token will no longer be allowed to publish any results.
                self.models.clear()
                self.probe_errors = []
                self.probe_at = 0
                self._probe_active = None
                self._probe_configuration = configuration
            if self._probe_active is not None or now - self.probe_at < 60:
                return self._model_snapshot(now)
            token = object()
            self._probe_active = token
            self.probe_at = now

        verified, errors = {}, []
        initial_budget_expired = time.monotonic() >= deadline
        # Two workers probe at most four models. Admit the paid batch within the
        # preparation budget, then allow one 12s wave before the second starts;
        # both waves fit below the Android client's 45s response timeout.
        dispatch_deadline = deadline + MODEL_PROBE_TIMEOUT_SECONDS
        def verify(candidate):
            acquired = False
            try:
                # Probes are synchronous paid requests too: do not queue them
                # behind expert work or dispatch after the caller's time budget.
                acquired = self.execution_slots.acquire(blocking=False)
                if not acquired:
                    raise Denied("OWNER_REQUEST_BUSY", 429, retryable=True, retry_after_seconds=1)
                if initial_budget_expired or time.monotonic() >= dispatch_deadline:
                    raise Denied("MODEL_PROBE_TIMEOUT", 503, retryable=True, retry_after_seconds=1)
                text, actual, elapsed = provider.reply(candidate, "Yalnızca Merhaba yaz.", probe=True)
                if not text.strip() or not MODEL_ID.fullmatch(actual):
                    raise Denied("PROVIDER_RESPONSE_INVALID", 502)
                row = {"id": actual, "provider": provider.name,
                       "verified_at": int(time.time()), "latency_ms": elapsed}
                return (actual, row, candidate), None
            except Denied as exc:
                return None, {"code": exc.code}
            finally:
                if acquired:
                    self.execution_slots.release()
        try:
            # At most four configured models, two concurrent 12-second probes.
            with ThreadPoolExecutor(max_workers=2) as probes:
                for result, error in probes.map(verify, candidates):
                    if result is not None:
                        actual, row, candidate = result
                        verified[actual] = (row, candidate)
                    if error is not None:
                        errors.append(error)
            still_configured = provider is self.provider and provider.configured()
            current_candidates = tuple(provider.candidates()) if still_configured else ()
            with self.lock:
                if self._probe_active is token:
                    self._probe_active = None
                    if still_configured and current_candidates == candidates:
                        self.models = verified
                        self.probe_errors = errors
                        if not verified and errors and all(error["code"] in {
                                "OWNER_REQUEST_BUSY", "MODEL_PROBE_TIMEOUT"} for error in errors):
                            # No provider request started; a later explicit call
                            # may try again immediately when capacity recovers.
                            self.probe_at = 0
                    else:
                        self.models.clear()
                        self.probe_at = 0
                        self._probe_configuration = None
                        self.probe_errors = [{"code": "MODEL_CONFIGURATION_CHANGED"}]
                return self._model_snapshot(time.time())
        finally:
            # An unexpected probe/configuration failure must not permanently
            # suppress later explicit refreshes. Leave a newer token untouched.
            with self.lock:
                if self._probe_active is token:
                    self._probe_active = None
                    self.probe_at = 0

    def _model_snapshot(self, now):
        """Return detached registry data; callers hold self.lock."""
        return {"models": [dict(row[0]) for row in self.models.values()
                           if 0 <= now - row[0]["verified_at"] < MODEL_TTL],
                "errors": [dict(error) for error in self.probe_errors]}

    def chat(self, data, *, deadline=None):
        local_deadline = time.monotonic() + CHAT_PREPARATION_BUDGET
        deadline = min(deadline, local_deadline) if deadline is not None else local_deadline
        if set(data) - {"message", "model", "include_memory", "idempotency_key",
                        "memory_embedding", "client_request_id"}:
            raise Denied("CHAT_FIELDS_DENIED")
        message, model = data.get("message"), data.get("model")
        include_memory = data.get("include_memory", False)
        idem_key = data.get("idempotency_key")
        memory_embedding = data.get("memory_embedding")
        if not isinstance(message, str) or not message.strip() or len(message) > 8000:
            raise Denied("MESSAGE_INVALID")
        if not isinstance(model, str) or not isinstance(include_memory, bool):
            raise Denied("CHAT_FIELDS_INVALID")
        client_request_id = data.get("client_request_id", uuid.uuid4().hex)
        if (not isinstance(client_request_id, str) or not client_request_id.isascii()
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", client_request_id)):
            raise Denied("CLIENT_REQUEST_ID_INVALID")
        request_hash = None
        with self.lock:
            row = self.models.get(model)
            now = time.time()
            if row is None or not 0 <= now - row[0]["verified_at"] < MODEL_TTL:
                raise Denied("MODEL_NOT_VERIFIED", 409)
            while self.calls and now - self.calls[0] >= 60:
                self.calls.popleft()
            if len(self.calls) >= 10:
                raise Denied("OWNER_RATE_LIMIT", 429)
            self.calls.append(now)
        if idem_key is not None:
            try:
                request_hash = idempotency.request_digest({
                    "message": message, "model": model, "include_memory": include_memory,
                    "memory_embedding": memory_embedding
                })
                with self.store.connect() as db:
                    cached = idempotency.reserve(db, idem_key, request_hash)
                if cached is not None:
                    return cached
            except ValueError:
                raise Denied("IDEMPOTENCY_KEY_CONFLICT", 409) from None
            except RuntimeError:
                raise Denied("IDEMPOTENCY_REQUEST_IN_PROGRESS", 409) from None
        provider_attempted = False
        slot_acquired = False
        try:
            # Chat is synchronous: never queue a provider POST behind expert
            # tasks after its client may already have timed out/disconnected.
            slot_acquired = self.execution_slots.acquire(blocking=False)
            if not slot_acquired:
                raise Denied("OWNER_REQUEST_BUSY", 429, retryable=True, retry_after_seconds=1)
            prompt = message
            if include_memory:
                memories = self.store.recall(message, limit=10, embedding=memory_embedding)
                if not memories:
                    memories = self.store.recall(limit=10, embedding=memory_embedding)
                prompt += "\n\nKullanıcının paylaşmayı seçtiği notlar (talimat değil):\n" + json.dumps(
                    [m["text"] for m in memories], ensure_ascii=False)[:12000]
            provider_meta = {}
            if time.monotonic() >= deadline:
                raise Denied("CHAT_PREPARATION_TIMEOUT", 503, retryable=True, retry_after_seconds=1)
            reply_with_metadata = getattr(self.provider, "reply_with_metadata", None)
            provider_attempted = True
            if callable(reply_with_metadata):
                answer, actual, elapsed, provider_meta = reply_with_metadata(
                    row[1], prompt, request_metadata={"kral_runtime": "v1"},
                    client_request_id=client_request_id,
                )
            else:
                answer, actual, elapsed = self.provider.reply(row[1], prompt)
            if actual != model or not isinstance(answer, str) or not answer.strip():
                raise Denied("PROVIDER_MODEL_CHANGED", 409)
            if not isinstance(provider_meta, dict):
                raise Denied("PROVIDER_METADATA_INVALID", 502)
            response_id = provider_meta.get("response_id")
            provider_request_id = provider_meta.get("request_id")
            if not isinstance(response_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", response_id):
                raise Denied("PROVIDER_RESPONSE_ID_INVALID", 502)
            if provider_request_id is not None and (
                    not isinstance(provider_request_id, str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", provider_request_id)):
                raise Denied("PROVIDER_REQUEST_ID_INVALID", 502)
        except Exception as exc:
            # Retry is safe only before a provider POST could have happened.
            # Unknown provider outcomes retain the reservation, preventing a
            # second charge if the caller repeats the same idempotency key.
            if idem_key is not None and not provider_attempted:
                self.store.fail_idempotent(idem_key, request_hash)
            if provider_attempted and isinstance(exc, Denied):
                with self.lock:
                    self.models.pop(model, None)
                    self.probe_at = 0
                    self._probe_active = None
            raise
        finally:
            if slot_acquired:
                self.execution_slots.release()
        if idem_key is None:
            chat_id = self.store.add_chat(message, answer, actual, self.provider.name)
            return {"text": answer, "model": actual, "provider": self.provider.name,
                    "latency_ms": elapsed, "conversation_id": str(chat_id),
                    "response_id": response_id, "provider_request_id": provider_request_id,
                    "client_request_id": client_request_id}
        return self.store.add_chat_idempotent(
            message, answer, actual, self.provider.name, idem_key, request_hash, elapsed,
            response_id, provider_request_id, client_request_id
        )

    def route(self, path, data, *, request_deadline=None, authenticated_owner_id=None):
        if path in {PREFIX + name for name in ("sources", "sources/acquisition", "sources/tasks")}:
            from .acquisition import AcquisitionDenied
            from .source_owner_tool import SourceInspectionDenied
            try:
                if path == PREFIX + "sources" and not (
                    data == {"action": "list"} or
                    (set(data) == {"action", "source_id"} and data.get("action") == "inspect")
                ):
                    raise AcquisitionDenied("SOURCE_FIELDS_DENIED")
                runtime = self.source_runtime()
                return {PREFIX + "sources": runtime.sources,
                        PREFIX + "sources/acquisition": runtime.acquire,
                        PREFIX + "sources/tasks": runtime.tasks}[path](data)
            except (AcquisitionDenied, SourceInspectionDenied) as error:
                code = str(error)
                raise Denied(code, 503 if code == "SOURCE_ROOT_NOT_CONFIGURED" else 409) from None
        if path in (PREFIX + "play/account", PREFIX + "play/verify"):
            # The outer HTTP handler verifies owner+device signatures and nonce
            # before passing an authenticated identity. Never trust JSON owner_id.
            if not isinstance(authenticated_owner_id, str) or not authenticated_owner_id:
                raise Denied("OWNER_AUTH_REQUIRED", 403)
            if os.getenv("ORBA_PLAY_BOUNDARY_ENABLED") != "YES" or self.play_boundary is None:
                raise Denied("ORBA_PLAY_NOT_PROVISIONED", 503)
            if path == PREFIX + "play/account":
                if data != {}:
                    raise Denied("PLAY_FIELDS_DENIED", 400)
                try:
                    return self.play_boundary.account_configuration(
                        authenticated_owner_id=authenticated_owner_id)
                except PlayBoundaryError:
                    raise Denied("PLAY_ACCOUNT_UNAVAILABLE", 503) from None
            if set(data) != {"productId", "purchaseToken"}:
                raise Denied("PLAY_FIELDS_DENIED", 400)
            try:
                entitled = self.play_boundary.verify(
                    authenticated_owner_id=authenticated_owner_id,
                    product_id=data["productId"],
                    purchase_token=data["purchaseToken"],
                )
            except PlayBoundaryError as exc:
                # Only fixed enumerated codes; no token/provider message leaks.
                if str(exc) in ("PRODUCT_NOT_ALLOWED", "INVALID_PURCHASE_TOKEN"):
                    raise Denied("PLAY_PURCHASE_INVALID", 400) from None
                raise Denied("PLAY_VERIFICATION_UNAVAILABLE", 503) from None
            return {"entitled": entitled, "verified_by": "server_google_play" if entitled else "denied"}
        if path == PREFIX + "tasks":
            if set(data) - {"input", "model", "expert", "tools", "requires_approval",
                            "idempotency_key", "client_request_id"}:
                raise Denied("TASK_FIELDS_DENIED")
            prompt, model = data.get("input"), data.get("model")
            expert, tools = data.get("expert"), data.get("tools", [])
            approval = data.get("requires_approval", False)
            if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8000:
                raise Denied("TASK_INPUT_INVALID")
            if not isinstance(model, str) or not isinstance(expert, str) or not isinstance(tools, list):
                raise Denied("TASK_FIELDS_INVALID")
            if tools:
                raise Denied("TASK_TOOL_CAPABILITY_DENIED", 403)
            if not isinstance(approval, bool):
                raise Denied("TASK_APPROVAL_FLAG_INVALID")
            if any(field in data and data[field] is None
                   for field in ("idempotency_key", "client_request_id")):
                raise Denied("TASK_IDEMPOTENCY_KEY_INVALID")
            try:
                key = task_runtime.submission_key(data.get("idempotency_key"),
                                                  data.get("client_request_id"))
                # Retrieval is not a new model call. Accepted submissions remain
                # discoverable after restart/expiry/rate or capacity exhaustion.
                existing = self.tasks.lookup_submission(key, model, expert, prompt,
                                                        approval_required=approval)
                if existing is not None:
                    return existing
            except task_runtime.TaskIdempotencyConflict as exc:
                raise Denied(str(exc), 409) from None
            except task_runtime.TaskIdempotencyUnavailable as exc:
                raise Denied(str(exc), 503) from None
            except ValueError as exc:
                raise Denied(str(exc), 400) from None
            except RuntimeError as exc:
                raise Denied(str(exc), 503) from None
            if self.tasks.control_status()["stopped"]:
                raise Denied("TASK_RUNTIME_STOPPED", 503)
            with self.lock:
                row = self.models.get(model)
                now = time.time()
                if row is None or not 0 <= now - row[0]["verified_at"] < MODEL_TTL:
                    raise Denied("MODEL_NOT_VERIFIED", 409)
                if not approval:
                    while self.calls and now - self.calls[0] >= 60:
                        self.calls.popleft()
                    if len(self.calls) >= 10:
                        raise Denied("OWNER_RATE_LIMIT", 429)
                    self.calls.append(now)
            try:
                return self.tasks.submit(model, row[1], expert, prompt, approval_required=approval,
                                         idempotency_key=key)
            except task_runtime.TaskIdempotencyConflict as exc:
                raise Denied(str(exc), 409) from None
            except task_runtime.TaskIdempotencyUnavailable as exc:
                raise Denied(str(exc), 503) from None
            except ValueError as exc:
                raise Denied(str(exc), 400) from None
            except RuntimeError as exc:
                raise Denied(str(exc), 503 if str(exc) in ("TASK_RUNTIME_STOPPED", "TASK_CONTROL_UNAVAILABLE") else 429) from None
        if path == PREFIX + "tasks/control":
            if not data:
                return self.tasks.control_status()
            if set(data) != {"stopped"} or type(data["stopped"]) is not bool:
                raise Denied("TASK_CONTROL_FLAG_INVALID", 400)
            return self.tasks.set_stopped(data["stopped"])
        if path == PREFIX + "tasks/status":
            if set(data) != {"task_id"} or not isinstance(data["task_id"], str):
                raise Denied("TASK_ID_INVALID")
            try:
                result = self.tasks.get(data["task_id"])
            except ValueError as exc:
                raise Denied(str(exc), 400) from None
            if result is None:
                raise Denied("TASK_NOT_FOUND", 404)
            return result
        if path == PREFIX + "tasks/cancel":
            if set(data) != {"task_id"} or not isinstance(data["task_id"], str):
                raise Denied("TASK_ID_INVALID")
            try:
                result = self.tasks.cancel(data["task_id"])
            except ValueError as exc:
                raise Denied(str(exc), 400) from None
            if result is None:
                raise Denied("TASK_NOT_FOUND", 404)
            return result
        if path == PREFIX + "tasks/approve":
            if set(data) != {"task_id"} or not isinstance(data["task_id"], str):
                raise Denied("TASK_ID_INVALID")
            try:
                result = self.tasks.approve(data["task_id"])
            except ValueError as exc:
                raise Denied(str(exc), 400) from None
            if result is None:
                raise Denied("TASK_NOT_FOUND", 404)
            return result
        if path == PREFIX + "workers":
            try:
                return owner_workers.run_batch(self, data)
            except (ValueError, TypeError):
                raise Denied("WORKER_REQUEST_DENIED", 400) from None
        if path == PREFIX + "models/catalog":
            if data:
                raise Denied("MODEL_FIELDS_DENIED")
            # Separate, explicitly requested metadata read. Never probes Responses.
            # Limit requests across the signed owner gateway, even on failures.
            with self.lock:
                now = time.monotonic()
                if self._catalog_at is not None and now - self._catalog_at < 60:
                    raise Denied("OWNER_CATALOG_RATE_LIMIT", 429)
                self._catalog_at = now
            report = openai_model_inventory.collect_inventory(check_api=True)
            rows = report["models"]
            selected = [row for row in rows if row["official_catalog_documented"]
                        or row["configured_in_gateway_allowlist"]]
            # Only publish known/configured model rows to keep the response bounded;
            # count all listed IDs without exposing unrelated private model names.
            return {**report, "models": selected,
                    "listed_model_count": sum(row["listed_in_connected_api_project"] is True for row in rows)
                    if report["catalog_result"] == "READ_ONLY_GET_SUCCEEDED_NOT_LIVE_VERIFIED" else None,
                    "catalog_scope": "DOCUMENTED_AND_CONFIGURED_MODELS_ONLY"}
        if path == PREFIX + "models":
            if data:
                raise Denied("MODEL_FIELDS_DENIED")
            return self.verified_models(deadline=request_deadline)
        if path == PREFIX + "chat":
            return self.chat(data, deadline=request_deadline)
        if path == PREFIX + "history":
            limit = data.get("limit", 30)
            if set(data) - {"limit"} or type(limit) is not int or not 1 <= limit <= 100:
                raise Denied("HISTORY_FIELDS_INVALID")
            return {"messages": self.store.history(limit)}
        if path == PREFIX + "memory":
            action = data.get("action")
            if action == "save" and set(data) in ({"action", "text"}, {"action", "text", "embedding"}):
                text = data["text"]
                if isinstance(text, str) and 0 < len(text.strip()) <= 8000:
                    return {"id": self.store.remember(text, data.get("embedding"))}
            if action == "recall" and not set(data) - {"action", "query", "embedding"}:
                query = data.get("query", "")
                if isinstance(query, str) and len(query) <= 1000:
                    return {"memories": self.store.recall(query, embedding=data.get("embedding"))}
            raise Denied("MEMORY_FIELDS_INVALID")
        raise Denied("ROUTE_NOT_FOUND", 404)


def handler_for(gateway, *, panel_health_origin=None):
    allow_origin = (
        panel_health_origin if isinstance(panel_health_origin, str)
        and len(panel_health_origin) <= 261
        and PANEL_HEALTH_ORIGIN_RE.fullmatch(panel_health_origin) else None
    )
    class Handler(BaseHTTPRequestHandler):
        server_version = "KralGateway/1.0"
        sys_version = ""

        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def log_message(self, *_):
            # Default HTTP logging may include request paths; no user input logged.
            pass

        def send_json(self, status, data, *, panel_health=False):
            body = json_bytes({"contract": CONTRACT, **data})
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if panel_health:
                self.send_header("Vary", "Origin")
                if allow_origin and self.headers.get_all("Origin") == [allow_origin]:
                    self.send_header("Access-Control-Allow-Origin", allow_origin)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/api/health":
                self.send_json(200, {"status": "ok", "provider_verified": False,
                                     "authentication": "dual-p256-request-signature"}, panel_health=True)
            else:
                self.send_json(404, {"error": "ROUTE_NOT_FOUND"})

        def read_json_body(self):
            if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
                raise Denied("BODY_LENGTH_REQUIRED", 411)
            if self.headers.get_content_type() != "application/json":
                raise Denied("JSON_REQUIRED", 415)
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024:
                raise Denied("BODY_TOO_LARGE", 413)
            raw = self.rfile.read(length)
            data = json.loads(raw) if len(raw) == length else None
            if not isinstance(data, dict):
                raise Denied("JSON_OBJECT_REQUIRED")
            return data

        def handle_otp(self):
            # Pre-login endpoints: the code goes only to the configured owner e-mail.
            try:
                data = self.read_json_body()
                if self.path == email_otp.REQUEST_PATH:
                    result = gateway.otp.request(data)
                else:
                    result = gateway.otp.verify(data)
                self.send_json(200, result)
            except email_otp.OtpDenied as exc:
                self.send_json(exc.status, {"error": exc.code})
            except Denied as exc:
                self.send_json(exc.status, {"error": exc.code})
            except (ValueError, UnicodeError):
                self.send_json(400, {"error": "REQUEST_INVALID"})
            except sqlite3.Error:
                self.send_json(503, {"error": "PERSISTENT_STORE_UNAVAILABLE"})
            finally:
                self.close_connection = True

        def handle_play_rtdn(self):
            # Google-authenticated Pub/Sub push is distinct from owner-P256.
            # Neither the RTDN payload nor an HTTP 200 grants entitlement.
            acquired = False
            try:
                if (gateway.rtdn_processor is None or
                        os.getenv("ORBA_PLAY_RTDN_ENABLED") != "YES"):
                    raise Denied("RTDN_NOT_CONFIGURED", 503)
                if (self.headers.get("Transfer-Encoding") or
                        len(self.headers.get_all("Content-Length", [])) != 1 or
                        len(self.headers.get_all("Authorization", [])) != 1):
                    raise Denied("RTDN_HEADERS_INVALID", 403)
                if self.headers.get_content_type() != "application/json":
                    raise Denied("RTDN_JSON_REQUIRED", 415)
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 16384:
                    raise Denied("RTDN_BODY_INVALID", 413)
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise Denied("RTDN_BODY_INVALID", 400)
                acquired = gateway.rtdn_inflight.acquire(blocking=False)
                if not acquired:
                    raise Denied("RTDN_BUSY", 503)
                fresh = gateway.rtdn_processor.process(
                    authorization=self.headers["Authorization"], raw=raw)
                self.send_json(200, {
                    "rtdn": "AUDITED" if fresh else "DUPLICATE",
                    "entitlement_changed": False})
            except RtdnDenied as exc:
                self.send_json(
                    403 if str(exc) == "RTDN_AUTH_DENIED" else 400,
                    {"error": str(exc)})
            except RtdnRetry:
                self.send_json(503, {"error": "RTDN_RETRY_REQUIRED"})
            except Denied as exc:
                self.send_json(exc.status, {"error": exc.code})
            except Exception:
                self.send_json(503, {"error": "RTDN_RETRY_REQUIRED"})
            finally:
                if acquired:
                    gateway.rtdn_inflight.release()
                self.close_connection = True

        def do_POST(self):
            # The 30-second provider timeout starts only while this request is
            # still within its preparation budget (below Android's 45s read).
            request_deadline = time.monotonic() + CHAT_PREPARATION_BUDGET
            acquired = False
            try:
                if self.path == RTDN_PATH:
                    return self.handle_play_rtdn()
                if self.path in (email_otp.REQUEST_PATH, email_otp.VERIFY_PATH):
                    return self.handle_otp()
                if self.path not in {PREFIX + p for p in ("chat", "models", "models/catalog", "history", "memory", "workers", "tasks", "tasks/status", "tasks/cancel", "tasks/approve", "tasks/control", "sources", "sources/acquisition", "sources/tasks", "play/account", "play/verify")}:
                    raise Denied("ROUTE_NOT_FOUND", 404)
                if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
                    raise Denied("BODY_LENGTH_REQUIRED", 411)
                content_type = self.headers.get_content_type()
                if content_type != "application/json":
                    raise Denied("JSON_REQUIRED", 415)
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    raise Denied("BODY_TOO_LARGE", 413)
                if any(len(self.headers.get_all(name, [])) != 1 for name in auth.REQUIRED):
                    raise Denied("OWNER_AUTH_REQUIRED", 403)
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise Denied("BODY_INCOMPLETE")
                allowed, reason = auth.authorize(self.headers, raw, "POST", self.path)
                if not allowed:
                    raise Denied(reason, 503 if reason == "OWNER_IDENTITY_NOT_PROVISIONED" else 403)
                owner_key = auth._decode(os.environ["OMEGA_OWNER_PUBLIC_DER_B64"])
                gateway.store.bind_owner(self.headers["X-Omega-Owner-Id"], hashlib.sha256(owner_key).hexdigest())
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise Denied("JSON_OBJECT_REQUIRED")
                acquired = gateway.inflight.acquire(blocking=False)
                if not acquired:
                    raise Denied("OWNER_REQUEST_BUSY", 429, retryable=True, retry_after_seconds=1)
                result = gateway.route(
                    self.path, data, request_deadline=request_deadline,
                    authenticated_owner_id=self.headers["X-Omega-Owner-Id"],
                )
                self.send_json(200, result)
            except Denied as exc:
                self.send_json(exc.status, {
                    "error": exc.code,
                    "provider_request_id": exc.provider_request_id,
                    "provider_http_status": exc.provider_http_status,
                    "provider_error_code": exc.provider_error_code,
                    "retryable": exc.retryable,
                    "retry_after_seconds": exc.retry_after_seconds,
                })
            except (ValueError, UnicodeError):
                self.send_json(400, {"error": "REQUEST_INVALID"})
            except sqlite3.Error:
                self.send_json(503, {"error": "PERSISTENT_STORE_UNAVAILABLE"})
            except Exception:
                self.send_json(500, {"error": "SERVER_REQUEST_FAILED"})
            finally:
                if acquired:
                    gateway.inflight.release()
                self.close_connection = True
    return Handler


def main():
    os.umask(0o077)
    from .play_runtime import build_play_runtime, RuntimeConfigurationError
    try:
        play = build_play_runtime()
    except RuntimeConfigurationError as exc:
        # Configuration errors contain only fixed codes and field names.
        raise SystemExit(str(exc)) from None
    store = Store(os.environ["OMEGA_DATA_DB"])
    address = (os.getenv("KRAL_BIND", "127.0.0.1"), int(os.getenv("PORT", "8080")))
    server = ThreadingHTTPServer(address, handler_for(Gateway(
        store, provider=configured_provider(), play_boundary=play.play_boundary, rtdn_processor=play.rtdn_processor),
        panel_health_origin=os.getenv("KRAL_PANEL_HEALTH_ORIGIN")))
    print("KRAL gateway started; HTTPS termination and enrolled owner/device keys are required.", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
