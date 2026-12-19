"""Local classification history. Latest committed event is authoritative for each asset."""
import getpass
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .inputs import safe_path, utc

APP_ID = 0x415A5231
EMPTY = dict(status='', owner='', reason='', at='', reviewer='')
LATEST = """SELECT * FROM events WHERE cloud=? AND demo=? AND tenant=? AND resource=?
            ORDER BY seq DESC LIMIT 1"""


class Conflict(ValueError):
    """A later revision already exists."""


def default_db(synthetic):
    base = os.getenv('LOCALAPPDATA') if os.name == 'nt' else os.getenv('XDG_DATA_HOME')
    root = Path(base) if base else Path.home()/'.local'/'share'
    return root/'AzureExposureWorkbench'/('demo.sqlite3' if synthetic else 'classifications.sqlite3')


def text(value, limit=240):
    if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 or 0xD800<=ord(c)<=0xDFFF for c in value):
        raise ValueError('Invalid text or length.')
    return value.strip()


def initialize(db):
    app = db.execute('PRAGMA application_id').fetchone()[0]
    version = db.execute('PRAGMA user_version').fetchone()[0]
    if (app,version)==(APP_ID,1):
        return
    if app or version or db.execute('SELECT 1 FROM sqlite_master LIMIT 1').fetchone():
        raise ValueError('Choose a separate classification database.')
    db.execute(f'PRAGMA application_id={APP_ID}')
    db.execute('PRAGMA user_version=1')
    db.execute("""CREATE TABLE events (
        seq INTEGER PRIMARY KEY, cloud TEXT NOT NULL, demo INTEGER NOT NULL,
        tenant TEXT NOT NULL, resource TEXT NOT NULL, snapshot TEXT NOT NULL,
        batch TEXT NOT NULL, time TEXT NOT NULL, actor TEXT NOT NULL,
        action TEXT NOT NULL, reason TEXT NOT NULL, prior TEXT NOT NULL, state TEXT NOT NULL)""")
    db.execute('CREATE INDEX latest ON events(cloud,demo,tenant,resource,seq DESC)')
    db.execute('CREATE INDEX timeline ON events(cloud,demo,seq DESC)')
    for operation in ('UPDATE','DELETE'):
        db.execute(f"""CREATE TRIGGER block_{operation} BEFORE {operation} ON events
                    BEGIN SELECT RAISE(ABORT,'Append-only review log'); END""")


class ReviewStore:
    def __init__(self, path, data):
        self.path = Path(path).absolute()
        self.scope = (data['cloud'], data['synthetic'])
        self.snapshot = data['snapshot']
        self.actor = text(getpass.getuser(),256)
        self.keys = {i:(a['tenant'],a['id']) for i,a in enumerate(data['inventory']) if a['identified']}
        self.indices = {key:i for i,key in self.keys.items()}
        if len(self.keys)!=len(self.indices):
            raise ValueError('Duplicate inventory identities.')
        self.path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        safe_path(self.path.parent)
        try:
            fd = os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError:
            safe_path(self.path)
        else:
            os.close(fd)
        with self.transaction(write=True,initial=True):
            pass

    @contextmanager
    def transaction(self,write=False,initial=False):
        safe_path(self.path)
        db = sqlite3.connect(self.path.as_uri()+'?mode=rw',uri=True)
        try:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            if initial:
                initialize(db)
            elif db.execute('PRAGMA application_id').fetchone()[0]!=APP_ID:
                raise ValueError('Review database unavailable.')
            yield db
            db.commit()
        finally:
            db.close()

    def current(self):
        with self.transaction() as db:
            rows = []
            for index,key in self.keys.items():
                row = db.execute(LATEST,(*self.scope,*key)).fetchone()
                if row:
                    rows.append(dict(index=index,rev=row['seq'],**json.loads(row['state'])))
            return rows

    def history(self,query):
        index = query.get('index')
        tenant = query.get('tenant','')
        before = query.get('before',2**63-1)
        if type(before) is not int or not 0<before<2**63:
            raise ValueError('Invalid history cursor.')
        sql = 'SELECT * FROM events WHERE cloud=? AND demo=? AND seq<?'
        params = [*self.scope,before]
        if index is not None:
            if type(index) is not int or index not in self.keys:
                raise ValueError('Unknown resource.')
            sql += ' AND tenant=? AND resource=?'
            params.extend(self.keys[index])
        if tenant:
            sql += ' AND tenant=?'
            params.append(text(tenant,64))
        events = []
        with self.transaction() as db:
            for row in db.execute(sql+' ORDER BY seq DESC',params):
                i = self.indices.get((row['tenant'],row['resource']))
                if i is None:
                    continue
                if len(events)==50:
                    return dict(events=events,more=True)
                events.append(dict(index=i,rev=row['seq'],actor=row['actor'],time=row['time'],
                                   snapshot=row['snapshot'],batch=row['batch'],action=row['action'],
                                   reason=row['reason'],before=json.loads(row['prior']),after=json.loads(row['state'])))
        return dict(events=events,more=False)

    def change(self,request):
        action = request.get('action')
        rows = request.get('rows')
        if action not in ('crown','non','clear','owner','undo','import'):
            raise ValueError('Unknown review action.')
        if not isinstance(rows,list) or not 0<len(rows)<=len(self.keys):
            raise ValueError('Select valid inventory resources.')
        now = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
        batch = uuid4().hex
        changed, seen = [], set()
        with self.transaction(write=True) as db:
            for item in rows:
                if not isinstance(item,dict):
                    raise ValueError('Invalid review row.')
                index,rev = item.get('index'),item.get('rev')
                if type(index) is not int or index not in self.keys or index in seen or type(rev) is not int:
                    raise ValueError('Unknown or duplicate resource.')
                seen.add(index)
                key = (*self.scope,*self.keys[index])
                last = db.execute(LATEST,key).fetchone()
                if rev!=(last['seq'] if last else 0):
                    raise Conflict('Another review was saved. Reload before editing these assets.')
                prior = json.loads(last['state']) if last else EMPTY
                source = item if action=='import' else request
                reason = text(source.get('reason',''))
                after = prior.copy()
                if action=='undo':
                    if not last or last['action']=='undo' or last['actor']!=self.actor:
                        raise ValueError('This change cannot be undone.')
                    after = json.loads(last['prior'])
                    reason = f"Undo revision {rev}"
                elif action=='clear':
                    after = dict(EMPTY,owner=prior['owner'])
                else:
                    if 'owner' in source or action=='owner':
                        after['owner'] = text(source.get('owner'),120)
                    if action!='owner':
                        status = item.get('status') if action=='import' else action
                        at = text(item.get('at'),40) if action=='import' else now
                        if status not in ('non','crown') or not utc(at):
                            raise ValueError('Invalid decision or review date.')
                        if action=='import' and (status,reason,at)==(prior['status'],prior['reason'],prior['at']):
                            # A backup round trip must not erase a locally recorded reviewer.
                            after['reviewer'] = prior['reviewer']
                        else:
                            after.update(status=status,reason=reason,at=at,
                                         reviewer='' if action=='import' else self.actor)
                if after==prior:
                    continue
                cur = db.execute("""INSERT INTO events
                    (cloud,demo,tenant,resource,snapshot,batch,time,actor,action,reason,prior,state)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (*key,self.snapshot,batch,now,self.actor,action,reason,json.dumps(prior),json.dumps(after)))
                changed.append(dict(index=index,rev=cur.lastrowid,**after))
        return dict(changed=changed,batch=batch)
