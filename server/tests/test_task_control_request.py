"""Task control command contract, real temporary SQLite and no provider calls."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from server import task_stop


class Store:
    def __init__(self, path):
        self.path = path
        self.opens = 0

    def connect(self):
        self.opens += 1
        return sqlite3.connect(self.path)


class TaskControlRequestTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / 'tasks.sqlite3')
        with closing(self.store.connect()) as db, db:
            db.execute('CREATE TABLE owner_tasks (task_id TEXT PRIMARY KEY, status TEXT, '
                       'updated_at INTEGER, cancel_requested INTEGER, error_code TEXT, '
                       'result TEXT, result_sha256 TEXT)')
            task_stop.initialize(db)
            db.execute("INSERT INTO owner_tasks VALUES('waiting','queued',0,0,NULL,NULL,NULL)")

    def command(self, action, data, owner='owner-fixture', expected='owner-fixture'):
        return task_stop.control_request(self.store, action, data,
                                         authenticated_owner_id=owner, expected_owner_id=expected)

    def test_status_stop_resume(self):
        self.assertEqual(self.command('status', {}),
                         {'scope': 'gateway_dispatch_admission', 'stopped': False, 'generation': 0})
        stopped = self.command('stop', {})
        self.assertTrue(stopped['stopped'])
        self.assertEqual(self.command('status', {}), stopped)
        self.assertEqual(self.command('resume', {'expected_generation': 1}),
                         {'scope': 'gateway_dispatch_admission', 'stopped': False, 'generation': 2})
        with closing(self.store.connect()) as db:
            self.assertEqual(db.execute('SELECT status FROM owner_tasks').fetchone()[0], 'cancelled')

    def test_unauthenticated_wrong_or_unconfigured_owner_never_opens_db(self):
        before = self.store.opens
        for owner, expected in ((None, 'owner-fixture'), ('other', 'owner-fixture'), ('', ''), ('owner-fixture', None)):
            with self.subTest(owner=owner, expected=expected):
                with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_AUTH_REQUIRED$'):
                    self.command('stop', {}, owner, expected)
        self.assertEqual(self.store.opens, before)
        self.assertFalse(self.command('status', {})['stopped'])

    def test_payload_cannot_supply_identity_or_extra_fields(self):
        for action, data in (('status', {'owner_id': 'owner-fixture'}), ('stop', {'force': True}),
                             ('resume', {'expected_generation': 0, 'force': True}), ('stop', [])):
            with self.subTest(action=action, data=data):
                with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_FIELDS_DENIED$'):
                    self.command(action, data)
        self.assertFalse(self.command('status', {})['stopped'])

    def test_invalid_generation(self):
        self.command('stop', {})
        for data in ({}, {'expected_generation': True}, {'expected_generation': -1}, {'expected_generation': '1'}):
            with self.subTest(data=data):
                with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_FIELDS_DENIED$'):
                    self.command('resume', data)
        self.assertTrue(self.command('status', {})['stopped'])

    def test_stale_resume_cannot_clear_new_stop(self):
        first = self.command('stop', {})
        second = self.command('stop', {})
        with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_GENERATION_CONFLICT$'):
            self.command('resume', {'expected_generation': first['generation']})
        self.assertEqual(self.command('status', {}), second)

    def test_unknown_action_rejected(self):
        with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_FIELDS_DENIED$'):
            self.command('execute', {})

    def test_storage_failure_rolls_back_stop(self):
        with closing(self.store.connect()) as db, db:
            db.execute('DROP TABLE owner_tasks')
        with self.assertRaisesRegex(task_stop.TaskControlError, '^TASK_CONTROL_UNAVAILABLE$'):
            self.command('stop', {})
        self.assertEqual(self.command('status', {})['generation'], 0)

    def test_status_never_mutates_generation(self):
        self.command('stop', {})
        self.assertEqual(self.command('status', {})['generation'], 1)
        self.assertEqual(self.command('status', {})['generation'], 1)
