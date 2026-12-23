"""Build the offline dashboard fixture without importing application configuration."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deal_analyzer import analyze_listing, observation_groups

AS_OF = datetime(2026, 6, 30, 12, tzinfo=timezone.utc)


def timestamp(days):
    return (AS_OF - timedelta(days=days)).isoformat().replace('+00:00', 'Z')


def build_demo(seed=42):
    rng = random.Random(seed)
    listings = []
    events = []
    for i in range(300):
        key = f'DEMO-{i:03d}'
        cohort = i <= 18
        model = 'Model Y' if cohort or i % 2 else 'Model 3'
        kind = 'used' if cohort or i % 5 else ('demo' if i % 10 else 'new')
        year = 2024 if cohort else rng.choice([2023, 2025, 2026])
        price = rng.randrange(250, 490) * 10000
        if cohort:
            price = 3120000 if not i else 3280000 + (2 * i - 19) * 5000
        fee = 50000 if cohort else rng.choice([None, 0, 50000, 100000])
        mileage = rng.randrange(22100, 41000) if cohort else rng.randrange(10000, 75000)
        if kind != 'used':
            fee = None
            year = 2026
            mileage = None if kind == 'new' else rng.randrange(100, 2000)
        listed = 90 if i == 19 else rng.randint(4, 28 if cohort else 89)
        initial = price + (70000 if i % 3 == 0 else 0)
        events.append(dict(listing_id=key, at_utc=timestamp(listed), kind='listed',
                           sticker_cents=initial))
        if initial != price:
            events.append(dict(listing_id=key, at_utc=timestamp(0 if i == 0 else 2),
                               kind='price_drop', sticker_cents=price))
        if i == 19:
            for days, event in [(15, 'removed'), (5, 'relisted')]:
                events.append(dict(listing_id=key, at_utc=timestamp(days), kind=event,
                                   sticker_cents=price))
        listings.append(dict(
            listing_id=key, inventory_type=kind, model=model, year=year,
            trim_group='Long Range', drive='AWD' if cohort or i % 4 else 'RWD', mileage_mi=32100 if not i else mileage,
            interior='White' if i % 2 == 0 else 'Black',
            history=('clean' if cohort or i % 7 else 'repaired') if kind == 'used' else 'unknown',
            sticker_cents=price, transport_cents=fee,
            transport_status='unknown' if fee is None else 'quoted',
            last_seen_utc=timestamp(0), evidence='mixed_production' if year == 2023
            and model == 'Model Y' else 'unknown', analysis=None, analysis_reason='not_applicable'))
    groups = observation_groups(listings, AS_OF)
    for listing in listings:
        if listing['inventory_type'] == 'used':
            analysis = analyze_listing(listing, groups, AS_OF, 'Synthetic US sample')
            listing.update(analysis=analysis, analysis_reason=analysis['reason'])
    return dict(schema_version=1, source='synthetic', as_of_utc=timestamp(0),
                scope='Synthetic US sample', listings=listings,
                events=sorted(events, key=lambda e: e['at_utc']),
                scan_health=[dict(at_utc=timestamp(days), status=status)
                             for days, status in [(3, 'duplicate_page'), (2, 'blocked'),
                                                  (1, 'recovered'), (0, 'complete')]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes((json.dumps(build_demo(args.seed), sort_keys=True) + '\n').encode())


if __name__ == '__main__':
    main()
