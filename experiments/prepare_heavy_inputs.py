"""Fetch the pinned public payment table used by the controlled volume study."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request

REVISION='50d94eb1ae2e7ee5fe15fd58f417b5d996cec48d'


def prepare(out):
    target=out/'inputs/dab/payments.csv'
    if target.exists():raise FileExistsError(target)
    target.parent.mkdir(parents=True,exist_ok=True)
    url=f'https://huggingface.co/datasets/adyen/DABstep/resolve/{REVISION}/data/context/payments.csv'
    with urllib.request.urlopen(url,timeout=120) as response:
        data=response.read()
    target.write_bytes(data)
    (out/'provenance.json').write_text(json.dumps(dict(dataset='adyen/DABstep',revision=REVISION,
        license='CC BY 4.0',url=url,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data),
        use='Four projected columns repeated to scale row count; not official DABstep tasks or scores.'),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);prepare(p.parse_args().out)
