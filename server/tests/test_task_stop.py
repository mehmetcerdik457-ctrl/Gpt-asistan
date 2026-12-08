"""Real SQLite stop-state tests; no external provider calls."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from server import task_stop


class PersistentTaskStopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'tasks.sqlite3'
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE owner_tasks (task_id TEXT PRIMARY KEY, status TEXT, '
                       'updated_at INTEGER, cancel_requested INTEGER, error_code TEXT, '
                       'result TEXT, result_sha256 TEXT)')
            task_stop.initialize(db)
            for state in ('queued', 'running', 'awaiting_approval', 'completed'):
                db.execute('INSERT INTO owner_tasks VALUES(?,?,0,0,NULL,?,?)',
                           (state, state, 'answer' if state == 'completed' else None,
                            'digest' if state == 'completed' else None))

    def read_status(self):
        with closing(sqlite3.connect(self.path)) as db:
            return task_stop.status(db)

    def stop(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            return task_stop.stop(db)

    def resume(self, generation):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            return task_stop.resume(db, generation)

    def test_default_running_for_legacy_store(self):
        self.assertEqual(self.read_status(), {'stopped': False, 'generation': 0})

    def test_stop_persists_across_connection_and_initialization(self):
        self.assertEqual(self.stop(), {'stopped': True, 'generation': 1})
        with closing(sqlite3.connect(self.path)) as db, db:
            task_stop.initialize(db)
            self.assertEqual(task_stop.status(db), {'stopped': True, 'generation': 1})

    def test_stop_cancels_active_tasks_but_preserves_completed(self):
        self.stop()
        with closing(sqlite3.connect(self.path)) as db:
            rows = {r[0]: r[1:] for r in db.execute('SELECT task_id,status,cancel_requested,error_code,result FROM owner_tasks')}
        for state in ('queued', 'running', 'awaiting_approval'):
            self.assertEqual(rows[state], ('cancelled', 1, 'TASK_EMERGENCY_STOP', None))
        self.assertEqual(rows['completed'], ('completed', 0, None, 'answer'))

    def test_stopped_gate_rejects_dispatch(self):
        self.stop()
        with closing(sqlite3.connect(self.path)) as db:
            with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_EMERGENCY_STOP$'):
                task_stop.require_running(db)

    def test_repeated_stop_invalidates_old_resume(self):
        first = self.stop()
        second = self.stop()
        self.assertGreater(second['generation'], first['generation'])
        with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_GENERATION_CONFLICT$'):
            self.resume(first['generation'])
        self.assertTrue(self.read_status()['stopped'])

    def test_resume_does_not_requeue_or_replay(self):
        stopped = self.stop()
        self.assertEqual(self.resume(stopped['generation']), {'stopped': False, 'generation': 2})
        with closing(sqlite3.connect(self.path)) as db:
            task_stop.require_running(db)
            self.assertEqual(db.execute("SELECT count(*) FROM owner_tasks WHERE status IN ('queued','running','awaiting_approval')").fetchone()[0], 0)

    def test_invalid_generation_rejected(self):
        self.stop()
        with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_GENERATION_CONFLICT$'):
            self.resume(True)

    def test_uninitialized_store_fails_closed(self):
        with closing(sqlite3.connect(':memory:')) as db:
            with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_UNAVAILABLE$'):
                task_stop.require_running(db)

    def test_missing_control_row_is_not_silently_recreated(self):
        self.stop()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DELETE FROM owner_task_control')
            with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_UNAVAILABLE$'):
                task_stop.initialize(db)

    def test_stop_and_cancel_are_atomic(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('BEGIN IMMEDIATE')
            task_stop.stop(db)
            db.rollback()
        self.assertEqual(self.read_status(), {'stopped': False, 'generation': 0})
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM owner_tasks WHERE status='queued'").fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
