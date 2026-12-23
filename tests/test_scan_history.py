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
