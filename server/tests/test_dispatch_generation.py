"""Real SQLite dispatch admissions; no upstream calls."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from server import task_stop


class Store:
    def __init__(self, path):
        self.path = path

    def connect(self):
        return sqlite3.connect(self.path, timeout=3)


class DispatchGenerationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / 'dispatch.sqlite3')
        with closing(self.store.connect()) as db, db:
            db.execute('CREATE TABLE owner_tasks (status TEXT, cancel_requested INTEGER, '
                       'error_code TEXT, result TEXT, result_sha256 TEXT, updated_at INTEGER)')
            task_stop.initialize(db)

    def mutate(self, operation, *args):
        with closing(self.store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            return operation(db, *args)

    def test_capture_and_admit_same_generation(self):
        generation = task_stop.admit_dispatch(self.store)
        self.assertEqual(generation, 0)
        self.assertEqual(task_stop.admit_dispatch(self.store, generation), 0)

    def test_stop_blocks_new_and_waiting_dispatch(self):
        generation = task_stop.admit_dispatch(self.store)
        self.mutate(task_stop.stop)
        for expected in (None, generation):
            with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_EMERGENCY_STOP$'):
                task_stop.admit_dispatch(self.store, expected)

    def test_resume_does_not_admit_stale_request(self):
        generation = task_stop.admit_dispatch(self.store)
        stopped = self.mutate(task_stop.stop)
        self.mutate(task_stop.resume, stopped['generation'])
        with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_DISPATCH_GENERATION_CHANGED$'):
            task_stop.admit_dispatch(self.store, generation)
        self.assertEqual(task_stop.admit_dispatch(self.store), 2)

    def test_missing_state_fails_closed(self):
        with closing(self.store.connect()) as db, db:
            db.execute('DELETE FROM owner_task_control')
        with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_UNAVAILABLE$'):
            task_stop.admit_dispatch(self.store)

    def test_invalid_generation_is_not_equal_to_zero(self):
        with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_DISPATCH_GENERATION_CHANGED$'):
            task_stop.admit_dispatch(self.store, False)
