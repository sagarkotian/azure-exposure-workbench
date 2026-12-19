"""Contract for the persistent review log. All records are synthetic."""
import json
import sqlite3
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread

from exposure_engine import analyze
from exposure_engine.demo import demo
from exposure_engine.report import model
from exposure_engine.reviews import Conflict, ReviewStore
from exposure_engine.workbench import Workbench


class Reviews(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        demo(root/'old', earlier=True)
        demo(root/'new')
        self.path = root/'reviews.sqlite3'
        self.data = model(analyze(root/'old'), [], True)
        self.new = model(analyze(root/'new'), [], True)
        self.store = ReviewStore(self.path, self.data)
        self.i = next(i for i,a in enumerate(self.data['inventory']) if a['name']=='pip-portal')

    def test_persistence_history_and_isolation(self):
        self.store.change(dict(action='crown',owner='Finance',reason='Payments',rows=[dict(index=self.i,rev=0)]))
        later = ReviewStore(self.path,self.new)
        self.assertNotEqual(self.new['snapshot'],self.data['snapshot'])
        row, = later.current()
        self.assertEqual((row['owner'],row['status'],row['reason']),('Finance','crown','Payments'))
        later.change(dict(action='owner',owner='Ops',rows=[dict(index=self.i,rev=row['rev'])]))
        owned, = later.current()
        self.assertEqual(owned['at'],row['at'])
        self.assertEqual(owned['owner'],'Ops')
        later.change(dict(action='clear',reason='Reassessment',rows=[dict(index=self.i,rev=owned['rev'])]))
        cleared, = later.current()
        self.assertEqual((cleared['owner'],cleared['status']),('Ops',''))
        later.change(dict(action='undo',rows=[dict(index=self.i,rev=cleared['rev'])]))
        self.assertEqual(later.current()[0]['status'],'crown')
        events = later.history(dict(index=self.i))['events']
        self.assertEqual([e['action'] for e in events],['undo','clear','owner','crown'])
        self.assertEqual(events[1]['before']['owner'],'Ops')
        self.assertEqual(events[-1]['snapshot'],self.data['snapshot'])
        self.assertTrue(all(e['actor'] and e['time'] for e in events))
        for edit in [dict(synthetic=False),dict(cloud='other'),dict(inventory=[]),
                     dict(inventory=[dict(self.data['inventory'][self.i],tenant='different')])]:
            isolated = ReviewStore(self.path,dict(self.data,**edit))
            self.assertEqual(isolated.current(),[])
            self.assertFalse(isolated.history({})['events'])
        self.assertEqual(len(self.store.current()),1)

    def test_conflict_rolls_back_bulk_and_guards_history(self):
        self.store.change(dict(action='non',rows=[dict(index=1,rev=0)]))
        with self.assertRaises(Conflict):
            self.store.change(dict(action='crown',rows=[dict(index=0,rev=0),dict(index=1,rev=0)]))
        self.assertEqual(len(self.store.current()),1)
        for rows in [[dict(index=-1,rev=0)],[dict(index=0,rev=0)]*2,
                     [dict(index=0,rev=0,status='unknown')]]:
            with self.assertRaises(ValueError):
                self.store.change(dict(action='import' if 'status' in rows[0] else 'owner',rows=rows,owner='Ops'))
        with sqlite3.connect(self.path) as db:
            for sql in ["DELETE FROM events", "UPDATE events SET actor='other'"]:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)
        db.close()

    def test_import_provenance_and_actor(self):
        old = '2026-01-15T11:00:00Z'
        self.store.change(dict(action='import', actor='spoofed',rows=[
            dict(index=0,rev=0,status='non',at=old,reason='Prior review')]))
        event, = self.store.history({})['events']
        self.assertEqual(event['after']['at'],old)
        self.assertNotEqual(event['time'],old)
        self.assertNotEqual(event['actor'],'spoofed')
        self.assertEqual(event['reason'],'Prior review')

    def test_wrong_database_refused(self):
        other = self.path.with_name('other.sqlite3')
        db = sqlite3.connect(other)
        db.execute('CREATE TABLE unrelated(x)')
        db.close()
        with self.assertRaises(ValueError):
            ReviewStore(other,self.data)

    def test_history_paging_and_no_duplicate_import(self):
        s = self.store
        current, = s.change(dict(action='crown',rows=[dict(index=0,rev=0)]))['changed']
        imported = s.change(dict(action='import',rows=[current]))
        self.assertFalse(imported['changed'])
        for i in range(50):
            current, = s.change(dict(action='owner',owner=f'Team {i}',
                                     rows=[dict(index=0,rev=current['rev'])]))['changed']
        first = s.history({})
        self.assertTrue(first['more'])
        second = s.history(dict(before=first['events'][-1]['rev']))
        self.assertFalse(second['more'])
        self.assertEqual(len(second['events']),1)
        self.assertEqual(second['events'][0]['action'],'crown')

    def test_loopback_boundaries_and_revision_conflict(self):
        with Workbench(self.data,self.path) as server:
            self.assertEqual(server.server_address[0],'127.0.0.1')
            runner = Thread(target=server.serve_forever,daemon=True)
            runner.start()
            try:
                def request(method,path,**headers):
                    conn = HTTPConnection(server.host,timeout=5)
                    try:
                        body = json.dumps(dict(action='non',rows=[dict(index=0,rev=0)]))
                        conn.request(method,path,body if method=='POST' else None,headers=headers)
                        response = conn.getresponse()
                        response.read()
                        self.assertEqual(response.getheader('Cache-Control'),'no-store')
                        return response.status
                    finally:
                        conn.close()
                endpoint = server.route+'/change'
                headers = {'Content-Type':'application/json','Origin':'http://'+server.host}
                self.assertEqual(request('GET','/'),404)
                self.assertEqual(request('GET',server.route,Host='other.invalid'),404)
                self.assertEqual(request('POST',endpoint),403)
                self.assertEqual(request('POST',endpoint,**dict(headers,Origin='null')),403)
                self.assertEqual(request('POST','/change',**headers),404)
                self.assertFalse(self.store.current())
                self.assertEqual(request('POST',endpoint,**headers),200)
                self.assertEqual(request('POST',endpoint,**headers),409)
            finally:
                server.shutdown()
                runner.join()
