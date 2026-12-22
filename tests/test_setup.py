import json
import shutil
import subprocess
import tempfile
import threading
from http.client import HTTPConnection
from urllib.request import urlopen
import unittest
from pathlib import Path
from unittest.mock import patch

from exposure_engine.collection import configuration
from exposure_engine.demo import SUB, TENANT
from exposure_engine.setup import Setup

OTHER = SUB[:-1]+'2'


class Guided(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = Setup(self.root/'settings.sqlite3')
        self.addCleanup(self.app.server_close)

    @patch('exposure_engine.setup.azure')
    def test_checked_scope_and_single_use(self, azure):
        azure.return_value = dict(account='example', tenants=[
            dict(id=TENANT, name='Test', state='Available', subscriptions=[dict(id=SUB, name='Chosen')])])
        self.app.discover(dict(cloud='AzureCloud', auth='browser'))
        for selection in [{}, {TENANT: []}, {TENANT: [OTHER]}, {OTHER: [SUB]}]:
            with self.assertRaises(ValueError):
                self.app.check(selection)
        azure.return_value = dict(checks=[dict(tenantId=TENANT, status='Blocked')])
        self.assertIsNone(self.app.check({TENANT:[SUB]})['token'])
        azure.return_value = dict(checks=[dict(tenantId=TENANT, status='Ready')])
        token = self.app.check({TENANT:[SUB]})['token']
        with patch('exposure_engine.setup.collect') as collect, patch('exposure_engine.__main__.export'):
            def validate(args):
                data = json.loads(args.tenants.read_text())['tenants']
                self.assertEqual(data[0]['subscriptionIds'], [SUB])
                self.assertEqual(data[0]['accountId'], 'example')
                return self.root, {}, None
            collect.side_effect = validate
            self.app.run_collection(dict(token=token, remember=True))
            with self.assertRaises(ValueError):
                self.app.run_collection(dict(token=token))
        self.assertEqual(self.app.saved(), {'AzureCloud': {TENANT:[SUB]}})

    def test_local_setup_boundary_and_demo(self):
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        self.addCleanup(self.app.shutdown)
        self.addCleanup(self.app.close_viewer)
        with urlopen(self.app.url, timeout=5) as page:
            self.assertIn(b'Connect to Azure', page.read())
        with patch('exposure_engine.setup.default_db', return_value=self.root/'demo.sqlite3'):
            for origin, status in [('https://example.invalid',403), ('http://'+self.app.host,200)]:
                conn = HTTPConnection(self.app.host,timeout=10)
                conn.request('POST', self.app.route+'/setup', json.dumps({'action':'demo'}),
                             {'Origin':origin,'Content-Type':'application/json'})
                response = conn.getresponse()
                self.assertEqual(response.status,status)
                data = json.loads(response.read())
                conn.close()
        with urlopen(data['url'], timeout=5) as page:
            self.assertIn(b'Fictional-Lab',page.read())

    def test_empty_scope_rejected(self):
        path = self.root/'config.json'
        for ids in ([], None, [SUB,SUB], 'invalid'):
            path.write_text(json.dumps(dict(tenants=[dict(name='Restricted',tenantId=TENANT,subscriptionIds=ids)])))
            with self.assertRaises(ValueError):
                configuration(path,None)

    def test_only_selected_subscription_collected(self):
        shell = shutil.which('pwsh') or shutil.which('powershell')
        if not shell:
            self.skipTest('PowerShell unavailable')
        path = self.root/'config.json'
        path.write_text(json.dumps(dict(tenants=[
            dict(name='Restricted',tenantId=TENANT,subscriptionIds=[SUB]),
            dict(name='Missing',tenantId=TENANT[:-1]+'2',subscriptionIds=[OTHER])])))
        out = self.root/'run'
        subprocess.run([shell,'-NoProfile','-File',str(Path(__file__).with_name('Mock-Collection.ps1')),
                        '-TenantsFile',str(path),'-RunDirectory',str(out),'-SkipBuild'],
                       check=True,capture_output=True,timeout=40)
        records = json.loads((out/'run_manifest.json').read_bytes())['collection']['tenants']
        statuses = {r['name']:r['preflight']['status'] for r in records}
        self.assertEqual(statuses, {'Restricted':'Ready','Missing':'Blocked'})
        self.assertFalse((out/'Missing').exists())
        self.assertNotIn(OTHER,(out/'Restricted/accessible_subscriptions.csv').read_text(encoding='utf-8-sig'))
        self.assertIn('192.0.2.11',(out/'Restricted/publicips.csv').read_text(encoding='utf-8-sig'))
