"""Keep per-model scan history while allowing short inventory transactions."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import sqlite3
from uuid import uuid4


def init_history(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS scan_runs (
            run_id TEXT NOT NULL,
            model TEXT NOT NULL,
            started_utc TEXT NOT NULL,
            finished_utc TEXT,
            scope TEXT NOT NULL,
            status TEXT NOT NULL,
            round_status TEXT NOT NULL DEFAULT 'running',
            coverage TEXT,
            expected INTEGER,
            observed INTEGER,
            failure TEXT,
            PRIMARY KEY (run_id, model)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS scan_finished ON scan_runs(finished_utc)")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


class ScanBusy(Exception):
    """Another process is scanning this search database."""


@contextmanager
def scan_session(path, models, scope):
    # Hold the lock on a separate, empty database so inventory writes and UI
    # reads can proceed. SQLite releases the lock even after a process crash.
    with closing(sqlite3.connect(str(path) + '.scan.sqlite', timeout=0)) as guard:
        try:
            guard.execute('BEGIN IMMEDIATE')
        except sqlite3.OperationalError as error:
            if 'locked' in str(error).lower():
                raise ScanBusy from error
            raise
        run_id = uuid4().hex
        started = utc_now()
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""UPDATE scan_runs SET status='interrupted', round_status='interrupted', finished_utc=?
                          WHERE status='running'""", (started,))
            db.executemany("""INSERT INTO scan_runs (run_id, model, started_utc, scope, status)
                              VALUES (?, ?, ?, ?, 'running')""",
                           [(run_id, model, started, scope) for model in models])
        try:
            yield run_id
        finally:
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("""UPDATE scan_runs SET status='interrupted', round_status='interrupted', finished_utc=?
                              WHERE run_id=? AND status='running'""", (utc_now(), run_id))


def finish_scan(path, run_id, models, reports, success, reason):
    # Store only bounded codes. Browser exceptions may include credentials or URLs.
    failure = reason if reason in ('403', 'akamai', 'error') else 'incomplete'
    finished = utc_now()
    with closing(sqlite3.connect(path)) as db, db:
        for model in models:
            report = reports.get(model)
            model_ok = report.status != 'incomplete' if report else success
            db.execute("""UPDATE scan_runs SET finished_utc=?, status=?, round_status=?, coverage=?,
                          expected=?, observed=?, failure=? WHERE run_id=? AND model=?""",
                       (finished, 'success' if model_ok else 'failed', 'success' if success else 'failed',
                        report.status if report else 'unknown',
                        report.expected if report else None,
                        len(report.observed) if report else None,
                        None if model_ok else failure, run_id, model))
