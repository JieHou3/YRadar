import json
from pathlib import Path
import tempfile
import unittest

from tools.build_demo import website_snapshot
from tools.check_pages import check


class SiteTests(unittest.TestCase):
    def test_publish_only_the_expected_bundle(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root = Path(folder)
            (root / 'assets').mkdir()
            for suffix in ['css', 'js']:
                (root / f'assets/index-demo.{suffix}').touch()
            (root / 'index.html').write_text('/YRadar/assets/index-demo.js /YRadar/assets/index-demo.css')
            data = website_snapshot()
            target = root / 'inventory.json'
            target.write_bytes((json.dumps(data, sort_keys=True) + '\n').encode())
            self.assertLess(check(root), 1_000_000)
            data['listings'][0]['vin'] = 'forbidden'
            target.write_bytes((json.dumps(data, sort_keys=True) + '\n').encode())
            with self.assertRaisesRegex(ValueError, 'synthetic'):
                check(root)
            (root / 'private.db').touch()
            with self.assertRaisesRegex(ValueError, 'Unexpected'):
                check(root)
