"""Persistent task-dispatch stop, using the task store's SQLite transaction.

This controls gateway dispatch admissions and task cancellation. A provider call
already admitted before the stop may still run; never claim remote cancellation.
Call mutators within a BEGIN IMMEDIATE transaction on the existing task DB.
"""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path


class TaskControlError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def initialize(db):
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='owner_task_control'").fetchone()
    if not exists:
        db.execute('CREATE TABLE owner_task_control (singleton INTEGER PRIMARY KEY CHECK(singleton=1), '
                   'stopped INTEGER NOT NULL CHECK(stopped IN (0,1)), '
                   'generation INTEGER NOT NULL CHECK(generation>=0))')
        db.execute('INSERT INTO owner_task_control VALUES(1,0,0)')
    status(db)


def status(db):
    try:
        rows = db.execute('SELECT singleton,stopped,generation FROM owner_task_control').fetchall()
    except sqlite3.Error:
        raise TaskControlError('TASK_CONTROL_UNAVAILABLE') from None
    if len(rows) != 1 or rows[0][0] != 1:
        raise TaskControlError('TASK_CONTROL_UNAVAILABLE')
    _, stopped, generation = rows[0]
    if type(stopped) is not int or stopped not in (0,1) or type(generation) is not int or generation < 0:
        raise TaskControlError('TASK_CONTROL_UNAVAILABLE')
    return {'stopped': bool(stopped), 'generation': generation}


def require_running(db):
    if status(db)['stopped']:
        raise TaskControlError('TASK_EMERGENCY_STOP')


def admit_dispatch(store, expected_generation=None):
    """Serialize admission with stop/resume; reject work from an older generation.

    A call admitted before stop may still finish. This does not cancel a provider.
    """
    try:
        with closing(store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            current = status(db)
            if current['stopped']:
                raise TaskControlError('TASK_EMERGENCY_STOP')
            generation = current['generation']
            if expected_generation is not None and (
                    type(expected_generation) is not int or expected_generation != generation):
                raise TaskControlError('TASK_DISPATCH_GENERATION_CHANGED')
            return generation
    except sqlite3.Error:
        raise TaskControlError('TASK_CONTROL_UNAVAILABLE') from None


def stop(db):
    current = status(db)
    generation = current['generation'] + 1
    db.execute('UPDATE owner_task_control SET stopped=1,generation=? WHERE singleton=1', (generation,))
    db.execute("UPDATE owner_tasks SET status='cancelled', cancel_requested=1, "
               "error_code='TASK_EMERGENCY_STOP', result=NULL, result_sha256=NULL, updated_at=? "
               "WHERE status IN ('queued','running','awaiting_approval')", (int(time.time()),))
    return status(db)


def resume(db, expected_generation):
    current = status(db)
    if (type(expected_generation) is not int or not current['stopped']
            or current['generation'] != expected_generation):
        raise TaskControlError('TASK_CONTROL_GENERATION_CONFLICT')
    db.execute('UPDATE owner_task_control SET stopped=0,generation=? WHERE singleton=1',
               (expected_generation + 1,))
    return status(db)


def control_request(store, action, data, *, authenticated_owner_id, expected_owner_id):
    """Execute a dispatch control command after the HTTP signature gate.

    The identity must be supplied by the authenticated transport, never JSON.
    No provider call, task replay, or remote cancellation occurs here.
    """
    if (not isinstance(expected_owner_id, str) or not expected_owner_id
            or not isinstance(authenticated_owner_id, str)
            or authenticated_owner_id != expected_owner_id):
        raise TaskControlError('TASK_CONTROL_AUTH_REQUIRED')
    if not isinstance(data, dict) or action not in ('status', 'stop', 'resume'):
        raise TaskControlError('TASK_CONTROL_FIELDS_DENIED')
    if action == 'resume':
        if (set(data) != {'expected_generation'}
                or type(data['expected_generation']) is not int
                or data['expected_generation'] < 0):
            raise TaskControlError('TASK_CONTROL_FIELDS_DENIED')
    elif data:
        raise TaskControlError('TASK_CONTROL_FIELDS_DENIED')
    try:
        with closing(store.connect()) as db, db:
            if action == 'status':
                result = status(db)
            else:
                db.execute('BEGIN IMMEDIATE')
                result = stop(db) if action == 'stop' else resume(db, data['expected_generation'])
    except sqlite3.Error:
        raise TaskControlError('TASK_CONTROL_UNAVAILABLE') from None
    return {'scope': 'gateway_dispatch_admission', **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', required=True, help='Existing authorized task database, absolute path')
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('status')
    sub.add_parser('stop')
    sub.add_parser('resume').add_argument('--expected-generation', required=True, type=int)
    args = parser.parse_args()
    try:
        path = Path(args.db)
        if not path.is_absolute() or not path.is_file():
            raise TaskControlError('TASK_CONTROL_UNAVAILABLE')
        mode = 'ro' if args.action == 'status' else 'rw'
        with closing(sqlite3.connect(path.resolve(strict=True).as_uri() + '?mode=' + mode,
                                     uri=True, timeout=3)) as db, db:
            if args.action == 'status':
                result = status(db)
            else:
                db.execute('BEGIN IMMEDIATE')
                result = stop(db) if args.action == 'stop' else resume(db, args.expected_generation)
        print(json.dumps({'scope': 'gateway_dispatch_admission', **result}))
        return 0
    except (TaskControlError, sqlite3.Error, OSError) as exc:
        print(json.dumps({'error': exc.code if isinstance(exc, TaskControlError) else 'TASK_CONTROL_UNAVAILABLE'}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
