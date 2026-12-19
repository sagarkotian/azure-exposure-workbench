"""Optional headless smoke test. Uses only synthetic reports and a disposable browser profile."""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from exposure_engine import analyze
from exposure_engine.__main__ import export
from exposure_engine.demo import TENANT, demo

CHECKS = r"""
function expect(value, label) {
  if(!value)throw Error(label);
  window.completed.push(label);
}
function click(selector){document.querySelector(selector).click()}
function has(selector,text){return document.querySelector(selector).textContent.includes(text)}
try {
  expect(has('#view','Overview') && has('#side','Example Production'),'overview');
  click('#side .it.s');expect(has('#view','Resource groups'),'subscription');
  click('#side .it.rg');expect(has('#view','Resources'),'group');
  click('#side .it.nav:nth-child(2)');expect(document.querySelectorAll('#view tr.row').length===3,'list');
  click('#bDen');expect(document.body.classList.contains('compact'),'density');click('#bDen');
  const q=document.querySelector('#q');q.value='192.0.2.11';q.dispatchEvent(new Event('input'));
  expect(document.querySelectorAll('#view tr.row').length===1,'search');
  const downloads=[];
  const realDownload=download;
  download=(name,header,rows)=>downloads.push([name,header,rows]);
  click('#bCsv');expect(downloads[0][2].length===1&&downloads[0][2][0].includes('192.0.2.11'),'filtered export');
  click('#pAll');
  document.querySelector('#sCj').value='reach';document.querySelector('#sCj').dispatchEvent(new Event('change'));
  expect(document.querySelectorAll('#view tr.row').length===1,'scope filter');
  click('#pAll');click('#view .seg button:nth-child(2)');
  expect(document.querySelectorAll('#flow [data-ex]').length===3,'flow');
  const width=$('#flow').getAttribute('width');zoomBy(.15);
  expect($('#flow').getAttribute('width')!==width,'zoom');expandAll(true);expandAll(false);
  const id=D.ex.findIndex(e=>e.ip==='192.0.2.11');
  const endpoint=$('#flow [data-ex="'+id+'"]');
  endpoint.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}));
  expect($('#flow .dim'),'highlight');
  endpoint.dispatchEvent(new MouseEvent('click',{bubbles:true}));
  expect(has('#drawer','Untested')&&has('#drawer','mi-reporting')&&has('#drawer','Contributor'),'drawer');
  hashWrite();expect(location.hash.includes('ex=')&&location.hash.includes('m=d'),'shareable hash');
  click('#dx');click('#bCov');expect(has('#mbox','publicips'),'coverage');click('#modalClose');
  click('#bGaps');expect(has('#mbox','Open data gaps'),'gaps');click('#modalClose');
  click('#bChg');expect(has('#mbox','unknown'),'changes');click('#modalClose');
  click('#bIam');expect(has('#mbox','Identity paths')&&has('#mbox','kv-lab'),'IAM');click('#modalClose');
  click('#bBr');expect(has('#mbox','Choose the asset'),'picker');
  const search=$('#mbox input.search');search.value='reports';search.dispatchEvent(new Event('input'));
  click('#choices button');expect(has('#mbox','kv-lab')&&has('#mbox','Needs validation'),'outward');
  brSet('depth',1);expect(!has('#mbox','kv-lab'),'hop bound');
  brSet('depth',4);brSet('net',true);expect(has('#mbox','hypothesis'),'optional network');
  brSet('net',false);brOpen(G.nodes.findIndex(n=>n.label==='kv-lab'),'r');
  expect(has('#mbox','192.0.2.11')&&!has('#mbox','192.0.2.12'),'inward');
  brCsv();expect(downloads[1][2].length>0,'path export');download=realDownload;
  document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  expect(!$('#modal').classList.contains('open'),'keyboard close');
  let anchor;
  const originalClick=HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click=function(){anchor=this};
  click('#bCsv');
  expect(anchor.download==='azure_external_assets.csv'&&anchor.href.startsWith('blob:'),'real CSV blob');
  HTMLAnchorElement.prototype.click=originalClick;
  click('#side .it.nav');click('#side .sh.sh-m');
  expect(!$('#side .it.s'),'collapse tree');click('#side .sh.sh-m');
  $('#side .it.s').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
  expect(S.v==='s','keyboard navigation');
  expect(document.documentElement.scrollWidth<=innerWidth,'viewport');
  expect(!performance.getEntriesByType('resource').some(r=>/^https?:/.test(r.name)),'offline');
} catch(e) { window.err.push(e.message+' '+e.stack); }
"""

def browser(script, document, binary, width, screenshot=None, *, asynchronous=False, profile=None):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        temp = Path(tmp)
        init = "window.err=[];window.completed=[];window.addEventListener('error',e=>err.push(e.message));"
        probe = "document.body.dataset.verification=encodeURIComponent(JSON.stringify({err,completed}));"
        if asynchronous:
            script = "(async()=>{"+script+"\n})().catch(e=>err.push(String(e))).finally(()=>{"+probe+"});"
            probe = ""
        html = document.replace("<script>", "<script>"+init, 1)
        file = temp/"demo.html"
        file.write_text(html.replace("</body>", "<script>"+script+"\n"+probe+"</script></body>"), encoding="utf-8")
        args = [binary, "--headless=new", "--disable-gpu", "--disable-background-networking",
                "--no-first-run", "--no-default-browser-check", "--noerrdialogs", "--dump-dom",
                "--user-data-dir="+str(profile or temp/"profile"), f"--window-size={width},990", "--virtual-time-budget=2000"]
        if screenshot:
            args.append("--screenshot="+str(temp/"capture.png"))
        result = subprocess.run([*args, file.as_uri()], capture_output=True, timeout=40, check=True)
        from urllib.parse import unquote
        match = re.search(rb'data-verification="([^"]+)"', result.stdout)
        if not match:
            raise RuntimeError("No verification result from browser")
        report = json.loads(unquote(match[1].decode()))
        print(width, len(report["completed"]), "checks", report["err"])
        if report["err"]:
            raise RuntimeError("Browser verification failed")
        if screenshot:
            screenshot.write_bytes((temp/"capture.png").read_bytes())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", help="Local Chromium browser executable")
    parser.add_argument("--screens", type=Path, help="New directory for synthetic preview images")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        demo(tmp/"before", missing=True)
        demo(tmp/"after")
        out = tmp/"output"
        export(out, analyze(tmp/"after"), analyze(tmp/"before"), synthetic=True)
        doc = (out/"Azure_Tenant_Exposure_Map.html").read_text(encoding="utf-8")
    for width in (1280, 1920):
        browser(CHECKS, doc, args.binary, width)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        demo(tmp/"before", earlier=True)
        demo(tmp/"after")
        out = tmp/"output"
        export(out, analyze(tmp/"after"), analyze(tmp/"before"), synthetic=True)
        doc = (out/"Azure_Tenant_Exposure_Map.html").read_text(encoding="utf-8")
    browser("""$('#bChg').click();
        if(!$('#mbox').textContent.includes('192.0.2.42')||!$('#mbox').textContent.includes('modified'))
          err.push('Missing configured change');
        completed.push('healthy comparison');""", doc, args.binary, 1280)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        folder = demo(tmp/"run")
        other = folder.with_name("Second")
        shutil.copytree(folder, other)
        (other/"tenant.json").write_text(json.dumps(dict(tenantId=TENANT[:-1]+"2", name="Second",
            collectedUtc="2026-01-15T12:00:00Z")), encoding="utf-8")
        out = tmp/"out"
        export(out, analyze(tmp/"run"), synthetic=True)
        multiple = (out/"Azure_Tenant_Exposure_Map.html").read_text(encoding="utf-8")
    browser("""const picker=$('#tsel');
        picker.selectedIndex=2;picker.dispatchEvent(new Event('change'));
        if(!F.tenant || scopeList().length!==3 || $('#side').textContent.includes('Fictional-Lab'))
          err.push('Tenant scope leaked');
        if(document.querySelectorAll('#side .it.s').length!==1)err.push('Subscription grouping');
        go('e');
        if(document.querySelectorAll('.series').length!==1||!$('.series').textContent.includes('Second')||
           $('.execMetrics dd').textContent!=='2')err.push('Executive scope leaked');
        picker.selectedIndex=0;picker.dispatchEvent(new Event('change'));
        if(S.v!=='e'||document.querySelectorAll('.series').length!==2||$('.execMetrics dd').textContent!=='4')
          err.push('All tenant summary');
        picker.selectedIndex=2;picker.dispatchEvent(new Event('change'));
        completed.push('tenant executive','combined executive');
        $('#bBr').click();
        if($('#choices').textContent.includes(D.tenants[0]))err.push('Graph picker leaked');
        completed.push('tenant filter','subscription grouping','graph isolation');""",multiple,args.binary,1280)
    if args.screens:
        args.screens.mkdir(parents=True)
        for name, script in [("Flow", "go('x');setMode('diag')"),
                             ("Impact", "brOpen(G.nodes.findIndex(n=>n.label==='reports'&&n.type==='VM'))"),
                             ("Overview", "go('t')")]:
            browser(script, doc, args.binary, 1600, args.screens/(name+".png"))


if __name__ == "__main__":
    main()
