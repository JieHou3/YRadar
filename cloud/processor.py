"""Process only reproducible synthetic YRadar batches, one per UTC day."""
from datetime import date, datetime
from hashlib import sha256
import json
import os
import re
from time import monotonic
from urllib.parse import unquote_plus

from deal_analyzer import analyze_listing, observation_groups
from tools.build_demo import build_demo

MAX_BYTES = 512_000
KEY = re.compile(r'incoming/(\d{4}-\d{2}-\d{2})-([a-f0-9]{64})\.jsonl')


def encode(row):
    return (json.dumps(row, sort_keys=True, separators=(',',':')) + '\n').encode()


def batch(day, seed=42):
    """Canonical JSONL manifest followed by the 300 synthetic observations."""
    day = date.fromisoformat(day).isoformat()
    if type(seed) is not int or not 0 <= seed <= 9999:
        raise ValueError('Invalid seed')
    header = dict(source='synthetic', schema_version=1, region='US', day=day, seed=seed, count=300)
    rows = build_demo(seed)['listings']
    for car in rows:
        del car['analysis'], car['analysis_reason'], car['hardware'], car['wheel_inches']
        car['last_seen_utc'] = day+'T12:00:00Z'
    body = encode(header) + b''.join(map(encode,rows))
    return f'incoming/{day}-{sha256(body).hexdigest()}.jsonl', body


def summarize(key, body):
    match = KEY.fullmatch(key)
    if not match or len(body)>MAX_BYTES or sha256(body).hexdigest()!=match[2]:
        raise ValueError('Invalid batch identity')
    day,digest = match.groups()
    lines = body.splitlines()
    if len(lines)!=301 or len(lines[0])>256:
        raise ValueError('Invalid batch size')
    header = json.loads(lines[0])
    if not isinstance(header,dict) or batch(day,header.get('seed'))[1]!=body:
        raise ValueError('Expected canonical synthetic data')
    rows = [json.loads(line) for line in lines[1:]]
    at = datetime.fromisoformat(day+'T12:00:00+00:00')
    groups = observation_groups(rows,at)
    used = [row for row in rows if row['inventory_type']=='used']
    analyses = [analyze_listing(row,groups,at,'Synthetic US sample') for row in used]
    return dict(day=day, source='synthetic', region='US', digest=digest,
                method_version=analyses[0]['method_version'], received=len(rows), used=len(used),
                missing_transport=sum(row['transport_cents'] is None for row in used),
                comparable=sum(a['reason']=='observed' for a in analyses),
                below_median=sum(a.get('delta_cents',0)>0 for a in analyses),
                example_delta_cents=analyses[0]['delta_cents'])


def process(key, body, put_once):
    report = summarize(key,body)
    day, digest = report['day'],report['digest']
    put_once(f'reports/claims/{day}.txt', digest.encode())
    destination = f"reports/{day}/{digest}-v{report['method_version']}.json"
    created = put_once(destination, encode(report))
    return dict(day=day, received=report['received'], duplicate=int(not created), failed=0)


def read_object(client,bucket,key):
    response = client.get_object(Bucket=bucket,Key=key)
    stream = response['Body']
    try:
        if response['ContentLength']>MAX_BYTES:
            raise ValueError('Object exceeds size limit')
        return stream.read(MAX_BYTES+1)
    finally:
        stream.close()


def handler(event, context):
    import boto3
    from botocore.exceptions import ClientError

    client = boto3.client('s3')
    bucket = os.environ['BATCH_BUCKET']

    def put_once(key,body):
        try:
            client.put_object(Bucket=bucket,Key=key,Body=body,IfNoneMatch='*')
            return True
        except ClientError as error:
            if error.response['ResponseMetadata']['HTTPStatusCode']!=412:
                raise
        if read_object(client,bucket,key)!=body:
            raise ValueError('Conflicting batch or report')
        return False

    failures = 0
    for record in event['Records']:
        started = monotonic()
        status = dict(failed=1)
        try:
            item = record['s3']
            key = unquote_plus(item['object']['key'])
            if item['bucket']['name']!=bucket or not KEY.fullmatch(key):
                raise ValueError('Unexpected event')
            status = process(key,read_object(client,bucket,key),put_once)
        except Exception:
            failures += 1
        finally:
            print(json.dumps(dict(status,duration_ms=round(1000*(monotonic()-started)))))
    if failures:
        raise RuntimeError('Batch processing failed')
