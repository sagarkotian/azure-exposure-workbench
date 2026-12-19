"""Exercise the loopback viewer and a new browser profile after a server restart."""
import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.parse import unquote

from browser_m2 import analyze, demo, export

from exposure_engine.workbench import Workbench, load_model

START = """
const checks=[];
function check(ok,name){if(!ok)throw Error(name);checks.push(name)}
const item=name=>review.assets.find(a=>a.name===name);
const kv=item('kv-lab');
openInventory();
check(!localStorage.getItem(review.storageKey),'clean browser profile');
check(!$('#bLink') && $('#reviewHistory'),'local workbench');
"""
FIRST = """
filterInventory('q','rg-data');
selectAssets(true,true);
function type(selector,s){
  const el=$(selector);el.value=s;el.dispatchEvent(new Event('input'));
}
type('#invOwner','Finance');
type('#invReason','Business-critical reporting');
await markSelection('crown');
check(review.status(kv)==='crown'&&reviewed.get(kv.index).owner==='Finance','saved in SQLite');
check(review.encode().decisions.length===2 && D.ex.some(e=>e.confirmedScope.length===2),'scope refreshed');
check(!localStorage.getItem(review.storageKey),'no browser writes');
openInventory(kv.index);
type('#invOwner','Data team');
await markSelection('owner');
check(reviewed.get(kv.index).owner==='Data team','ownership only');
await audit(kv.index);
check($('#mbox').textContent.includes('Finance')&&$('#mbox').textContent.includes('Data team'),'owner history');
brClose();
openInventory(kv.index);
await markSelection('clear');
check(review.status(kv)==='candidate','clear');
await undoReviews();
check(review.status(kv)==='crown','undo');
const backup=review.encode();
openInventory(item('labreports').index);
await markSelection('non');
window.confirm=()=>true;
await readReviews(new File([JSON.stringify(backup)],'backup.json'));
check(review.status(item('labreports'))==='crown','import');
openInventory();
filterInventory('q','rg-data');
"""
SECOND = """
check(review.status(kv)==='crown'&&reviewed.get(kv.index).owner==='Data team','state restored');
check(review.decision(kv).reason==='Business-critical reporting','reason restored');
await audit();
check($('#mbox').textContent.includes('Undo')&&$('#mbox').textContent.includes('Import'),'audit survives restart');
check($('#mbox').textContent.includes('Owner change'),'owner tracking');
check(!localStorage.getItem(review.storageKey),'no browser dependency');
"""


@patch('exposure_engine.reviews.getpass.getuser',new=lambda: 'demo-reviewer')
def run(data, db, binary, script, screenshot=None):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t, Workbench(data,db) as server:
        root = Path(t)
        original = server.page
        probe = """<script>
        (async()=>{""" + START + script + """
        document.body.dataset.checks=encodeURIComponent(JSON.stringify(checks))})()
        .catch(e=>document.body.dataset.failure=encodeURIComponent(String(e)+' '+e.stack));
        </script>"""
        server.page = lambda: original().replace('</body>',probe+'</body>')
        thread = Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            cmd = [binary,'--headless=new','--disable-gpu','--disable-background-networking',
                   '--no-first-run','--no-default-browser-check','--dump-dom','--window-size=1500,930',
                   '--user-data-dir='+str(root/'profile'),'--virtual-time-budget=8000']
            if screenshot:
                cmd.append('--screenshot='+str(root/'preview.png'))
            out = subprocess.run([*cmd,server.url],capture_output=True,timeout=40,check=True).stdout
            result = re.search(rb'data-(checks|failure)="([^"]+)"',out)
            if not result:
                raise RuntimeError('No browser result')
            value = unquote(result[2].decode())
            if result[1]==b'failure':
                raise RuntimeError(value)
            print(len(json.loads(value)), 'browser checks passed')
            if screenshot:
                screenshot.write_bytes((root/'preview.png').read_bytes())
        finally:
            server.shutdown()
            thread.join()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('binary')
    parser.add_argument('--screens',type=Path)
    args = parser.parse_args()
    if args.screens:
        args.screens.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        demo(root/'prior',earlier=True)
        export(root/'out',analyze(root/'prior'),synthetic=True)
        db = root/'reviews.sqlite3'
        run(load_model(root/'out'),db,args.binary,FIRST,args.screens and args.screens/'Inventory.png')
        run(load_model(),db,args.binary,SECOND,args.screens and args.screens/'History.png')


if __name__=='__main__':
    main()
