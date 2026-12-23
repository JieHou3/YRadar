import json
from pathlib import Path
from statistics import median
import unittest

from buyer_search import BuyerSearch
from tools.build_demo import build_demo, website_snapshot

ROOT = Path(__file__).resolve().parents[1]


class DashboardTests(unittest.TestCase):
    def test_demo_contract(self):
        data = build_demo()
        self.assertEqual(data, build_demo())
        self.assertNotEqual(data, build_demo(43))
        ids = {row['listing_id'] for row in data['listings']}
        self.assertEqual(len(ids), 300)
        self.assertTrue(all(e['listing_id'] in ids for e in data['events']))
        self.assertTrue(any(v['mileage_mi'] is None for v in data['listings']))
        self.assertTrue(any(v['evidence'] == 'mixed_production' for v in data['listings']))
        self.assertTrue(data['events'][0]['at_utc'].startswith('2026-04-01'))
        self.assertNotIn('https:', json.dumps(data))

    def test_hardware_provenance(self):
        cars = build_demo()['listings']
        self.assertEqual(cars[0]['hardware']['hw4'], dict(status='confirmed',source='tesla_listing'))
        self.assertEqual(cars[1]['hardware']['hw4']['status'],'unknown')
        self.assertEqual(cars[1]['hardware']['matrix']['status'],'likely')
        early = next(c for c in cars if c['evidence']=='mixed_production')
        self.assertEqual(early['hardware']['matrix']['source'],'vin_mixed_production')
        self.assertNotIn('XXXXXXXXX',json.dumps(cars))
        self.assertFalse(any(c['model']=='Model 3' and c['hardware']['hw4']['source']=='vin_production_heuristic'
                             for c in cars))

    def test_schema(self):
        try:
            from jsonschema import Draft202012Validator, FormatChecker
        except ImportError:
            self.skipTest('Install jsonschema to check the dashboard contract')
        schema = json.loads((ROOT / 'contracts/dashboard-v1.schema.json').read_text())
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        data = build_demo()
        validator.validate(data)
        site = website_snapshot()
        validator.validate(site)
        self.assertEqual(site['backtest']['shared']['count'],285)
        site['backtest']['shared']['vin'] = 'forbidden'
        self.assertFalse(validator.is_valid(site))
        data['listings'][0]['vin'] = 'forbidden'
        self.assertFalse(validator.is_valid(data))

    def test_budget_crossing(self):
        data = build_demo()
        car, *others = data['listings']
        peers = [row['sticker_cents'] for row in others if row['year'] == car['year']]
        self.assertEqual(len(peers), 18)
        self.assertEqual(median(peers), 3280000)
        self.assertEqual(median(peers) - car['sticker_cents'], 160000)
        totals = [e['sticker_cents'] + car['transport_cents'] for e in data['events']
                  if e['listing_id'] == car['listing_id']]
        self.assertEqual(totals, [3240000, 3170000])
        search = BuyerSearch(budget=32000, include_fee=True, allow_unknown=False)
        vehicle = dict(year=2024, mileage=32100, price=31200, transport_fee=500)
        self.assertTrue(search.match(vehicle))
        self.assertFalse(search.match(dict(vehicle, price=31900)))
        self.assertFalse(search.match(dict(vehicle, transport_fee=None)))

    def test_legacy_search_path(self):
        search = BuyerSearch(**json.loads('{"model":"Both models","budget":38000}'))
        self.assertEqual(search.state_key(), '5c7492d0fba75706d11e5b76')
