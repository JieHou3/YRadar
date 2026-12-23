from contextlib import closing
from datetime import date
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import inventory_history as history
from tools.export_day import export_day


class ExportTests(unittest.TestCase):
    def test_previous_budget_sighting_excluded_from_new_holdout(self):
        from tools.export_day import readiness
        with closing(sqlite3.connect(':memory:')) as db:
            history.init_history(db.cursor())
            for day in range(1,18):
                stamp = f'2026-01-{day:02d}T00:00:00.000000+00:00'
                db.execute("""INSERT INTO scan_runs
                    (run_id,model,started_utc,finished_utc,scope,status,coverage)
                    VALUES (?,'my',?,?,'used','success',?)""",
                    (str(day),stamp,stamp,'budget-limited' if day==1 else 'complete'))
                with patch.object(history,'utc_now',return_value=stamp):
                    history.record_observation(db.cursor(),str(day),dict(model='Model Y',
                        price=31200,vin='old' if day in (1,17) else str(day)))
            self.assertEqual(readiness(db)['my']['holdout_listings'],14)

    def test_utc_boundary_relist_and_atomicity(self):
        with TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            folder = Path(tmp)
            with closing(sqlite3.connect(folder/'vehicles.db')) as db, db:
                history.init_history(db.cursor())
                for i, (day,coverage) in enumerate([(1,'complete'),(2,'budget-limited'),
                                                    (2,'incomplete'),(2,'complete'),(3,'complete')]):
                    stamp=f'2026-01-0{day}T00:00:00.000000+00:00'
                    status='failed' if i==2 else 'success'
                    db.execute("""INSERT INTO scan_runs
                        (run_id,model,started_utc,finished_utc,scope,status,coverage)
                        VALUES (?,'my',?,?,'used',?,?)""",(str(i),stamp,stamp,status,coverage))
                    with patch.object(history,'utc_now',return_value=stamp):
                        history.record_observation(db.cursor(),str(i),dict(model='Model Y', year=2024,
                            price=31200, vin='SENSITIVE', trim='Long Range AWD', mileage=32000,
                            url='private',transport_fee=None if i==1 else 0))
            day=date(2026,1,2)
            result=export_day(folder,day)
            self.assertEqual(result,export_day(folder,day))
            self.assertEqual(result['rows'],2)
            stats=result['used_history']['my']
            self.assertEqual((stats['observation_days'],stats['distinct_listings'],stats['budget_limited']),(3,1,1))
            self.assertFalse(stats['minimum_counts_met'])
            path=folder/'exports/2026-01-02.jsonl'
            before=path.read_bytes()
            self.assertNotIn(b'SENSITIVE',before)
            self.assertNotIn(b'private',before)
            a,b=map(json.loads,before.splitlines())
            self.assertEqual(a['listing_id'],b['listing_id'])
            self.assertEqual((a['transport_cents'],b['transport_cents']),(None,0))
            with patch('tools.export_day.os.replace',side_effect=OSError()), self.assertRaises(OSError):
                export_day(folder,day)
            self.assertEqual(before,path.read_bytes())
            self.assertEqual(len(list(path.parent.iterdir())),1)
