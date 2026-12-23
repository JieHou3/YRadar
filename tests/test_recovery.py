"""Integration tests for a locked database and recovery across process exits."""
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import database
from demo import DEMO_VEHICLES
import monitor

ROOT = Path(__file__).resolve().parents[1]


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.path = str(Path(temp.name)/'recovery.db')
        redirect = patch.object(database,'DB_PATH',self.path)
        redirect.start()
        self.addCleanup(redirect.stop)
        database.init_db()

    def test_writer_lock_then_same_run_retry(self):
        car = dict(DEMO_VEHICLES[0])
        connect = sqlite3.connect
        with closing(connect(self.path)) as blocker:
            blocker.execute('BEGIN IMMEDIATE')
            with patch.object(database.sqlite3,'connect',lambda path:connect(path,timeout=0)):
                with self.assertRaisesRegex(sqlite3.OperationalError,'locked'):
                    database.is_new_or_price_dropped(car, True, run_id='blocked')
            blocker.rollback()
            for table in ('vehicles','observations','listing_versions','notification_outbox'):
                self.assertEqual(blocker.execute(f'SELECT count(*) FROM {table}').fetchone()[0],0)
        for _ in range(2):
            database.is_new_or_price_dropped(car, True, run_id='blocked')
        self.assertEqual(len(database.get_pending_alerts()),1)

    def test_exit_after_commit_then_delivery_retry(self):
        child = """
import os
import sys
import database
from demo import DEMO_VEHICLES
database.DB_PATH = sys.argv[1]
database.is_new_or_price_dropped(dict(DEMO_VEHICLES[0]), True, run_id='committed')
os._exit(17)
"""
        result = subprocess.run([sys.executable,'-B','-c',child,self.path], cwd=ROOT, timeout=30)
        self.assertEqual(result.returncode,17)
        database.init_db()
        saved, = database.get_pending_alerts()
        self.assertEqual(saved['attempt_count'],0)
        database.is_new_or_price_dropped(dict(DEMO_VEHICLES[0]), True, run_id='committed')
        with patch.object(monitor,'send_notification',side_effect=[False,True]) as send:
            self.assertEqual(monitor.flush_pending_alerts(),0)
            pending, = database.get_pending_alerts()
            self.assertEqual(pending['event_key'],saved['event_key'])
            self.assertEqual(pending['attempt_count'],1)
            self.assertEqual(monitor.flush_pending_alerts(),1)
            self.assertEqual(monitor.flush_pending_alerts(),0)
            self.assertEqual(send.call_count,2)
            self.assertEqual(send.call_args_list[0],send.call_args_list[1])
        self.assertEqual(database.get_pending_alerts(),[])
