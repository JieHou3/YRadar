"""Offline fault replay for the inventory monitor and its durable alert queue."""
import argparse
from collections import Counter
from contextlib import closing, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import platform
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

import database
import deal_analyzer
from demo import DEMO_VEHICLES
from buyer_search import BuyerSearch
from fetchers.coverage import ScanReport
import inventory_history
import monitor


class Clock(datetime):
    instant = datetime(2026, 6, 1, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.instant.astimezone(tz) if tz else cls.instant.replace(tzinfo=None)


class Source:
    def fetch(self):
        phase = self.tick % 10
        self.last_fail_reason = '403' if phase == 1 else None
        status = {1:'incomplete', 2:'partial', 4:'duplicate rows', 5:'partial'}.get(phase,'complete')
        rows = []
        if phase not in (1, 2, 5):
            car = dict(DEMO_VEHICLES[0], price=31200 if phase in (3,4,7) else 31900)
            rows = [car, car.copy()] if phase == 4 else [car]
        self.last_scan_report = {'my':ScanReport('used',status,1,{r['vin'] for r in rows})}
        return rows, phase != 1


def seed(db, count):
    if not count:
        return
    # Independent historical peers, observed in batches of 100.
    with db:
        for i in range(100):
            inventory_history.record_observation(db.cursor(), 'base', dict(DEMO_VEHICLES[0],vin=f'PEER-{i}'))
        for step in range(count//100):
            run = str(step) if step else 'base'
            stamp = (Clock.instant - timedelta(minutes=15*(count//100-step))).isoformat(timespec='microseconds')
            db.execute("""INSERT INTO scan_runs (run_id,model,started_utc,finished_utc,scope,status,coverage)
                          VALUES (?,'my',?,?,'used','success','complete')""",(run,stamp,stamp))
            if step:
                db.execute("""INSERT INTO observations SELECT ?,listing_key,version_id,?
                              FROM listing_versions""",(run,stamp))
            else:
                db.execute('UPDATE observations SET observed_utc=?',(stamp,))
                db.execute('UPDATE listing_versions SET observed_utc=?',(stamp,))


def distribution(values):
    ordered = sorted(values)
    return {f'p{p}':round(ordered[(len(ordered)*p-1)//100],3) if values else None for p in (50,95)}


def replay(rounds, history=0, analysis=True, lose_ack=False):
    if rounds < 10 or rounds % 10 or history not in (0,10000,100000):
        raise ValueError('Use a positive multiple of 10 scans and 0, 10000 or 100000 observations')
    source = Source()
    receives = []
    payloads = {}
    unexpected_misses = 0
    measured = []
    processing = []
    enrichments = 0
    blocked = set()
    start = datetime(2026,6,1,tzinfo=timezone.utc)
    Clock.instant = start

    def deliver(vehicle, kind, previous):
        nonlocal enrichments
        key = vehicle['_alert_event_key']
        payloads[key] = (vehicle['vin'], kind, previous, vehicle['price'])
        if source.tick%10 == 3 and key not in blocked:
            blocked.add(key)
            if lose_ack:
                receives.append(key)
            raise TimeoutError('synthetic failure')
        receives.append(key)
        enrichments += int('comparison' in vehicle)
        if key not in blocked:
            measured.append((perf_counter()-before)*1000)
        return True

    with tempfile.TemporaryDirectory(dir=ROOT) as tmp, \
            patch.object(database,'DB_PATH',str(Path(tmp)/'replay.db')), \
            patch.object(monitor,'TESLA_MODELS',['my']), \
            patch.object(monitor,'BUYER_SEARCH',BuyerSearch()), \
            patch.object(monitor,'send_notification',deliver), \
            patch.object(monitor,'annotate',deal_analyzer.annotate if analysis else lambda *_:None), \
            patch.object(inventory_history,'datetime',Clock), patch.object(deal_analyzer,'datetime',Clock), \
            patch.object(database.datetime,'datetime',Clock), redirect_stdout(StringIO()):
        database.init_db()
        with closing(sqlite3.connect(database.DB_PATH)) as db:
            seed(db,history)
            for tick in range(rounds):
                source.tick = tick
                Clock.instant = start+timedelta(minutes=15*tick)
                before = perf_counter()
                ok = monitor.run_scan(source)
                processing.append((perf_counter()-before)*1000)
                if tick % 10 in (1,2,4,5):
                    unexpected_misses += db.execute('SELECT count(*) FROM vehicles WHERE miss_count>0 OR is_active=0').fetchone()[0]
                if ok != (tick%10 != 1):
                    raise RuntimeError(f'Unexpected scan outcome at tick {tick}')
            events = db.execute("""SELECT event_key,status_type,delivered_at,attempt_count,created_at,vin,old_price,payload_json
                                   FROM notification_outbox ORDER BY id""").fetchall()
            false_removals = db.execute('SELECT count(*) FROM listing_versions WHERE active=0').fetchone()[0]
            misses = db.execute('SELECT sum(miss_count) FROM vehicles').fetchone()[0]
    expected = Counter((start.replace(tzinfo=None)+timedelta(minutes=15*tick),
                        DEMO_VEHICLES[0]['vin'], 'new' if tick==0 else 'price_drop',
                        None if tick==0 else 31900, 31900 if tick==0 else 31200) for tick in range(rounds)
                       if tick==0 or tick%10 in (3,7))
    actual = Counter((datetime.fromisoformat(e[4]),e[5],e[1],e[6],
                      json.loads(e[7])['price']) for e in events)
    keys = {e[0] for e in events}
    wrong_payloads = sum(payloads.get(e[0]) != (e[5],e[1],e[6],json.loads(e[7])['price'])
                         for e in events)
    return dict(scans=rounds, initial_observations=history, analysis=analysis, lost_ack=lose_ack,
                expected_events=sum(expected.values()), outbox_events=len(events),
                wrong_payloads=wrong_payloads, unexpected_misses=unexpected_misses,
                missing=sum((expected-actual).values()), extra=sum((actual-expected).values()),
                false_removals=false_removals, final_misses=misses, pending=sum(not e[2] for e in events),
                failed_attempts=len(blocked), missed_receipts=len(keys-set(receives)),
                duplicate_receipts=len(receives)-len(set(receives)), enriched=enrichments,
                immediate_receipt_ms=distribution(measured), scan_ms=distribution(processing),
                raw_scan_ms=[round(t,3) for t in processing], raw_receipt_ms=[round(t,3) for t in measured])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds',type=int,default=1000)
    parser.add_argument('--history',type=int,choices=(0,10000,100000),default=0)
    parser.add_argument('--no-analysis',action='store_true')
    parser.add_argument('--lose-ack',action='store_true')
    args = parser.parse_args()
    result = replay(args.rounds,args.history,not args.no_analysis,args.lose_ack)
    result.update(python=platform.python_version(),os=platform.system(),sqlite=sqlite3.sqlite_version,
                  revision=subprocess.getoutput('git rev-parse --short HEAD'))
    print(json.dumps(result))
    if any(result[k] for k in ('missing', 'extra', 'wrong_payloads', 'unexpected_misses',
                               'false_removals', 'pending', 'missed_receipts', 'final_misses')) or (
            result['duplicate_receipts'] != (args.rounds//10 if args.lose_ack else 0)
            or result['failed_attempts'] != args.rounds//10):
        raise SystemExit('Unexpected replay result')


if __name__ == '__main__':
    main()
