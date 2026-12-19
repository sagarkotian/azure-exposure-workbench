"""Reopen distinct offline reports in a disposable Chromium profile, using synthetic inputs only."""
import argparse
import tempfile
from pathlib import Path

from browser_m2 import analyze, browser, demo, export

PRELUDE = r"""
function check(ok,name){if(!ok) throw Error(name);completed.push(name)}
const asset=name=>review.assets.find(a=>a.name===name);
const value=name=>review.status(asset(name));
function mark(name,status,reason=''){
  openInventory(asset(name).index);
  inv.reason=reason;
  document.querySelector('[data-review='+status+']').click();
}
openInventory();
"""

UPGRADE = """
const base=review.encode();
const prefix=base.schema+':'+base.cloud+':demo:';
const record={tenant:asset('reports').tenant,id:asset('reports').id,
              status:'crown',reason:'Important',at:'2026-01-15T12:00:00Z'};
const older={...record,status:'non',at:'2026-01-14T12:00:00Z'};
localStorage.setItem(prefix+'a'.repeat(64),JSON.stringify({...base,decisions:[record]}));
localStorage.setItem(prefix+'b'.repeat(64),JSON.stringify({...base,decisions:[older]}));
loadReviews();
check(value('reports')==='crown'&&review.encode().decisions.length===1,'most recent legacy choice');
for(const change of [{cloud:'other'}, {synthetic:false}]){
  const separate=createReview({...structuredClone(D),...change});
  separate.load(localStorage);
  check(!separate.encode().decisions.length,'cloud and mode isolation');
}
const stale=createReview(structuredClone(D));
stale.load(localStorage);
mark('reports','clear');
stale.mark([asset('worker')],'non');
stale.save(localStorage);
loadReviews();
check(value('reports')==='candidate' && value('worker')==='non','stale tab preserves clear');
mark('worker','clear');
loadReviews();
check(!review.encode().decisions.length,'empty shared store prevents legacy replay');
const realSet=Storage.prototype.setItem;
Storage.prototype.setItem=()=>{throw Error('quota')};
mark('portal','crown');
check(!inv.saved && value('portal')==='crown' && !$('#exportDecisions').disabled,'failed save keeps local edits');
check($('.inv-status').textContent.includes('Auto-save unavailable'),'warning visible');
Storage.prototype.setItem=realSet;
mark('worker','crown');
check(inv.saved&&JSON.parse(localStorage.getItem(review.storageKey)).decisions.length===2,'retry pending edits');
localStorage.setItem(review.storageKey,'invalid');
mark('worker','clear');
check(!inv.saved && localStorage.getItem(review.storageKey)==='invalid','damaged store preserved');
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
        root = Path(root)

        def report(name, **kwargs):
            demo(root/name, **kwargs)
            out = root/(name+'-report')
            export(out, analyze(root/name), synthetic=True)
            return (out/'Azure_Tenant_Exposure_Map.html').read_text(encoding='utf-8')

        def reopen(doc, script):
            browser(PRELUDE + script, doc, args.binary, 1280, profile=root/'profile', asynchronous=True)

        first = report('prior', earlier=True)
        partial = report('partial', missing=True)
        current = report('current')
        browser(PRELUDE + UPGRADE, current, args.binary, 1280, asynchronous=True)
        reopen(first, """
          mark('kv-lab','crown','Restricted');
          mark('pip-portal','non');
          check(inv.saved && value('kv-lab')==='crown' && value('pip-portal')==='non','saved choices');
          localStorage.setItem('testPriorSnapshot',D.snapshot);
        """)
        reopen(partial, """
          check(D.snapshot!==localStorage.getItem('testPriorSnapshot'),'different snapshot');
          check(value('kv-lab')==='crown','automatic restore after restart');
          check(!asset('pip-portal') && review.encode().decisions.length===1,'missing asset excluded');
          mark('worker','non');
          mark('kv-lab','clear');
        """)
        reopen(current, """
          check(value('pip-portal')==='non','missing asset restored after address change');
          check(value('worker')==='non' && value('kv-lab')==='candidate','clear persisted');
          mark('kv-lab','crown','Restricted');
          mark('worker','crown');
          $('#invUndo').click();
        """)
        reopen(first, """
          check(value('worker')==='non' && value('pip-portal')==='non','undo survives reopen');
          check(value('kv-lab')==='crown' && review.decision(asset('kv-lab')).reason==='Restricted','reason retained');
          check(D.ex.some(e=>e.confirmedScope.some(a=>a.name==='kv-lab')),'scope recomputed');
          check(review.encode().decisions.length===3,'no duplicate reviews');
        """)


if __name__ == '__main__':
    main()
