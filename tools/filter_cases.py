"""Produce a desktop oracle for the browser filter tests."""
import json
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from buyer_search import BuyerSearch, NEW_INVENTORY
from tools.build_demo import build_demo


def cases():
    cars = build_demo()['listings']
    for search in [BuyerSearch(budget=31700, include_fee=True, allow_unknown=False),
                   BuyerSearch(budget=31699, include_fee=True),
                   BuyerSearch(model='Model Y', interior='White'),
                   BuyerSearch(model='Model 3', interior='White', clean=True, awd=True),
                   BuyerSearch(inventory=NEW_INVENTORY, year=2025, mileage=1500)]:
        filters = dict(kind='New & Demo' if search.watches_new else 'Used', model=search.model,
                       budget=str(search.budget), miles=str(search.mileage), year=str(search.year),
                       interior=search.interior, awd=search.awd, clean=search.clean,
                       shipping=search.include_fee, pending=search.allow_unknown)
        ids = []
        for c in cars:
            if (c['inventory_type'] != 'used') != search.watches_new:
                continue
            fee = c['transport_cents']
            if search.match(dict(price=c['sticker_cents']/100, transport_fee=None if fee is None else fee/100,
                                 inventory_kind=c['inventory_type'] if search.watches_new else None,
                                 model=c['model'], year=c['year'], mileage=c['mileage_mi'],
                                 trim=c['drive'], color_int=c['interior'], clean_status=c['history'])):
                ids.append(c['listing_id'])
        yield dict(filters=filters, ids=ids)


if __name__ == '__main__':
    print(json.dumps(list(cases())))
