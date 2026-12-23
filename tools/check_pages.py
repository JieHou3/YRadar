"""Validate the exact synthetic snapshot and deployable website file set."""
import gzip
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from tools.build_demo import website_snapshot
from tools.release_check import audit


def check(root):
    paths = list(root.rglob('*'))
    if any(p.is_symlink() for p in paths):
        raise ValueError('Unexpected symlink')
    files = [p for p in paths if p.is_file()]
    names = {p.relative_to(root).as_posix() for p in files}
    assets = {n for n in names if re.fullmatch(r'assets/index-[\w-]+\.(?:js|css)', n)}
    if {Path(a).suffix for a in assets} != {'.css', '.js'} or len(assets) != 2 or names != assets | {'index.html', 'inventory.json'}:
        raise ValueError('Unexpected build output')
    html = (root / 'index.html').read_text(encoding='utf8')
    if not all('/YRadar/' + a in html for a in assets):
        raise ValueError('Missing project base path')
    expected = (json.dumps(website_snapshot(42), sort_keys=True) + '\n').encode()
    if (root / 'inventory.json').read_bytes() != expected:
        raise ValueError('Only the deterministic synthetic snapshot may be published')
    errors = audit(files)
    if errors:
        raise ValueError(errors)
    size = sum(len(gzip.compress(p.read_bytes(), compresslevel=6)) for p in files)
    if size > 1_000_000:
        raise ValueError('Demo exceeds compressed size budget')
    return size


if __name__ == '__main__':
    print('Compressed website bytes:', check(ROOT / 'web' / 'dist'))
