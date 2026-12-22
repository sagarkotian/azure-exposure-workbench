"""Local interactive setup. Browser input selects discovered IDs, never shell arguments."""
import json
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import webbrowser
from argparse import Namespace
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path

from .collection import ROOT, collect
from .inputs import guid, safe_path
from .reviews import default_db
from .workbench import Handler, Workbench, load_model

CLOUDS = ('AzureCloud', 'AzureUSGovernment', 'AzureChinaCloud')


def azure(action, **options):
    shell = shutil.which('pwsh') or shutil.which('powershell')
    if not shell:
        if action == 'requirements':
            return dict(shell=None, accounts=False, graph=False)
        raise ValueError('Install PowerShell first.')
    with tempfile.TemporaryDirectory() as tmp:
        request, result = Path(tmp)/'request.json', Path(tmp)/'result.json'
        request.write_text(json.dumps(dict(action=action, **options)), encoding='utf-8')
        proc = subprocess.run([shell, '-NoProfile', '-File', str(ROOT/'Setup-Azure.ps1'),
                               '-RequestFile', str(request), '-ResultFile', str(result)])
        if proc.returncode or not result.is_file():
            raise ValueError('Azure setup failed. Check the terminal and retry sign-in.')
        return json.loads(result.read_text(encoding='utf-8-sig'))


def identifier(value):
    if not isinstance(value, str) or not guid(value) or guid(value) != value.lower():
        raise ValueError('Expected a directory or subscription GUID.')
    return value.lower()


class Setup(ThreadingHTTPServer):
    def __init__(self, preferences=None):
        self.host = ''
        self.route = '/' + secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.viewer = None
        self.discovered = {}
        self.approved = None
        self.preferences = preferences or default_db(False).with_name('setup.sqlite3')
        super().__init__(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.server_port)
        self.url = 'http://' + self.host + self.route

    def page(self):
        return Path(__file__).with_name('setup.html').read_text(encoding='utf-8')

    def endpoints(self):
        return {self.route+'/setup': self.handle_setup}

    def saved(self, tenants=None):
        path = self.preferences
        if tenants is None and not path.exists():
            return {}
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        safe_path(path.parent)
        if not path.exists():
            path.touch(mode=0o600, exist_ok=False)
        safe_path(path)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS choices (cloud TEXT PRIMARY KEY, selection TEXT)')
            if tenants:
                choices = {t['tenantId']: t['subscriptionIds'] for t in tenants}
                db.execute('INSERT OR REPLACE INTO choices VALUES (?,?)',
                           (tenants[0]['azureEnvironment'], json.dumps(choices)))
            return {cloud: json.loads(value) for cloud, value in db.execute('SELECT * FROM choices')}

    def discover(self, payload):
        self.approved = None
        cloud, auth = payload.get('cloud'), payload.get('auth')
        if cloud not in CLOUDS or auth not in ('browser', 'session', 'device'):
            raise ValueError('Choose a cloud and sign-in method.')
        tenant = identifier(payload['tenant']) if payload.get('tenant') else ''
        data = azure('discover', cloud=cloud, auth=auth, tenant=tenant)
        if not data.get('account') or not data.get('tenants'):
            raise ValueError('No directories returned. Try signing into a directory by ID.')
        entries = {}
        for t in data['tenants']:
            tid = identifier(t['id'])
            entries[tid] = dict(id=tid, cloud=cloud, auth=auth, account=data['account'],
                                name=t.get('name') or tid, state=t['state'],
                                subs={identifier(x['id']): x['name'] for x in t['subscriptions']})
        if tenant and set(entries) != {tenant}:
            raise ValueError('Unexpected tenant returned.')
        if not payload.get('append'):
            self.discovered.clear()
        self.discovered.update(entries)
        return dict(tenants=list(self.discovered.values()), saved=self.saved().get(cloud, {}))

    def check(self, selection):
        self.approved = None
        if not isinstance(selection, dict) or not selection:
            raise ValueError('Select at least one subscription.')
        tenants = []
        for tid, ids in selection.items():
            row = self.discovered.get(tid)
            if (not row or not isinstance(ids, list) or not 1 <= len(ids) <= 1000
                    or any(not isinstance(i, str) or i not in row['subs'] for i in ids)
                    or len(set(ids)) != len(ids)):
                raise ValueError('Invalid selection. Rediscover and choose 1–1000 subscriptions per tenant.')
            tenants.append(dict(name='Directory-'+tid, tenantId=tid, azureEnvironment=row['cloud'],
                                accountId=row['account'], auth=row['auth'], enabled=True,
                                subscriptionIds=ids, expectedSubscriptionIds=ids))
        if len({t['azureEnvironment'] for t in tenants}) != 1:
            raise ValueError('Select one Azure cloud per run.')
        checks = azure('check', tenants=tenants)['checks']
        if [x['tenantId'] for x in checks] != list(selection):
            raise ValueError('Incomplete preflight. Please retry.')
        token = None
        if all(x['status'] in ('Ready', 'Partial') for x in checks):
            token = secrets.token_urlsafe(24)
            self.approved = token, tenants
        return dict(checks=checks, token=token)

    def run_collection(self, payload):
        from .__main__ import export
        if not self.approved or payload.get('token') != self.approved[0]:
            raise ValueError('Run preflight again for this selection.')
        _, tenants = self.approved
        self.approved = None
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'tenants.json'
            path.write_text(json.dumps(dict(tenants=tenants)), encoding='utf-8')
            args = Namespace(tenants=path, only=None, output_root=Path.home()/'AzureExposureOutput',
                             previous=None, device_code=False, force_login=False, sign_out=False)
            out, current, previous = collect(args)
            export(out, current, previous)
        if payload.get('remember') is True:
            self.saved(tenants)
        return out

    def close_viewer(self):
        if self.viewer:
            self.viewer.shutdown()
            self.viewer.server_close()
            self.viewer = None

    def handle_setup(self, payload):
        if not self.lock.acquire(blocking=False):
            raise ValueError('Another setup operation is running. Wait for it to finish.')
        try:
            action = payload.get('action')
            if action == 'requirements':
                return azure(action)
            if action == 'discover':
                return self.discover(payload)
            if action == 'check':
                return self.check(payload.get('selection'))
            if action == 'collect':
                folder = self.run_collection(payload)
            elif action == 'demo':
                folder = None
            elif action == 'open':
                if not isinstance(payload.get('folder'), str) or not payload['folder'].strip():
                    raise ValueError('Enter a trusted local report folder.')
                folder = Path(payload['folder']).expanduser()
                if not folder.is_absolute() or folder.drive.startswith(chr(92)*2):
                    raise ValueError('Use an absolute local folder path.')
            else:
                raise ValueError('Unknown setup action.')
            data = load_model(folder)
            viewer = Workbench(data, default_db(data['synthetic']))
            self.close_viewer()
            self.viewer = viewer
            threading.Thread(target=viewer.serve_forever, daemon=True).start()
            return dict(url=viewer.url)
        finally:
            self.lock.release()


def launch_setup(no_open=False):
    with Setup() as server:
        print('Private setup link. Keep this terminal open. Press Ctrl+C to stop.', flush=True)
        print(server.url, flush=True)
        if not no_open:
            try:
                webbrowser.open(server.url)
            except webbrowser.Error:
                pass
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.close_viewer()
