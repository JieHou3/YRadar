"""Build an allowlisted Lambda archive and replay a batch entirely offline."""
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from cloud.processor import batch, process


class LocalStore:
    def __init__(self):
        self.objects = {}

    def put_once(self,key,body):
        if key in self.objects:
            if self.objects[key]!=body:
                raise ValueError('Conflict')
            return False
        self.objects[key] = body
        return True


def main():
    out = ROOT/'cloud'/'dist'
    out.mkdir(exist_ok=True)
    with ZipFile(out/'worker.zip','w',compression=ZIP_DEFLATED) as archive:
        for name in ('cloud/processor.py','tools/build_demo.py','deal_analyzer.py','inventory_history.py','vin_hw.py'):
            archive.write(ROOT/name, name.removeprefix('cloud/'))
        archive.writestr('tools/__init__.py','')
    # Exercise imports from the actual Lambda zip without site packages or the checkout.
    subprocess.run([sys.executable,'-I','-S','-B','-c',
                    "import sys; sys.path.insert(0,sys.argv[1]); import processor as p; "
                    "assert p.summarize(*p.batch('2026-06-30'))['received']==300",
                    str(out/'worker.zip')],check=True)
    store = LocalStore()
    for day in ('2026-06-30','2026-06-30','2026-06-29'):
        key, body = batch(day)
        (out/Path(key).name).write_bytes(body)
        print(json.dumps(process(key,body,store.put_once)))
    print('Local only. No AWS requests.')


if __name__ == '__main__':
    main()
