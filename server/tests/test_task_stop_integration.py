"""Integration coverage for durable task-stop admissions; synthetic provider only."""
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

from server import task_stop
from server.task_runtime import TaskManager


class Store:
    def __init__(self, path):
        self.path = path

    def connect(self):
        return sqlite3.connect(self.path, timeout=3)


class Provider:
    def __init__(self):
        self.calls = 0
        self.started = threading.Event()
        self.release = threading.Event()

    def reply(self, model, prompt):
        self.calls += 1
        self.started.set()
        self.release.wait(5)
        return 'synthetic result', model, 1


class StopIntegrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / 'tasks.sqlite3')
        self.provider = Provider()
        self.slots = threading.BoundedSemaphore(1)
        self.manager = TaskManager(self.store, self.provider, self.slots)
        self.addCleanup(self.manager.close)
        self.addCleanup(self.provider.release.set)

    def control(self, operation, *args):
        with closing(self.store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            return operation(db, *args)

    def submit(self, prompt='new task', **kwargs):
        return self.manager.submit('fixture', 'fixture', 'test-engineer', prompt, **kwargs)

    def test_stopped_submission_and_idempotency(self):
        key = 'a' * 32
        accepted = self.submit('approval', approval_required=True, idempotency_key=key)
        self.control(task_stop.stop)
        replay = self.submit('approval', approval_required=True, idempotency_key=key)
        self.assertEqual(replay['task_id'], accepted['task_id'])
        self.assertEqual(replay['status'], 'cancelled')
        with self.assertRaisesRegex(task_stop.TaskControlError, 'TASK_EMERGENCY_STOP'):
            self.submit('blocked', approval_required=True)
        self.assertEqual(self.provider.calls, 0)

    def test_waiting_task_never_dispatches_after_stop_and_resume(self):
        self.slots.acquire()
        try:
            accepted = self.submit()
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                if self.manager.get(accepted['task_id'])['status'] == 'running':
                    break
                time.sleep(0.01)
            self.assertEqual(self.manager.get(accepted['task_id'])['status'], 'running')
            stopped = self.control(task_stop.stop)
            self.control(task_stop.resume, stopped['generation'])
        finally:
            self.slots.release()
        self.manager.close()
        self.assertEqual(self.provider.calls, 0)
        self.assertEqual(self.manager.get(accepted['task_id'])['status'], 'cancelled')

    def test_already_admitted_call_result_discarded(self):
        accepted = self.submit()
        self.assertTrue(self.provider.started.wait(3))
        stopped = self.control(task_stop.stop)
        self.control(task_stop.resume, stopped['generation'])
        self.provider.release.set()
        self.manager.close()
        outcome = self.manager.get(accepted['task_id'])
        self.assertEqual(outcome['status'], 'cancelled')
        self.assertEqual(outcome['error'], 'TASK_EMERGENCY_STOP')
        self.assertIsNone(outcome['result'])
        self.assertEqual(self.provider.calls, 1)

    def test_restart_preserves_stop_without_replay(self):
        stopped = self.control(task_stop.stop)
        self.manager.close()
        reopened = TaskManager(self.store, self.provider)
        try:
            with self.assertRaisesRegex(task_stop.TaskControlError, 'TASK_EMERGENCY_STOP'):
                reopened.submit('fixture', 'fixture', 'test-engineer', 'blocked')
            self.control(task_stop.resume, stopped['generation'])
            accepted = reopened.submit('fixture', 'fixture', 'test-engineer', 'new approval',
                                       approval_required=True)
            self.assertEqual(accepted['status'], 'awaiting_approval')
            self.assertEqual(self.provider.calls, 0)
        finally:
            reopened.close()


if __name__ == '__main__':
    unittest.main()
