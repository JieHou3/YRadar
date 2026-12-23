from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import database
from fetchers.coverage import ScanReport
from inventory_history import ScanBusy, finish_scan, scan_session


class ScanHistoryTests(unittest.TestCase):
    def test_recovery_is_exclusive_and_preserves_per_model_coverage(self):
        with TemporaryDirectory(dir=Path(__file__).parent) as temp:
            path = Path(temp) / 'history.db'
            with patch.object(database, 'DB_PATH', str(path)):
                database.init_db()
                database.init_db()
            with closing(sqlite3.connect(path)) as db:
                db.execute("INSERT INTO scan_runs (run_id, model, started_utc, scope, status) "
                           "VALUES ('old','my','2026-01-01','used','running')")
                db.commit()
                models = ('my', 'm3')
                with scan_session(path, models, 'used') as run_id:
                    with self.assertRaises(ScanBusy), scan_session(path, models, 'used'):
                        self.fail('Two active scans')
                    self.assertEqual(db.execute("SELECT status FROM scan_runs WHERE run_id='old'").fetchone(),
                                     ('interrupted',))
                    report = ScanReport('used', 'partial', 82, {'A', 'B'})
                    finish_scan(path, run_id, models, {'my': report}, False, 'redact this URL')
                self.assertEqual(db.execute(
                    "SELECT model, coverage, expected, observed, failure FROM scan_runs "
                    "WHERE run_id=? ORDER BY model", (run_id,)).fetchall(),
                    [('m3', 'unknown', None, None, 'incomplete'), ('my', 'partial', 82, 2, None)])
                self.assertEqual(db.execute(
                    "SELECT model, status, round_status FROM scan_runs "
                    "WHERE run_id=? ORDER BY model", (run_id,)).fetchall(),
                    [('m3', 'failed', 'failed'), ('my', 'success', 'failed')])
                with self.assertRaises(RuntimeError), scan_session(path, models, 'used'):
                    raise RuntimeError('interrupted')
                self.assertEqual(db.execute("SELECT count(*) FROM scan_runs WHERE status='running'").fetchone()[0], 0)

    def test_versions_replay_and_atomic_failure(self):
        from demo import DEMO_VEHICLES
        with TemporaryDirectory(dir=Path(__file__).parent) as temp:
            path = Path(temp) / 'versions.db'
            with patch.object(database, 'DB_PATH', str(path)), closing(sqlite3.connect(path)) as db:
                database.init_db()
                car = dict(DEMO_VEHICLES[0], price=31900, transport_fee=None)
                for index, price in enumerate([31900, 31900, 31900, 31200, 31900, 31200]):
                    car['price'] = price
                    database.is_new_or_price_dropped(car, True, run_id=str(index))
                    database.is_new_or_price_dropped(car, True, run_id=str(index))
                self.assertEqual(db.execute("SELECT count(*) FROM observations").fetchone()[0], 6)
                self.assertEqual(db.execute("SELECT sticker_cents FROM listing_versions ORDER BY version_id")
                                 .fetchall(), [(3190000,), (3120000,), (3190000,), (3120000,)])
                self.assertEqual(len(database.get_pending_alerts()), 3)
                database.is_new_or_price_dropped(dict(car, transport_fee=0), run_id='fee')
                self.assertEqual(db.execute("SELECT transport_cents FROM listing_versions "
                                            "ORDER BY version_id DESC LIMIT 2").fetchall(), [(0,), (None,)])
                with patch.object(database, 'record_observation', side_effect=RuntimeError):
                    with self.assertRaises(RuntimeError):
                        database.is_new_or_price_dropped(dict(car, price=30000), True, run_id='crash')
                self.assertEqual(len(database.get_pending_alerts()), 3)
                self.assertEqual(db.execute("SELECT price FROM vehicles").fetchone()[0], 31200)

    def test_replaying_missing_scan_does_not_double_count(self):
        from demo import DEMO_VEHICLES
        with TemporaryDirectory(dir=Path(__file__).parent) as temp:
            path = Path(temp) / 'missing.db'
            with patch.object(database, 'DB_PATH', str(path)), closing(sqlite3.connect(path)) as db:
                database.init_db()
                car = dict(DEMO_VEHICLES[0])
                database.is_new_or_price_dropped(car, run_id='initial')
                for _ in range(2):
                    self.assertEqual(database.update_active_status(car['source'], [], run_id='one'), [])
                self.assertEqual(db.execute('SELECT miss_count FROM vehicles').fetchone()[0], 1)
                with patch.object(database, 'record_observation', side_effect=RuntimeError):
                    with self.assertRaises(RuntimeError):
                        database.update_active_status(car['source'], [], run_id='two')
                self.assertEqual(len(database.update_active_status(car['source'], [], run_id='two')), 1)
                self.assertEqual(db.execute('SELECT active FROM listing_versions ORDER BY version_id')
                                 .fetchall(), [(1,), (0,)])
