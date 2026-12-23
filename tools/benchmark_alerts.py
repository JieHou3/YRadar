"""Compare transaction sizes with real listing, history and outbox writes."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

import database
from demo import DEMO_VEHICLES
from inventory_history import record_observation


def write_batch(db, vehicles, run):
    with db:
        cursor = db.cursor()
        start = perf_counter()
        cursor.execute('BEGIN IMMEDIATE')
        acquired = perf_counter()
        for car in vehicles:
            database._write_vehicle(cursor, car, True, None)
            record_observation(cursor, run, car)
    return (acquired-start)*1000


def trial(batch):
    cars = [dict(DEMO_VEHICLES[0], vin=f'TEST-{i}') for i in range(100)]
    with TemporaryDirectory(dir=ROOT) as temp:
        path = str(Path(temp)/'trial.db')
        with patch.object(database, 'DB_PATH', path):
            database.init_db()
        with closing(sqlite3.connect(path)) as db, closing(sqlite3.connect(path)) as reader:
            # Fail the final observation in a transaction; all four tables must roll back.
            try:
                write_batch(db, cars[:batch] + [cars[0]], 'broken')
            except sqlite3.IntegrityError:
                pass
            else:
                raise RuntimeError('Duplicate observation was accepted')
            tables = ('vehicles', 'observations', 'listing_versions', 'notification_outbox')
            if any(reader.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in tables):
                raise RuntimeError('Partial write')
            waits = []
            start = perf_counter()
            for offset in range(0,100,batch):
                waits.append(write_batch(db, cars[offset:offset+batch], 'test'))
                if offset == 0:
                    visible = reader.execute('SELECT COUNT(*) FROM notification_outbox').fetchone()[0]
                    first = perf_counter()-start
                    if visible != batch:
                        raise RuntimeError('Unexpected event visibility')
            elapsed = perf_counter()-start
            for table in tables:
                if reader.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] != len(cars):
                    raise RuntimeError('Missing writes')
    return dict(first_ms=round(first*1000,3), total_ms=round(elapsed*1000,3),
                rows_per_second=round(100/elapsed), max_begin_ms=round(max(waits),3))


def benchmark():
    sizes = [1,10,25,100]
    samples = {size:[] for size in sizes}
    for i in range(5):
        for size in sizes[i%4:]+sizes[:i%4]:
            samples[size].append(trial(size))
    return {size:dict(samples=rows, median={k:median(r[k] for r in rows) for k in rows[0]})
            for size,rows in samples.items()}


if __name__ == '__main__':
    print(json.dumps(benchmark()))
