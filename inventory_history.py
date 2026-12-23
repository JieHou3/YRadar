"""Keep per-model scan history while allowing short inventory transactions."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import json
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


    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reconciled_scans (
            run_id TEXT NOT NULL,
            source TEXT NOT NULL,
            PRIMARY KEY (run_id, source)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS listing_versions (
            version_id INTEGER PRIMARY KEY,
            listing_key TEXT NOT NULL,
            run_id TEXT NOT NULL,
            observed_utc TEXT NOT NULL,
            sticker_cents INTEGER NOT NULL,
            transport_cents INTEGER,
            active INTEGER NOT NULL,
            details TEXT NOT NULL,
            UNIQUE(listing_key, run_id)
        )
    """)
    cursor.execute("""CREATE INDEX IF NOT EXISTS versions_by_date
                      ON listing_versions(listing_key, observed_utc)""")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS observations (
            run_id TEXT NOT NULL,
            listing_key TEXT NOT NULL,
            version_id INTEGER NOT NULL REFERENCES listing_versions(version_id),
            observed_utc TEXT NOT NULL,
            PRIMARY KEY (run_id, listing_key)
        )
    """)
    cursor.execute('CREATE INDEX IF NOT EXISTS observation_lookup ON observations(listing_key, observed_utc)')
    cursor.execute("""CREATE INDEX IF NOT EXISTS observations_by_date
                      ON observations(observed_utc)""")


def listing_key(vehicle):
    scope = 'new' if vehicle.get('inventory_kind') else 'used'
    model = vehicle.get('model_code') or {'Model Y': 'my', 'Model 3': 'm3'}.get(vehicle.get('model'))
    return f"{scope}:{model}:{vehicle['vin']}"


def cents(amount):
    if amount is None:
        return None
    return int((Decimal(str(amount)) * 100).to_integral_value())


def record_observation(cursor, run_id, vehicle, active=True):
    key = listing_key(vehicle)
    observed = utc_now()
    fields = ('year', 'model', 'trim', 'mileage', 'color_int', 'color_ext', 'wheel_inches',
              'seat_count', 'clean_status', 'hw4_status', 'hw4_source', 'hw4_reason',
              'matrix_status', 'matrix_source', 'matrix_reason', 'transport_fee_status',
              'transport_fee_source', 'inventory_kind')
    details = json.dumps({field: vehicle.get(field) for field in fields}, sort_keys=True)
    values = (cents(vehicle['price']), cents(vehicle.get('transport_fee')), int(active), details)
    prior = cursor.execute("""SELECT version_id, sticker_cents, transport_cents, active, details
                              FROM listing_versions WHERE listing_key=?
                              ORDER BY version_id DESC LIMIT 1""", (key,)).fetchone()
    if prior and tuple(prior[1:]) == values:
        version_id = prior[0]
    else:
        cursor.execute("""INSERT INTO listing_versions
                          (listing_key, run_id, observed_utc, sticker_cents, transport_cents, active, details)
                          VALUES (?, ?, ?, ?, ?, ?, ?)""", (key, run_id, observed, *values))
        version_id = cursor.lastrowid
    cursor.execute("""INSERT INTO observations (run_id, listing_key, version_id, observed_utc)
                      VALUES (?, ?, ?, ?)""", (run_id, key, version_id, observed))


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
