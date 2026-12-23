"""Forward-only evaluation of first-observed used asking prices."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
import random
import sqlite3
from statistics import mean, median
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from buyer_search import BuyerSearch
from deal_analyzer import comparable_listings, from_vehicle, observation_groups

DAY = timedelta(days=1)


def local_rows(db, model, end):
    # Retain earlier sightings, including partial scans, to exclude old relists.
    cursor = db.execute("""
        SELECT o.listing_key, o.observed_utc, s.finished_utc, s.status, s.coverage,
               v.sticker_cents, v.details
        FROM observations o JOIN listing_versions v ON v.version_id=o.version_id
        JOIN scan_runs s ON s.run_id=o.run_id AND s.model=?
        WHERE s.scope='used' AND o.listing_key LIKE 'used:' || s.model || ':%'
          AND v.active=1 AND o.observed_utc < ?
        ORDER BY o.observed_utc, o.rowid
    """, (model, end.isoformat(timespec='microseconds')))
    for key, seen, finished, status, coverage, price, details in cursor:
        vehicle = json.loads(details)
        vehicle.update(vin=key.split(':', 2)[2], price=price / 100)
        row = from_vehicle(vehicle)
        row.update(listing_id=key, last_seen_utc=seen, sticker_cents=price,
                   available=finished if status=='success' and coverage=='complete' else None)
        yield row


def synthetic_rows(start, model):
    rng = random.Random(42)
    name = {'my':'Model Y', 'm3':'Model 3'}[model]
    previous = []
    for day in range(90):
        seen = start + DAY*day + timedelta(hours=12)
        current = []
        for i in range(20):
            miles = rng.randrange(10_000, 70_000)
            trim = rng.choice(['Long Range', 'Long Range', 'Performance'])
            year = rng.choice([2023, 2024])
            price = (31500 + 2100*(year-2023) + 3600*(trim=='Performance')
                     - miles//12 - 9*day + rng.randint(-1800,1800))
            current.append(dict(listing_id=f'DEMO-{day}-{i}', inventory_type='used',
                                model=name, year=year, trim_group=trim, drive='AWD',
                                history='unknown' if i==0 else 'clean', mileage_mi=miles,
                                sticker_cents=price*100))
        for row in current + previous[:4]:
            yield dict(row, last_seen_utc=seen.isoformat(),
                       available=(seen+timedelta(minutes=2)).isoformat())
        previous = current


def predict(target, groups, by_year, fallback, at):
    peers = comparable_listings(target, groups, at)
    narrow = round(median(p['sticker_cents'] for p in peers)) if len(peers)>=10 else None
    broad = by_year.get((target['model'],target['year']))
    return dict(year=broad, comparable=narrow, fallback=narrow or broad or fallback)


def evaluate(rows, start):
    """Score a single model with a fixed UTC window and daily frozen references."""
    end = start + 90*DAY
    seen = set()
    latest = {}
    waiting = []
    phase_counts = Counter()
    days = set()
    predictions = []
    it = iter(rows)
    row = next(it, None)
    prior = None
    model = None
    for day in range(90):
        at = start + day*DAY
        tomorrow = at + DAY
        targets = []
        while row is not None:
            stamp = datetime.fromisoformat(row['last_seen_utc'].replace('Z','+00:00'))
            if stamp >= tomorrow:
                break
            if prior and stamp < prior:
                raise ValueError('Observations must be ordered')
            prior = stamp
            if row['inventory_type']!='used':
                raise ValueError('Expected used inventory')
            model = model or row['model']
            if row['model'] != model:
                raise ValueError('Evaluate one model per window')
            key = row['listing_id']
            first = key not in seen
            seen.add(key)
            finished = row.get('available')
            if stamp>=start and finished and row['sticker_cents']>0:
                ready = datetime.fromisoformat(finished.replace('Z','+00:00'))
                if stamp <= ready < end:
                    days.add(day)
                    waiting.append((ready, stamp, row))
                    if first:
                        targets.append(row)
            row = next(it, None)

        pending = []
        for ready, stamp, car in waiting:
            if ready >= at:
                pending.append((ready,stamp,car))
                continue
            key = car['listing_id']
            if key not in latest or latest[key][0]<=stamp:
                latest[key] = (stamp,car)
        waiting = pending
        latest = {k:v for k,v in latest.items() if v[0]>=at-30*DAY}
        phase = 'reference' if day<60 else 'validation' if day<75 else 'holdout'
        phase_counts[phase] += len(targets)
        if phase=='reference' or not targets:
            continue
        pool = [v[1] for v in latest.values()]
        groups = observation_groups(pool,at)
        years = defaultdict(list)
        for car in pool:
            if car['year']:
                years[(car['model'],car['year'])].append(car['sticker_cents'])
        by_year = {key:round(median(values)) for key,values in years.items()}
        fallback = round(median(c['sticker_cents'] for c in pool)) if pool else None
        for car in targets:
            features = {k:car[k] for k in ('listing_id','inventory_type','model','year',
                                            'trim_group','drive','history','mileage_mi')}
            estimates = predict(features,groups,by_year,fallback,at)
            predictions.append((phase,car['sticker_cents'],estimates))
    counts = phase_counts
    return dict(days=len(days), first_listings=sum(counts.values()), split=dict(counts)), predictions


def metrics(errors, total):
    values = sorted(errors)
    result = dict(scored=len(values), abstained=total-len(values),
                  coverage_pct=round(100*len(values)/total,2) if total else None)
    if values:
        result.update(mae_usd=round(mean(values)/100,2), median_usd=round(median(values)/100,2),
                      p90_usd=round(values[math.ceil(.90*len(values))-1]/100,2))
    return result


def summarize(predictions, phase):
    sample = [(price, estimates) for split,price,estimates in predictions if split==phase]
    common = [(p,e) for p,e in sample if e['year'] and e['comparable']]
    report = {method:metrics([abs(e[method]-p) for p,e in sample if e[method]],len(sample))
              for method in ('year','comparable','fallback')}
    report['fallback_by_sticker'] = {}
    for band, low, high in [('under_30k',0,3000000),('30k_to_under_40k',3000000,4000000),
                            ('40k_plus',4000000,math.inf)]:
        subset = [(p,e['fallback']) for p,e in sample if low<=p<high]
        report['fallback_by_sticker'][band] = metrics([abs(p-v) for p,v in subset if v],len(subset))
    paired = [abs(e['comparable']-p)-abs(e['year']-p) for p,e in common]
    report['shared'] = {method:metrics([abs(e[method]-p) for p,e in common],len(common))
                        for method in ('year','comparable')}
    if paired:
        rng = random.Random(42)
        draws = sorted(sum(rng.choices(paired,k=len(paired)))/len(paired) for _ in range(500))
        report['shared']['mae_difference_usd'] = round(mean(paired)/100,2)
        report['shared']['bootstrap_95_usd'] = [round(draws[i]/100,2) for i in (12,487)]
    return report


def report(rows, start, source, model, final=False):
    counts, predictions = evaluate(rows,start)
    enough = (counts['days']==90 and counts['first_listings']>=1000
              and counts['split'].get('holdout',0)>=200)
    result = dict(source=source,model=model,start_utc=start.date().isoformat(),
                  counts=counts,minimum_counts_met=enough)
    if enough:
        result['validation'] = summarize(predictions,'validation')
        if final or source=='synthetic':
            result['holdout'] = summarize(predictions,'holdout')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model',choices=('my','m3'),default='my')
    parser.add_argument('--start',type=date.fromisoformat,default=date(2026,1,1))
    parser.add_argument('--local',action='store_true',help='Read the saved desktop search')
    parser.add_argument('--final',action='store_true',help='Reveal local holdout metrics after freezing the method')
    args = parser.parse_args()
    start = datetime.combine(args.start,datetime.min.time(),tzinfo=timezone.utc)
    if args.local:
        base = ROOT/'.yradar-local'
        profile = base/'search.json'
        if not profile.is_file():
            parser.error('No desktop search saved. Run the desktop app first.')
        search = BuyerSearch(**json.loads(profile.read_text(encoding='utf8')))
        path = base/search.state_key()/'vehicles.db'
        if search.watches_new or not path.is_file():
            parser.error('A used desktop search with history is required.')
        if start+90*DAY > datetime.now(timezone.utc):
            parser.error('Choose a completed UTC window.')
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            result = report(local_rows(db,args.model,start+90*DAY),start,'local',args.model,args.final)
    else:
        result = report(synthetic_rows(start,args.model),start,'synthetic',args.model)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
