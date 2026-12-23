from contextlib import closing
from datetime import datetime,timedelta,timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from buyer_search import BuyerSearch, NEW_INVENTORY
import desktop
import inventory_history as history


class HistoryTests(unittest.TestCase):
    def test_new_inventory_counts_listings_per_model_in_shared_scan(self):
        now = datetime(2026,6,30,tzinfo=timezone.utc)
        search = BuyerSearch(inventory=NEW_INVENTORY)
        with TemporaryDirectory(dir=Path(__file__).parent) as tmp, patch.object(desktop,'LOCAL',Path(tmp)):
            folder=Path(tmp)/search.state_key()
            folder.mkdir()
            stamp=now.isoformat(timespec='microseconds')
            with closing(sqlite3.connect(folder/'vehicles.db')) as db, db:
                history.init_history(db.cursor())
                for model,count in [('my',2),('m3',1)]:
                    db.execute("""INSERT INTO scan_runs
                        (run_id,model,started_utc,finished_utc,scope,status,coverage)
                        VALUES ('same',?,?,?,'new','success','complete')""",(model,stamp,stamp))
                    with patch.object(history,'utc_now',return_value=stamp):
                        for i in range(count):
                            history.record_observation(db.cursor(),'same',dict(vin=f'ID-{i}',
                                model_code=model,price=44000,inventory_kind='new'))
            result=desktop.history_summary(search,now)
            y,three=result.split('Model 3')
            self.assertIn('2 distinct listings over 1 UTC date',y)
            self.assertIn('1 distinct listing over 1 UTC date',three)
            self.assertNotIn('Transport unknown',result)

    def test_summary_is_read_only_and_scoped(self):
        now = datetime(2026,6,30,tzinfo=timezone.utc)
        search = BuyerSearch(model='Model Y')
        with TemporaryDirectory(dir=Path(__file__).parent) as tmp, patch.object(desktop,'LOCAL',Path(tmp)):
            self.assertIn('No local history',desktop.history_summary(search,now))
            self.assertEqual(list(Path(tmp).iterdir()),[])
            folder = Path(tmp)/search.state_key()
            folder.mkdir()
            with closing(sqlite3.connect(folder/'vehicles.db')) as db, db:
                history.init_history(db.cursor())
                for i, (age,model,status,coverage) in enumerate([
                    (31,'my','success','complete'),(8,'my','success','complete'),
                    (7,'my','success','complete'),(5,'my','success','partial'),
                    (5,'my','success','budget-limited, partial'),(4,'m3','success','complete'),
                    (3,'my','failed','incomplete'),(2,'my','success','confirmed empty'),
                    (-1,'my','success','complete')
                ]):
                    stamp=(now-timedelta(days=age)).isoformat(timespec='microseconds')
                    db.execute("""INSERT INTO scan_runs
                        (run_id,model,started_utc,finished_utc,scope,status,coverage)
                        VALUES (?,?,?,?,'used',?,?)""",(str(i),model,stamp,stamp,status,coverage))
                    if coverage!='confirmed empty':
                        with patch.object(history,'utc_now',return_value=stamp):
                            history.record_observation(db.cursor(),str(i),dict(
                                vin='PRIVATE-ID',price=31200,model_code=model,transport_fee=0 if i==1 else None))
            result=desktop.history_summary(search,now)
            self.assertIn('3 of 6 scans complete',result)
            self.assertIn('1 budget-limited (16.7%)',result)
            self.assertIn('1 distinct vehicle over 2 UTC dates',result)
            self.assertIn('1 of 2 observations (50.0%)',result)
            self.assertNotIn('PRIVATE-ID',result)
            self.assertNotIn('Model 3',result)
            self.assertIn('No local history',desktop.history_summary(BuyerSearch(budget=30000),now))
            self.assertIn('No local history',desktop.history_summary(BuyerSearch(inventory=NEW_INVENTORY),now))
