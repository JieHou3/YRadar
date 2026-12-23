from hashlib import sha256
import io
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cloud.processor import batch, process, handler
from tools.cloud_replay import LocalStore


class CloudTests(unittest.TestCase):
    def test_conflicts_and_reordering(self):
        store = LocalStore()
        key,body = batch('2026-06-30')
        self.assertEqual(process(key,body,store.put_once)['duplicate'],0)
        self.assertEqual(process(key,body,store.put_once)['duplicate'],1)
        process(*batch('2026-06-29'),store.put_once)
        with self.assertRaises(ValueError):
            process(*batch('2026-06-30',seed=43),store.put_once)
        reports = [json.loads(v) for k,v in store.objects.items() if k.endswith('.json')]
        self.assertEqual([r['example_delta_cents'] for r in reports],[160000,160000])

    def test_reject_noncanonical_even_with_valid_hash(self):
        key,body = batch('2026-06-30')
        for changed in (body[:-4],body.replace(b'synthetic',b'local'),
                        body.replace(b'"listing_id"',b'"vin"'),body+b'x'*512000):
            wrong_key = key.replace(sha256(body).hexdigest(),sha256(changed).hexdigest())
            with self.assertRaises(ValueError):
                process(wrong_key,changed,self.fail)

    def test_lambda_adapter_and_interrupted_write(self):
        class Precondition(Exception):
            response = {'ResponseMetadata':{'HTTPStatusCode':412}}

        class MockS3:
            interrupted = False

            def get_object(self,Bucket,Key):
                return {'Body':io.BytesIO(objects[Key]),'ContentLength':len(objects[Key])}

            def put_object(self,Bucket,Key,Body,IfNoneMatch):
                if IfNoneMatch!='*':
                    raise AssertionError('Conditional create required')
                if Key in objects:
                    raise Precondition()
                if Key.endswith('.json') and not self.interrupted:
                    self.interrupted = True
                    raise TimeoutError()
                objects[Key] = Body

        key,body = batch('2026-06-30')
        objects = {key:body}
        client = MockS3()
        mocks = {'boto3':SimpleNamespace(client=lambda _:client),
                 'botocore.exceptions':SimpleNamespace(ClientError=Precondition)}
        event = {'Records':[{'s3':{'bucket':{'name':'test'},'object':{'key':key}}}]}
        with patch.dict('sys.modules',mocks),patch.dict(os.environ,BATCH_BUCKET='test'):
            with self.assertRaises(RuntimeError):
                handler(event,None)
            handler(event,None)
            handler(event,None)
            self.assertEqual(len(objects),3)
            other,objects_body = batch('2026-06-29')
            objects[other] = objects_body
            event['Records'][0]['s3']['object']['key']='reports/anything.jsonl'
            event['Records'].append({'s3':{'bucket':{'name':'test'},'object':{'key':other}}})
            with self.assertRaises(RuntimeError):
                handler(event,None)
            self.assertIn('reports/claims/2026-06-29.txt',objects)
