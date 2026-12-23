"""Explain a used listing relative to distinct vehicles in one observed search."""
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import re
import sqlite3
from contextlib import closing
from time import monotonic

from inventory_history import cents, listing_key


def configuration(row):
    if row['inventory_type'] != 'used' or not isinstance(row.get('mileage_mi'), int):
        return None
    if row['mileage_mi'] < 0:
        return None
    fields = ('model', 'year', 'drive', 'trim_group', 'history')
    key = tuple(row.get(field) for field in fields)
    if not all(key) or row['trim_group'].lower() in ('unknown', 'unknown trim'):
        return None
    return key


def cohort(row):
    return configuration(row) if (row.get('sticker_cents') or 0) > 0 else None


def from_vehicle(vehicle):
    trim = ' '.join((vehicle.get('trim') or '').lower().replace('-', ' ').split())
    drive = None
    if re.search(r'\b(awd|all wheel drive|dual motor)\b', trim):
        drive = 'AWD'
    elif re.search(r'\b(rwd|rear wheel drive)\b', trim):
        drive = 'RWD'
    group = re.sub(r'\b(awd|rwd|all wheel drive|rear wheel drive|dual motor)\b', '', trim)
    return dict(listing_id=listing_key(vehicle), model=vehicle.get('model'), year=vehicle.get('year'),
                inventory_type='new' if vehicle.get('inventory_kind') else 'used',
                drive=drive, trim_group=' '.join(group.split()), history=vehicle.get('clean_status'),
                mileage_mi=vehicle.get('mileage'), sticker_cents=cents(vehicle['price']))


def observation_groups(rows, at):
    """Select the last valid observation per listing before grouping by configuration."""
    latest = {}
    start = at - timedelta(days=30)
    for row in rows:
        stamp = datetime.fromisoformat(row['last_seen_utc'].replace('Z', '+00:00'))
        key = row['listing_id']
        if start <= stamp <= at and (key not in latest or stamp >= latest[key][0]):
            latest[key] = stamp, row
    groups = defaultdict(list)
    for _, row in latest.values():
        key = cohort(row)
        if key:
            groups[key].append(row)
    return at, groups


def comparable_listings(target, groups, at):
    # Matching needs no target price. The evaluator withholds that field.
    cutoff, groups = groups
    if cutoff != at:
        raise ValueError('Observation cutoff mismatch')
    key = configuration(target)
    peers = [row for row in groups.get(key, ()) if row['listing_id'] != target['listing_id']
             and abs(row['mileage_mi'] - target['mileage_mi']) <= 10000]
    peers.sort(key=lambda row: (row['sticker_cents'], row['listing_id']))
    return peers


def analyze_listing(target, groups, at, scope):
    key = cohort(target)
    peers = comparable_listings(target, groups, at)
    if not key:
        peers = []
    n = len(peers)
    result = dict(method_version=1, scope=scope, as_of_utc=at.isoformat().replace('+00:00', 'Z'),
                  sample_size=n, comparable_ids=[row['listing_id'] for row in peers])
    if any(row.get('limited') for row in peers):
        result['scope'] = 'Budget-limited search'
    if not key or n < 10:
        result['reason'] = 'insufficient_sample' if key else 'missing_evidence'
        return result
    prices = [row['sticker_cents'] for row in peers]

    def quartile(k):
        index, remainder = divmod((n - 1) * k, 4)
        return round(prices[index] + (prices[index + 1] - prices[index]) * remainder / 4)

    middle = quartile(2)
    delta = middle - target['sticker_cents']
    result.update(reason='observed', median_cents=middle, q25_cents=quartile(1), q75_cents=quartile(3),
                  delta_cents=delta, delta_pct=round(100 * delta / middle, 1))
    if n >= 30:
        result['percent_cheaper'] = round(100 * bisect_left(prices, target['sticker_cents']) / n, 1)
    return result


def load_groups(db, at):
    # Each database belongs to one search. Only compare previously completed scans.
    rows = db.execute("""
        SELECT k.listing_key, o.observed_utc, v.sticker_cents, v.details, s.coverage
        FROM (SELECT DISTINCT listing_key FROM listing_versions
              WHERE listing_key GLOB 'used:*') k
        JOIN observations o ON o.rowid=(
            SELECT x.rowid FROM observations x
            JOIN scan_runs r ON r.run_id=x.run_id
              AND x.listing_key LIKE 'used:' || r.model || ':%'
            JOIN listing_versions p ON p.version_id=x.version_id
            WHERE x.listing_key=k.listing_key AND p.active=1
              AND r.status='success' AND r.scope='used' AND r.finished_utc <= ?
              AND r.coverage IN ('complete','budget-limited, partial','budget-limited')
              AND x.observed_utc BETWEEN ? AND ?
            ORDER BY x.observed_utc DESC, x.rowid DESC LIMIT 1
        )
        JOIN scan_runs s ON s.run_id=o.run_id AND o.listing_key LIKE 'used:' || s.model || ':%'
        JOIN listing_versions v ON v.version_id=o.version_id
    """, (at.isoformat(timespec='microseconds'), (at - timedelta(days=30)).isoformat(timespec='microseconds'),
          at.isoformat(timespec='microseconds')))
    records = []
    for key, seen, price, details, coverage in rows:
        vehicle = json.loads(details)
        vehicle.update(vin=key.split(':', 2)[2], price=price / 100)
        row = from_vehicle(vehicle)
        row.update(listing_id=key, last_seen_utc=seen, limited='budget-limited' in coverage)
        records.append(row)
    return observation_groups(records, at)


def annotate(vehicles, path):
    """Batch local comparisons with a bounded SQLite read and a basic-alert fallback."""
    at = datetime.now(timezone.utc)
    try:
        deadline = monotonic() + 0.35
        with closing(sqlite3.connect(path, timeout=0.1)) as db:
            db.set_progress_handler(lambda: int(monotonic() > deadline), 1000)
            groups = load_groups(db, at)
        for car in vehicles:
            if monotonic() > deadline:
                break
            if not car.get('inventory_kind'):
                result = analyze_listing(from_vehicle(car), groups, at, 'Observed search')
                car['comparison'] = summary(result)
    except Exception:  # Optional enrichment must never suppress an inventory alert.
        print('[analysis] Comparison unavailable for this scan.')


def summary(result):
    n = result['sample_size']
    scope = 'your budget-limited search' if result['scope'] == 'Budget-limited search' else 'your search'
    if result['reason'] == 'missing_evidence':
        return 'Comparison needs model, year, trim, drive, history and mileage'
    if n < 10:
        return f'{n} comparable listings in {scope} over 30 days (10 needed)'
    delta = result['delta_cents']
    relation = 'below' if delta > 0 else 'above'
    distance = f"${abs(delta)/100:,.0f} {relation}" if delta else 'At'
    return f"{distance} median of {n} comparable listings in {scope} (30 days, sticker only)"
