import hashlib
from contextlib import closing
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from server.owner_workers import run_batch
from server import task_stop


class FleetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / 'worker.db'
        def connect():
            return sqlite3.connect(path)
        with closing(connect()) as db, db:
            db.executescript('''PRAGMA journal_mode=WAL;
                CREATE TABLE owner_binding(singleton INTEGER, owner_id TEXT, public_key_sha256 TEXT);
                INSERT INTO owner_binding VALUES (1, 'private-owner', 'private-fingerprint');
                CREATE TABLE chat(id INTEGER, question TEXT, answer TEXT);
                INSERT INTO chat VALUES (1, 'private-question', 'private-answer');
                CREATE TABLE memory(id INTEGER, text TEXT);
                CREATE TABLE owner_tasks(task_id TEXT, status TEXT, result TEXT, result_sha256 TEXT,
                    cancel_requested INTEGER DEFAULT 0, error_code TEXT, updated_at INTEGER);
                CREATE TABLE task_submissions(key_sha256 TEXT, request_sha256 TEXT, task_id TEXT);
                CREATE TABLE idempotency_ledger(key TEXT);
            ''')
            task_stop.initialize(db)
            db.execute('INSERT INTO owner_tasks(task_id,status,result,result_sha256) VALUES (?, ?, ?, ?)', ('private-id', 'completed', 'private-result', hashlib.sha256(b'private-result').hexdigest()))
        self.gateway = SimpleNamespace(store=SimpleNamespace(connect=connect), execution_slots=threading.BoundedSemaphore(4))

    def batch(self, ids=range(1,51)):
        return run_batch(self.gateway, {'tasks':[{'id':f'W{i:02d}', 'kind':'fleet.run', 'args':{}} for i in ids], 'max_parallel':4})

    def test_fifty_roles_report_real_local_results_and_unconfigured_roles(self):
        with patch.dict('os.environ', {'OPENAI_API_KEY':'private-key'}, clear=True):
            report = self.batch()
        rows = {x['role']:x for x in report['results']}
        self.assertEqual(len(rows), 50)
        self.assertEqual(report['fleet_completed'], 6)
        self.assertEqual(report['fleet_not_configured'], 44)
        self.assertEqual(report['provider_calls'], 0)
        self.assertEqual(rows['doctor']['result']['integrity_ok'], True)
        self.assertEqual(rows['reporting']['result']['chat_count'], 1)
        self.assertEqual(rows['evidence_ledger']['result']['verified_result_hashes'], 1)
        self.assertEqual(rows['secret_hygiene']['result']['present']['OPENAI_API_KEY'], True)
        self.assertEqual(rows['repo_inventory']['status'], 'NOT_CONFIGURED')
        self.assertEqual(rows['owner_policy']['result']['binding_present'], True)
        self.assertEqual(rows['migration_check']['result']['required_tables_present'], True)
        for r in rows.values():
            if r['status'] == 'COMPLETED_LOCAL_READ':
                raw = json.dumps(r['result'], sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
                self.assertEqual(r['result_sha256'], hashlib.sha256(raw).hexdigest())
        self.assertNotIn('private-', json.dumps(report))

    def control(self, operation, *args):
        with closing(self.gateway.store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            return operation(db, *args)

    def test_stopped_batch_rejected_and_resume_allows_new_batch(self):
        state = self.control(task_stop.stop)
        with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_EMERGENCY_STOP$'):
            self.batch()
        self.control(task_stop.resume, state['generation'])
        report = self.batch()
        self.assertEqual(report['executed_tasks'], 50)
        self.assertEqual(report['control_blocked_tasks'], 0)
        self.assertEqual(report['fleet_completed'], 6)
        self.assertEqual(report['fleet_not_configured'], 44)

    def test_missing_control_row_fails_closed(self):
        with closing(self.gateway.store.connect()) as db, db:
            db.execute('DELETE FROM owner_task_control')
        with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_UNAVAILABLE$'):
            self.batch()

    def test_stop_resume_invalidates_all_fifty_waiting_jobs(self):
        ready = threading.Event()
        release = threading.Event()
        lock = threading.Lock()
        entered = 0
        outcome = {}

        class HeldSlots:
            def __enter__(self):
                nonlocal entered
                with lock:
                    entered += 1
                    if entered == 4:
                        ready.set()
                if not release.wait(5):
                    raise AssertionError('test slot release timeout')
                return self

            def __exit__(self, *_):
                pass

        self.gateway.execution_slots = HeldSlots()

        def run():
            try:
                outcome['report'] = self.batch()
            except Exception as exc:
                outcome['error'] = exc

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        try:
            self.assertTrue(ready.wait(3))
            state = self.control(task_stop.stop)
            self.control(task_stop.resume, state['generation'])
        finally:
            release.set()
            thread.join(10)
        self.assertFalse(thread.is_alive())
        self.assertNotIn('error', outcome)
        report = outcome['report']
        self.assertEqual(report['executed_tasks'], 0)
        self.assertEqual(report['control_blocked_tasks'], 50)
        self.assertEqual(len(report['results']), 50)
        self.assertEqual({r['id'] for r in report['results']}, {f'W{i:02d}' for i in range(1, 51)})
        self.assertTrue(all(r['status'] == 'BLOCKED_TASK_CONTROL' and
                            r['error'] == 'TASK_DISPATCH_GENERATION_CHANGED' and
                            'result' not in r for r in report['results']))
        self.assertEqual(report['provider_calls'], 0)

    def test_invalid_args_rejected_before_reads(self):
        with self.assertRaises(ValueError):
            run_batch(self.gateway, {'tasks':[{'id':'W29','kind':'fleet.run','args':{'path':'/etc/passwd'}}], 'max_parallel':1})

    def test_corrupt_evidence_is_not_reported_as_verified(self):
        with closing(self.gateway.store.connect()) as db, db:
            db.execute("UPDATE owner_tasks SET result_sha256='invalid'")
        row = self.batch([10])['results'][0]
        self.assertEqual(row['result']['verified_result_hashes'], 0)
        self.assertEqual(row['result']['mismatched_result_hashes'], 1)


if __name__ == '__main__':
    unittest.main()
