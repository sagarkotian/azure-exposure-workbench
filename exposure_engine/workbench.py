"""Local, single-user viewer. Only the current snapshot and review operations are served."""
import json
import secrets
import sqlite3
import tempfile
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import analyze, compare, trends
from .demo import demo
from .inputs import safe_path
from .report import document, model
from .reviews import Conflict, ReviewStore, default_db


def load_model(folder=None):
    if folder is None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo(root/'current')
            demo(root/'old',earlier=True)
            current,old = analyze(root/'current'), analyze(root/'old')
            data = model(current,compare(old,current),True)
            data['previous'] = old['snapshot']
            data['trends'] = trends.merge(data['trends'],trends.points(old))
            return data

    def read(name):
        path = folder/name
        safe_path(path)
        return json.loads(path.read_text(encoding='utf-8'))

    safe_path(folder)
    try:
        meta, snapshot = read('run_manifest.json'), read('evidence.json')
        if (meta['snapshot']!=snapshot['snapshot'] or meta['cloud']!=snapshot['cloud']
                or type(meta['synthetic']) is not bool):
            raise ValueError('The manifest and snapshot do not match.')
        data = model(snapshot,read('changes.json'),meta['synthetic'])
        data['previous'] = meta.get('previous')
        data['trends'] = trends.merge(data['trends'],meta.get('baseline_counts',[]))
        return data
    except (KeyError,TypeError,AttributeError,FileNotFoundError) as exc:
        raise ValueError('Choose a trusted generated report folder with its original evidence and manifest.') from exc


class Workbench(ThreadingHTTPServer):
    def __init__(self,data,path):
        self.store = ReviewStore(path,data)
        self.data = dict(data,trends=trends.timeline(data,self.store))
        self.route = '/'+secrets.token_urlsafe(32)
        super().__init__(('127.0.0.1',0),Handler)
        self.host = '127.0.0.1:'+str(self.server_port)
        self.url = 'http://'+self.host+self.route

    def endpoints(self):
        return {self.route+'/change':self.store.change, self.route+'/history':self.store.history}

    def page(self):
        local = dict(actor=self.store.actor,rows=self.store.current())
        return document(dict(self.data,workbench=local))


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self,*args):
        # The private session URL must not enter request logs.
        pass

    def send(self,status,value,html=False):
        encoded = (value if html else json.dumps(value,allow_nan=False)).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type',('text/html' if html else 'application/json')+'; charset=utf-8')
        self.send_header('Content-Length',str(len(encoded)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        if self.headers.get('Host')!=self.server.host or self.path!=self.server.route:
            return self.send(404,{})
        try:
            self.send(200,self.server.page(),html=True)
        except (ValueError,sqlite3.Error,OSError):
            self.send(503,dict(error='Cannot read the local classification database.'))

    def do_POST(self):
        if (self.headers.get('Host')!=self.server.host or self.headers.get('Origin')!='http://'+self.server.host
                or self.headers.get_content_type()!='application/json' or self.headers.get('Transfer-Encoding')):
            return self.send(403,{})
        endpoints = self.server.endpoints()
        if self.path not in endpoints:
            return self.send(404,{})
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not 0<size<=16*1024*1024:
                return self.send(413,dict(error='Please use a smaller batch.'))
            payload = json.loads(self.rfile.read(size).decode('utf-8'))
            if not isinstance(payload,dict):
                raise ValueError('Invalid request.')
            result = endpoints[self.path](payload)
        except Conflict as exc:
            return self.send(409,dict(error=str(exc)))
        except (RecursionError,UnicodeError,json.JSONDecodeError):
            return self.send(400,dict(error='Invalid JSON.'))
        except ValueError as exc:
            return self.send(400,dict(error=str(exc)))
        except (OSError,sqlite3.Error):
            return self.send(503,dict(error='Database unavailable. Reload to confirm the latest state.'))
        self.send(200,result)


def launch(folder,path,no_open):
    data = load_model(folder)
    with Workbench(data,path or default_db(data['synthetic'])) as server:
        print('Review database:',server.store.path)
        print('Open this private local link and keep this terminal running. Press Ctrl+C to stop.')
        print(server.url,flush=True)
        if not no_open:
            try:
                opened = webbrowser.open(server.url)
            except (webbrowser.Error, OSError):
                opened = False
            if not opened:
                print('Automatic browser launch unavailable. Open the private link printed above.',flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
