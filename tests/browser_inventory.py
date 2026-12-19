"""Review the inventory UI in a local Chromium profile using only synthetic exports."""
import argparse
import json
import shutil
import tempfile
from pathlib import Path

from browser_m2 import analyze, browser, demo, export

CHECKS = r"""
function check(value,label){if(!value)throw Error(label);completed.push(label)}
function click(s){document.querySelector(s).click()}
function type(s,value,event='input'){const el=$(s);el.value=value;el.dispatchEvent(new Event(event))}
const total=()=>document.querySelectorAll('[data-asset]').length;
const row=name=>review.assets.find(a=>a.name===name);
const count=status=>review.assets.filter(a=>review.status(a)===status).length;
try{
 click('#inventoryNav');
 check(total()===12&&count('candidate')===4&&count('crown')===0,'captured assets and suggestions');
 type('#inventoryQuery','rg-data');
 check(total()===2,'search by resource group');
 click('#checkPage');
 check(inv.selection.size===2,'select page');
 type('#inv-type','Key Vault','change');
 check(total()===1 && inv.selection.size===0,'cleared hidden selection');
 click('#allMatches');type('#invReason','<b>Restricted</b> & approved');
 click('[data-review=crown]');
 check(count('crown')===1 && review.status(row('kv-lab'))==='crown','single decision');
 check(!$('.decision-info b') && $('.decision-info').textContent.includes('<b>'),'reason escaped');
 check(review.encode().decisions.length===1 && review.canUndo(),'decision recorded');
 const reload=createReview(D);
 reload.load(localStorage);
 check(reload.status(row('kv-lab'))==='crown','storage round trip');
 click('#invUndo');check(!count('crown') && count('candidate')===4,'undo');
 type('#inv-type','','change');click('#allMatches');click('[data-review=crown]');
 check(count('crown')===2&&review.status(row('worker'))==='candidate','bulk filtered');
 click('[data-state=crown]');check(total()===2,'classification filter');
 const saved=review.encode();
 let file;
 const realClick=HTMLAnchorElement.prototype.click;
 HTMLAnchorElement.prototype.click=function(){file=this.download};
 click('#exportDecisions');check(file==='crown-jewel-decisions.json','export decisions');
 click('#bCsv');check(file==='asset-inventory.csv','inventory CSV');
 HTMLAnchorElement.prototype.click=realClick;
 click('#allMatches');click('[data-review=non]');
 check(total()===0 && count('non')===2 && count('candidate')===2,'explicit rejection');
 check(D.ex.every(e=>e.cjrn===0),'negative overrides scope suggestion');
 click('[data-state=non]');click('#allMatches');click('[data-review=clear]');
 check(count('non')===0 && count('candidate')===4,'clear decisions');
 const prompt=window.confirm;
 window.confirm=()=>true;
 await readReviews(new File([JSON.stringify(saved)],'decisions.json',{type:'application/json'}));
 window.confirm=prompt;
 check(count('crown')===2&&inv.message.includes('Imported 2'),'JSON file import');
 resetInventory();drawInventory();
 check(D.ex.some(e=>e.confirmedScope.length===2),'scope overlay');
 inv.size=5;drawInventory();click('#allMatches');
 check(total()===5 && inv.selection.size===12,'select matches across pages');
 click('#clearSelection');inv.size=50;drawInventory();
 type('#inv-rg','rg-apps','change');type('#inventoryQuery','reports');
 check(total()===3,'search and group');
 type('#inv-type','VM','change');
 check(total()===1,'type and text filters');
 click('[data-asset]');click('[data-review=crown]');
 check(count('crown')===3,'workload marked');
 click('#side .it.nav:nth-child(2)');
 type('#sCj','confirmed','change');
 check(document.querySelectorAll('#view tr.row').length===1&&$('#view tr.row').textContent.includes('Crown jewel'),'exposure list');
 click('#view tr.row');
 check($('#db').textContent.includes('Crown jewels in declared scope'),'drawer');
 click('#dx');click('#view .seg button:nth-child(2)');
 check($('#flow').textContent.includes('Crown jewel'),'flow annotation');
 brOpen(row('reports').node);
 check($('#mbox .mapNode .classification.crown')&&$('#mbox').textContent.includes('Needs validation'),'impact');
 brClose();openInventory(row('kv-lab').index);
 check(inv.selection.size===1&&total()===1,'direct asset navigation');
 check(document.documentElement.scrollWidth<=innerWidth,'viewport');
}catch(e){err.push(e.message+' '+e.stack)}
"""
MULTI = r"""
try{
 openInventory();
 const first=D.tenants[0],second=D.tenants[1];
 const a=review.assets.find(a=>a.tenant===first&&a.name==='reports');
 const b=review.find(second,a.id);
 const check=(v,k)=>{if(!v)throw Error(k);completed.push(k)};
 review.mark([a],'crown');
 check(review.status(a)==='crown'&&review.status(b)!=='crown','duplicate resource IDs isolated');
 const file=review.encode();
 check(review.prepare(file,second).skipped===1,'tenant-scoped import');
 function reject(payload){
   let blocked=false;
   try{review.prepare(payload)}catch(_){blocked=true}
   return blocked;
 }
 check(reject({...file,cloud:'other'})&&reject({...file,synthetic:false}),'cloud and demo boundary');
 check(reject({...file,decisions:[...file.decisions,...file.decisions]}),'duplicates refused');
 check(reject({...file,decisions:[{...file.decisions[0],status:'yes'}]}),'bad status refused');
 check(review.prepare({...file,decisions:[{...file.decisions[0],id:'/unseen'}]}).skipped===1,'unknown ID ignored');
 selectAssets(true,true);
 const picker=$('#tsel');picker.value=second;picker.dispatchEvent(new Event('change'));
 check(inv.selection.size===0&&inv.filtered.length===12&&inv.filtered.every(row=>row.tenant===second),'tenant change');
 check(!$('#invUndo')&&!review.canUndo(second)&&review.canUndo(first),'undo restricted to tenant');
 clickNegative();
 function clickNegative(){
   $('#allMatches').click();$('[data-review=non]').click();
 }
 check(review.status(a)==='crown'&&review.status(b)==='non','scoped bulk selection');
 const reopened=createReview(structuredClone(D));
 reopened.load(localStorage);
 check(reopened.status(a)==='crown'&&reopened.status(b)==='non','tenant decisions persist independently');
}catch(e){err.push(e.message+' '+e.stack)}
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        before = tmp/"prior"
        demo(before, earlier=True)
        folder = demo(tmp/"run")
        out = tmp/"out"
        export(out, analyze(tmp/"run"), analyze(before), synthetic=True)
        page = "Azure_Tenant_Exposure_Map.html"
        doc = (out/page).read_text(encoding="utf-8")
        other = folder.with_name("Second")
        shutil.copytree(folder, other)
        meta = json.loads((other/"tenant.json").read_text(encoding="utf8"))
        meta.update(name="Second", tenantId=meta["tenantId"][:-1]+"2")
        (other/"tenant.json").write_text(json.dumps(meta), encoding="utf8")
        export(tmp/"multi", analyze(tmp/"run"), synthetic=True)
        multi = (tmp/"multi"/page).read_text(encoding="utf-8")
    for width in (1280, 1920):
        browser(CHECKS, doc, args.binary, width, asynchronous=True)
    browser(MULTI, multi, args.binary, 1280)
    if args.screenshot:
        browser("""openInventory();
        const rows=review.assets.filter(a=>a.name==='reports');
        review.mark(rows,'crown','Business-critical reporting');
        review.mark(review.assets.filter(a=>a.name==='portal'),'non','Reviewed by service owner');
        drawInventory();""",doc,args.binary,1550,args.screenshot)


if __name__ == "__main__":
    main()
