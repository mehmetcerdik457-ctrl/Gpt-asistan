import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from server.task_runtime import TaskManager

class Store:
    def __init__(self, path): self.path = path
    def connect(self): return sqlite3.connect(self.path, timeout=3)

class Provider:
    def __init__(self):
        self.calls = 0
        self.started = threading.Event()
        self.release = threading.Event()
    def reply(self, model, prompt):
        self.calls += 1
        self.started.set()
        self.release.wait(3)
        return "fixture", model, 1

class DurableStopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "test.db")
        self.provider = Provider()
        self.manager = TaskManager(self.store, self.provider)
    def tearDown(self):
        self.provider.release.set()
        self.manager.close()
        self.tmp.cleanup()
    def submit(self, **kwargs):
        return self.manager.submit("fixture","fixture","test-engineer","test",**kwargs)
    def wait(self, ident, state):
        for _ in range(300):
            row = self.manager.get(ident)
            if row["status"] == state: return row
            time.sleep(.01)
        self.fail("state not reached: " + state)
    def require_control(self):
        self.assertTrue(hasattr(self.manager,"set_stopped"), "durable task stop missing")
    def test_stop_persists_restart_and_allows_explicit_resume(self):
        self.require_control()
        task = self.submit(approval_required=True,idempotency_key="a"*32)
        self.manager.set_stopped(True)
        self.assertEqual(self.manager.get(task["task_id"])["status"],"cancelled")
        self.assertEqual(self.submit(approval_required=True,idempotency_key="a"*32)["status"],"cancelled")
        with self.assertRaisesRegex(RuntimeError,"TASK_RUNTIME_STOPPED"): self.submit()
        self.manager.close()
        self.manager = TaskManager(self.store,self.provider)
        self.assertTrue(self.manager.control_status()["stopped"])
        with self.assertRaisesRegex(RuntimeError,"TASK_RUNTIME_STOPPED"): self.submit()
        self.manager.set_stopped(False)
        self.assertEqual(self.submit(approval_required=True)["status"],"awaiting_approval")
        self.assertEqual(self.provider.calls,0)
    def test_waiting_task_never_dispatches_after_stop_and_resume(self):
        self.require_control()
        self.manager.close()
        slots=threading.BoundedSemaphore(1)
        slots.acquire()
        self.manager=TaskManager(self.store,self.provider,slots)
        try:
            task=self.submit()
            self.wait(task["task_id"],"running")
            self.manager.set_stopped(True)
            self.manager.set_stopped(False)
            self.assertEqual(self.manager.get(task["task_id"])["status"],"cancelled")
        finally: slots.release()
        self.manager.close()
        self.assertEqual(self.provider.calls,0)
    def test_inflight_result_discarded(self):
        self.require_control()
        task=self.submit()
        self.assertTrue(self.provider.started.wait(2))
        self.manager.set_stopped(True)
        self.provider.release.set()
        self.manager.close()
        row=self.manager.get(task["task_id"])
        self.assertEqual(row["status"],"cancelled")
        self.assertIsNone(row["result"])
        self.assertEqual(self.provider.calls,1)
    def test_invalid_stop_flag_denied(self):
        self.require_control()
        with self.assertRaises(ValueError): self.manager.set_stopped("false")
        self.assertFalse(self.manager.control_status()["stopped"])
