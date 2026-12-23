import contextlib
import datetime
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import database
import demo
import monitor
import notifier


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.patch = patch.object(database, 'DB_PATH', str(Path(self.temp.name) / 'test.db'))
        self.patch.start()
        database.init_db()
        self.output = contextlib.redirect_stdout(io.StringIO())
        self.output.__enter__()

    def tearDown(self):
        self.output.__exit__(None, None, None)
        self.patch.stop()
        self.temp.cleanup()

    def fetcher(self, vehicles, success=True):
        fetcher = Mock()
        fetcher.fetch.return_value = (vehicles, success)
        fetcher.last_inventory_vins = {v['vin'] for v in vehicles}
        for name in ('detail_confirmed_present', 'detail_confirmed_sold', 'detail_verify_ambiguous', 'detail_verify_skipped'):
            setattr(fetcher, name, set())
        return fetcher

    def test_write_failure_invalidates_complete_fetch(self):
        import sqlite3
        from fetchers.coverage import ScanReport
        fetcher = self.fetcher([dict(demo.DEMO_VEHICLES[0])])
        fetcher.last_scan_report = {'my': ScanReport('used', 'complete')}
        with patch.object(monitor, 'TESLA_MODELS', ('my',)), patch.object(
                monitor, 'is_new_or_price_dropped', side_effect=sqlite3.OperationalError('disk full')):
            self.assertFalse(monitor.run_scan(fetcher))
        with contextlib.closing(sqlite3.connect(database.DB_PATH)) as db:
            self.assertEqual(db.execute('SELECT status FROM scan_runs').fetchone(), ('failed',))

    def test_incomplete_scan_does_not_delist(self):
        v = dict(demo.DEMO_VEHICLES[0])
        database.is_new_or_price_dropped(v)
        with patch.object(monitor, 'send_notification', return_value=True):
            self.assertFalse(monitor.run_scan(self.fetcher([], False)))
        self.assertEqual(len(database.get_currently_active_listings()), 1)

    def test_partial_model_does_not_advance_misses(self):
        from fetchers.coverage import ScanReport
        for car in demo.DEMO_VEHICLES:
            database.is_new_or_price_dropped(dict(car))
        fetcher = self.fetcher([])
        fetcher.last_scan_report = {'my': ScanReport('used', 'partial'),
                                    'm3': ScanReport('used', 'confirmed empty')}
        with patch.object(monitor, 'TESLA_MODELS', ('my', 'm3')), patch.object(
                monitor, 'send_notification', return_value=True):
            self.assertTrue(monitor.run_scan(fetcher))
        counts = {v['model']: v['miss_count'] for v in database.get_currently_active_listings()}
        self.assertEqual(counts, {'Model Y': 0, 'Model 3': 1})

    def test_model_failure_only_advances_verified_misses_on_complete_peer(self):
        from fetchers.coverage import ScanReport
        y, three = demo.DEMO_VEHICLES
        for car in (y, three):
            database.is_new_or_price_dropped(dict(car))
        fetcher = self.fetcher([], success=False)
        fetcher.last_scan_report = {'my': ScanReport('used', 'confirmed empty'),
                                    'm3': ScanReport('used', 'incomplete')}
        fetcher.last_fail_reason = None
        with patch.object(monitor, 'TESLA_MODELS', ('my', 'm3')), patch.object(
                monitor, 'send_notification', return_value=True) as send:
            # A complete list alone cannot resolve a missing VIN during a failed round.
            self.assertFalse(monitor.run_scan(fetcher))
            fetcher.detail_confirmed_sold = {y['vin'], three['vin']}
            fetcher.last_fail_reason = '403'
            self.assertFalse(monitor.run_scan(fetcher))
            self.assertTrue(all(row['miss_count'] == 0 for row in database.get_currently_active_listings()))
            fetcher.last_fail_reason = None
            self.assertFalse(monitor.run_scan(fetcher))
            counts = {v['model']: v['miss_count'] for v in database.get_currently_active_listings()}
            self.assertEqual(counts, {'Model Y': 1, 'Model 3': 0})
            send.assert_not_called()

    def test_disabled_model_is_never_delisted(self):
        database.is_new_or_price_dropped(dict(demo.DEMO_VEHICLES[1]))
        with patch.object(monitor, 'TESLA_MODELS', ('my',)), patch.object(monitor, 'send_notification', return_value=True):
            monitor.run_scan(self.fetcher([]))
            monitor.run_scan(self.fetcher([]))
            monitor.run_scan(self.fetcher([]))
        self.assertEqual(len(database.get_currently_active_listings()), 1)

    def test_failed_delivery_survives_then_retries(self):
        v = dict(demo.DEMO_VEHICLES[0])
        with patch.object(monitor, '_should_realtime_push', return_value=True), patch.object(monitor, 'send_notification', return_value=False):
            self.assertTrue(monitor.run_scan(self.fetcher([v])))
        self.assertEqual(len(database.get_pending_alerts()), 1)
        with patch.object(monitor, 'send_notification', return_value=True) as send:
            self.assertEqual(monitor.flush_pending_alerts(), 1)
            send.assert_called_once()
        self.assertEqual(database.get_pending_alerts(), [])

    def test_unknown_fee_not_zero(self):
        v = dict(demo.DEMO_VEHICLES[1])
        self.assertIsNone(monitor._transport_fee_int(v))
        with patch.object(monitor, 'push_tier', return_value='other'), patch.object(monitor, 'PUSH_UNKNOWN_TRANSPORT', False):
            self.assertFalse(monitor._should_realtime_push(v))
        with patch.object(monitor, 'INCLUDE_TRANSPORT_IN_SORT', True):
            self.assertGreater(monitor._price_sort_key(v), monitor._price_sort_key(demo.DEMO_VEHICLES[0]))

    def test_retry_schedule(self):
        now = datetime.datetime(2026, 1, 1, 12, 0)
        with patch.object(monitor, 'TESLA_FAIL_BACKOFF_MINS', 60):
            self.assertFalse(monitor.should_run_tesla_scan(now, now + datetime.timedelta(minutes=59), True))
            self.assertTrue(monitor.should_run_tesla_scan(now, now + datetime.timedelta(minutes=60), True))

    def test_demo_never_sends_with_configured_credentials(self):
        with patch.object(notifier, 'TELEGRAM_TOKEN', 'configured'), patch.object(notifier, 'TELEGRAM_CHAT_ID', 'configured'), patch.object(notifier.requests, 'post', side_effect=AssertionError('network in demo')) as post:
            demo.run_demo()
            post.assert_not_called()
            self.assertEqual(notifier.TELEGRAM_TOKEN, 'configured')
