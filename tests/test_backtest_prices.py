from contextlib import closing
from datetime import datetime, timezone
import sqlite3
import unittest
from unittest.mock import patch

import inventory_history as history
from tools import backtest_prices as prices

START = datetime(2026,1,1,tzinfo=timezone.utc)


def row(key, day, price, delay=0):
    stamp = START + day*prices.DAY
    return dict(listing_id=key, last_seen_utc=stamp.isoformat(),
                available=(stamp+delay*prices.DAY).isoformat(),
                inventory_type='used', model='Model Y', year=2024, mileage_mi=30000,
                drive='AWD', trim_group='Long Range', history='clean', sticker_cents=price)


class PriceTests(unittest.TestCase):
    def test_excludes_future_and_same_day_and_unfinished_scan(self):
        prefix = [row(str(i),74,3200000) for i in range(10)]
        prefix += [row('late',74,9900000,2)]
        now = [row('target',75,3000000)]
        _, baseline = prices.evaluate(prefix+now, START)
        self.assertEqual(baseline[-1][0],'holdout')
        self.assertEqual(baseline[-1][2],dict(year=3200000, comparable=3200000, fallback=3200000))
        extra = [row('other'+str(i),75,9900000) for i in range(15)]
        rows = prefix+extra+now+[row('target',76,10000),row('future',90,90000)]
        _, result = prices.evaluate(rows,START)
        self.assertEqual(result[-1],baseline[-1])
        self.assertEqual(sum(p[0]=='holdout' for p in result),16)
        _, changed = prices.evaluate(prefix+[row('target',75,9999999)],START)
        self.assertEqual(changed[-1][2],baseline[-1][2])

    def test_old_and_partial_sightings_never_become_new_targets(self):
        rows = [row('old',-1,1),dict(row('limited',1,1),available=None),
                row('old',75,2),row('limited',76,2)]
        report = prices.report(rows,START,'synthetic','my')
        self.assertFalse(report['minimum_counts_met'])
        self.assertNotIn('holdout',report)
        self.assertEqual(report['counts']['first_listings'],0)

    def test_rolling_window_missing_peers_and_model_fallback(self):
        rows = [row('expired',44,2000000),row('kept',45,3000000),
                row('target',75,3500000),dict(row('other',75,3000000),year=2023)]
        _, result = prices.evaluate(rows,START)
        self.assertEqual(result[0][2],dict(year=3000000,comparable=None,fallback=3000000))
        self.assertEqual(result[1][2],dict(year=None,comparable=None,fallback=3000000))
        self.assertEqual(prices.summarize(result,'holdout')['year']['coverage_pct'],50)

    def test_fixture_and_errors(self):
        result = prices.report(prices.synthetic_rows(START,'my'),START,'synthetic','my')
        self.assertEqual(result['counts']['split'],dict(reference=1200,validation=300,holdout=300))
        self.assertEqual(result['holdout']['year']['scored'],300)
        self.assertEqual(result['holdout']['comparable']['scored'],285)
        paired = result['holdout']['shared']
        self.assertEqual(paired['year']['scored'],paired['comparable']['scored'])
        self.assertEqual(prices.metrics([100,200,600],4),
                         dict(scored=3,abstained=1,coverage_pct=75,mae_usd=3,median_usd=2,p90_usd=6))

    def test_local_holdout_and_gate_boundaries(self):
        def generate(total=1000, holdout=200, skip=None):
            for i in range(total-holdout):
                day = i%75
                if day!=skip:
                    yield row(str(i),day,3000000)
            for i in range(holdout):
                yield row('h'+str(i),75+i%15,3200000)

        def check(**kwargs):
            rows = sorted(generate(**kwargs),key=lambda r:r['last_seen_utc'])
            return prices.report(rows,START,'local','my')

        result = check()
        self.assertTrue(result['minimum_counts_met'])
        self.assertIn('validation',result)
        self.assertNotIn('holdout',result)
        rows = sorted(generate(),key=lambda r:r['last_seen_utc'])
        final = prices.report(rows,START,'local','my',final=True)
        self.assertEqual(final['holdout']['fallback_by_sticker']['30k_to_under_40k']['scored'],200)
        for options in [dict(total=999),dict(holdout=199),dict(total=1100,skip=10)]:
            self.assertNotIn('validation',check(**options))

    def test_database_scope_and_history(self):
        with closing(sqlite3.connect(':memory:')) as db:
            history.init_history(db.cursor())
            for i, (model,coverage) in enumerate([('my','complete'),('m3','complete'),
                                                   ('my','budget-limited'),('my','complete')]):
                stamp = (START+i*prices.DAY).isoformat(timespec='microseconds')
                db.execute("""INSERT INTO scan_runs
                    (run_id,model,started_utc,finished_utc,scope,status,coverage)
                    VALUES (?,?,?,?,'used','success',?)""",(str(i),model,stamp,stamp,coverage))
                with patch.object(history,'utc_now',return_value=stamp):
                    history.record_observation(db.cursor(),str(i),dict(vin=str(i),model_code=model,
                        model='Model 3' if model=='m3' else 'Model Y',price=32800,year=2024,
                        trim='Long Range AWD',mileage=30000,clean_status='clean'))
            rows = list(prices.local_rows(db,'my',START+3*prices.DAY))
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[0]['sticker_cents'],3280000)
            self.assertIsNone(rows[1]['available'])
