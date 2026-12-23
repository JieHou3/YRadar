import sqlite3
import unittest
from datetime import timedelta
from unittest.mock import patch

import deal_analyzer as deals
import inventory_history as history
from tools.build_demo import AS_OF, build_demo, timestamp


class DealTests(unittest.TestCase):
    def setUp(self):
        self.target = dict(listing_id='self', inventory_type='used', model='Model Y', year=2024,
                           trim_group='Long Range', drive='AWD', history='clean', mileage_mi=32100,
                           sticker_cents=3120000, last_seen_utc=timestamp(0))

    def peers(self, n):
        return [dict(self.target, listing_id=str(i), sticker_cents=3100000 + i * 10000)
                for i in range(n)]

    def analyze(self, rows, **updates):
        groups = deals.observation_groups(rows, AS_OF)
        return deals.analyze_listing(dict(self.target, **updates), groups, AS_OF, 'Test')

    def test_boundaries(self):
        self.assertNotIn('median_cents', self.analyze(self.peers(9)))
        ten = self.analyze(self.peers(10))
        self.assertEqual((ten['q25_cents'], ten['median_cents'], ten['q75_cents']),
                         (3122500, 3145000, 3167500))
        self.assertNotIn('percent_cheaper', self.analyze(self.peers(29)))
        self.assertEqual(self.analyze(self.peers(30))['percent_cheaper'], 6.7)
        self.assertEqual(self.analyze(self.peers(30), drive=None)['reason'], 'missing_evidence')

    def test_history(self):
        rows = self.peers(10)
        expected = self.analyze(rows)
        rows += [self.target, rows[0]] * 100
        rows += [dict(rows[0], sticker_cents=100, last_seen_utc=timestamp(-1))]
        rows += [dict(self.target, listing_id=str(i + 50), **fields) for i, fields in enumerate([
            dict(mileage_mi=42101), dict(inventory_type='new'), dict(history='unknown'),
            dict(history='repaired'), dict(last_seen_utc=timestamp(31)), dict(drive='RWD'),
            dict(trim_group='Performance'), dict(year=2023), dict(model='Model 3')])]
        self.assertEqual(expected, self.analyze(rows, transport_cents=None))
        self.assertEqual(expected, self.analyze(rows, transport_cents=0))
        rows[0] = dict(rows[0], last_seen_utc=timestamp(30), mileage_mi=42100)
        self.assertEqual(self.analyze(rows[:10]), expected)
        self.assertEqual(self.analyze(rows[:10] + [dict(rows[0], history='repaired',
                                                       last_seen_utc=timestamp(2))])['sample_size'], 9)

    def test_different_cutoff(self):
        with self.assertRaises(ValueError):
            deals.analyze_listing(self.target, deals.observation_groups([], AS_OF),
                                  AS_OF - timedelta(days=1), 'Test')

    def test_sample(self):
        demo = build_demo()
        result = demo['listings'][0]['analysis']
        self.assertEqual((result['sample_size'], result['delta_cents'], result['delta_pct']),
                         (18, 160000, 4.9))
        self.assertTrue(all(v['analysis'] is None for v in demo['listings']
                            if v['inventory_type'] != 'used'))

    def test_previous_completed_scans(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        history.init_history(db.cursor())
        car = dict(model='Model Y', year=2024, price=32800, trim='Long Range All-Wheel Drive',
                   clean_status='clean', vin='self', mileage=32100)
        for i, (status, coverage, days) in enumerate([
            ('success', 'budget-limited', 2), ('failed', 'complete', 1),
            ('success', 'partial', 1), ('success', 'complete', -1)
        ]):
            seen = (AS_OF - timedelta(days=days)).isoformat(timespec='microseconds')
            db.execute("""INSERT INTO scan_runs
                (run_id,model,started_utc,finished_utc,scope,status,coverage)
                VALUES (?,'my',?,?,'used',?,?)""", (str(i), seen, seen, status, coverage))
            with patch.object(history, 'utc_now', return_value=seen):
                for j in range(11):
                    history.record_observation(db.cursor(), str(i),
                                               dict(car, vin=str(j) if j else 'self', price=32800+i))
        db.execute("UPDATE scan_runs SET status='success' WHERE run_id='1'")
        db.execute("UPDATE listing_versions SET active=0 WHERE run_id='1'")
        target = dict(car, price=31200, trim='Long Range AWD')
        with patch.object(deals, 'datetime', wraps=deals.datetime) as clock, \
                patch.object(sqlite3, 'connect', return_value=db):
            clock.now.return_value = AS_OF
            deals.annotate([target], 'test')
        self.assertIn('$1,600 below median of 10', target['comparison'])

        self.assertIn('budget-limited', target['comparison'])

    def test_full_month(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        history.init_history(db.cursor())
        stamp = AS_OF.isoformat(timespec='microseconds')
        db.execute("""INSERT INTO scan_runs (run_id, model, started_utc, finished_utc, scope, status, coverage)
                      VALUES ('0','my',?,?,'used','success','complete')""", (stamp, stamp))
        with patch.object(history, 'utc_now', return_value=stamp):
            for i in range(100):
                history.record_observation(db.cursor(), '0', dict(model='Model Y', year=2024, price=32000,
                    trim='Long Range AWD', clean_status='clean', vin=str(i), mileage=32100))
        db.executemany("""INSERT INTO observations SELECT ?,listing_key,version_id,? FROM listing_versions""",
                       ((str(i), (AS_OF - timedelta(minutes=15*i)).isoformat(timespec='microseconds'))
                        for i in range(1, 2880)))
        db.execute("""INSERT INTO scan_runs (run_id, model, started_utc, finished_utc, scope, status, coverage)
                      SELECT run_id,'my',observed_utc,observed_utc,'used','success','complete'
                      FROM observations WHERE listing_key='used:my:0' AND run_id!='0'""")
        # Bound SQLite work, independent of CPU speed on CI runners.
        ticks = iter(range(200))
        db.set_progress_handler(lambda: next(ticks, None) is None, 1000)
        _, groups = deals.load_groups(db, AS_OF)
        self.assertEqual(sum(map(len, groups.values())), 100)

    def test_fallback(self):
        with patch.object(sqlite3, 'connect', side_effect=sqlite3.OperationalError()):
            deals.annotate([self.target], 'test')
        self.assertNotIn('comparison', self.target)
