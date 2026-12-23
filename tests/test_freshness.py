from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from contextlib import closing
import tempfile
import unittest
from unittest.mock import patch

from buyer_search import BuyerSearch
import desktop
from inventory_history import init_history


class FreshnessTests(unittest.TestCase):
    def test_partial_scan_does_not_reset_age(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        search = BuyerSearch(interval=15)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp, patch.object(desktop,'LOCAL',Path(tmp)):
            path = Path(tmp)/search.state_key()
            path.mkdir()
            with closing(sqlite3.connect(path/'vehicles.db')) as db, db:
                init_history(db.cursor())
                for model, scope, age, coverage in [('my','used',31,'complete'),('my','used',1,'partial'),
                                                     ('m3','used',3,'budget-limited'), ('m3','new',1,'complete'),('m3','used',30,'confirmed empty')]:
                    stamp = (now-timedelta(minutes=age)).isoformat()
                    db.execute("""INSERT INTO scan_runs (run_id,model,started_utc,finished_utc,scope,status,coverage)
                                  VALUES (?,?,?,?,?,'success',?)""",(model+scope+str(age),model,stamp,stamp,scope,coverage))
            status = desktop.freshness(search,now)
            self.assertIn('Model Y STALE 31m ago', status)
            self.assertIn('Model 3 (budget limited) 30m ago', status)
