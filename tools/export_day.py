"""Export one UTC day of local observations without raw VINs or seller URLs."""
import argparse
from contextlib import closing
from datetime import date
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from buyer_search import BuyerSearch


def pack(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',',':'))+'\n').encode()


def private_key(folder):
    path = folder/'export.key'
    previous = folder/'exports'/'export.key'
    if previous.exists() and not path.exists():
        previous.replace(path)
    if not path.exists():
        with path.open('xb') as out:
            out.write(secrets.token_bytes(32))
    key = path.read_bytes()
    if len(key) != 32:
        raise ValueError('Invalid local export key')
    return key


def observations(db, day, key):
    rows = db.execute("""
        SELECT o.listing_key, o.observed_utc, s.model, s.scope, s.coverage,
               v.sticker_cents, v.transport_cents, v.details
        FROM observations o JOIN listing_versions v ON o.version_id=v.version_id
        JOIN scan_runs s ON s.run_id=o.run_id
          AND o.listing_key LIKE s.scope || ':' || s.model || ':%'
        WHERE o.observed_utc >= ? AND o.observed_utc < ?
          AND s.status='success' AND s.finished_utc IS NOT NULL AND v.active=1
        ORDER BY o.observed_utc, o.listing_key, o.rowid
    """, (day.isoformat(),date.fromordinal(day.toordinal()+1).isoformat()))
    for listing, stamp, model, scope, coverage, price, transport, details in rows:
        car = json.loads(details)
        yield dict(schema_version=1,source='local',observed_utc=stamp,
                   listing_id=hmac.digest(key,listing.encode(),'sha256').hex(),
                   model=model,inventory_type=car.get('inventory_kind') or scope,
                   coverage=coverage,year=car.get('year'),trim=car.get('trim'),
                   mileage_mi=car.get('mileage'),history=car.get('clean_status'),
                   sticker_cents=price,transport_cents=transport,
                   transport_status=car.get('transport_fee_status'))


def readiness(db):
    """Count distinct first sightings, keeping relists out of the holdout."""
    result = {}
    for model in ('my','m3'):
        scans = db.execute("""SELECT COUNT(*),
            COUNT(CASE WHEN status='success' AND finished_utc IS NOT NULL AND coverage LIKE 'budget-limited%' THEN 1 END),
            COUNT(CASE WHEN status='success' AND finished_utc IS NOT NULL AND coverage IN ('complete','confirmed empty') THEN 1 END)
            FROM scan_runs WHERE scope='used' AND model=?""",(model,)).fetchone()
        days = set()
        first = {}
        eligible = set()
        missing = 0
        rows = 0
        for listing,day,fee,coverage in db.execute("""
            SELECT o.listing_key,substr(o.observed_utc,1,10),v.transport_cents,s.coverage
            FROM observations o JOIN listing_versions v ON o.version_id=v.version_id
            JOIN scan_runs s ON s.run_id=o.run_id AND s.model=?
            WHERE s.scope='used' AND s.status='success'
              AND s.finished_utc IS NOT NULL AND v.active=1 AND v.sticker_cents>0
              AND o.listing_key LIKE 'used:' || s.model || ':%'
            ORDER BY o.observed_utc""",(model,)):
            first.setdefault(listing,day)
            if coverage != 'complete':
                continue
            days.add(day)
            eligible.add(listing)
            rows += 1
            missing += fee is None
        holdout = set(sorted(days)[-15:])
        recent = sum(first[listing] in holdout for listing in eligible)
        result[model] = dict(scans=scans[0],budget_limited=scans[1],complete_scans=scans[2],
                             observation_days=len(days),distinct_listings=len(eligible),
                             complete_rows=rows,unknown_transport=missing,holdout_listings=recent,
                             minimum_counts_met=len(days)>=90 and len(eligible)>=1000 and recent>=200)
    return result


def export_day(folder, day):
    source = folder/'vehicles.db'
    if not source.is_file():
        raise ValueError('Run a desktop search first')
    output = folder/'exports'
    output.mkdir(exist_ok=True)
    key = private_key(folder)
    target = output/(day.isoformat()+'.jsonl')
    digest = hashlib.sha256()
    count = 0
    staging = None
    try:
        with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            with tempfile.NamedTemporaryFile(dir=output,delete=False) as out:
                staging = Path(out.name)
                for row in observations(db,day,key):
                    chunk = pack(row)
                    out.write(chunk)
                    digest.update(chunk)
                    count += 1
            quality = readiness(db)
        os.replace(staging,target)
    finally:
        if staging:
            staging.unlink(missing_ok=True)
    return dict(day=day.isoformat(),rows=count,sha256=digest.hexdigest(),used_history=quality)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('day',type=date.fromisoformat)
    parser.add_argument('--show-budget', action='store_true')
    args = parser.parse_args()
    local = ROOT/'.yradar-local'
    search = BuyerSearch(**json.loads((local/'search.json').read_text(encoding='utf8')))
    result = export_day(local/search.state_key(),args.day)
    if args.show_budget:
        result['search_budget_usd'] = search.budget
    print(json.dumps(result,indent=2))


if __name__ == '__main__':
    main()
