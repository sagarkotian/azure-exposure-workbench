"""Verify the synthetic viewer in exact CSS viewports, including below Chrome's window minimum."""
import argparse
import json
from pathlib import Path

from browser_m2 import browser

from exposure_engine.report import document
from exposure_engine.workbench import load_model

CHECKS = """
const frame=document.querySelector('iframe');
const ready=new Promise(resolve=>frame.onload=resolve);
frame.srcdoc=SOURCE;
await ready;
const w=frame.contentWindow,d=frame.contentDocument;
const q=s=>d.querySelector(s);
function check(v,label){if(!v)throw Error(label);completed.push(label)}
function fits(label){
  check(d.documentElement.scrollWidth<=w.innerWidth && q('#view').scrollWidth<=q('#view').clientWidth+1,label);
}
function contrast(selector,surface){
  const lum=rgb=>rgb.match(/[0-9.]+/g).slice(0,3).reduce((sum,channel,i)=>{
    const v=Number(channel)/255;
    return sum+[0.2126,0.7152,0.0722][i]*(v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
  },0);
  const a=lum(w.getComputedStyle(q(selector)).color);
  const b=lum(w.getComputedStyle(q(surface)).backgroundColor);
  check((Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5,selector+' contrast');
}
const click=s=>q(s).click();
check(w.innerWidth===WIDTH,'viewport');
check(q('.ring strong').textContent==='3' && q('.breakdown li b').textContent==='2','configuration counts');
fits('overview');
for(const mode of ['dark','light']){
  w.setTheme(mode==='dark');
  contrast('.chartNote','.chart');
  contrast('.kpi span','.metrics');
  contrast('.warnbar','.warnbar');
  contrast('#bCsv','#bCsv');
  if(w.innerWidth>900)contrast('#bBr','#rail');
  contrast('header .tag','header');
  contrast('.pageTools .seg .on','.pageTools .seg .on');
  check(w.getComputedStyle(q('.tile'),'::before').display==='none','no subscription stripe');
}
if(w.innerWidth<=900){
  click('#navToggle');
  check(q('#rail').offsetWidth>0,'mobile nav open');
  click('.sh-m');
  check(q('#rail').offsetWidth>0 && !q('.it.s'),'tree remains usable');
  click('.sh-m');
  click('#side .nav');
  check(q('#rail').offsetWidth===0,'mobile nav closes');
}
const theme=d.documentElement.dataset.theme;
click('#theme');
check(d.documentElement.dataset.theme!==theme,'switch theme');
click('#filtersToggle');fits('filter panel');
check(q('#sCj').labels.length && q('#sSort').labels.length,'selects labelled');
click('[data-k=cls][data-v=none]');
check(q('.ring strong').textContent==='2' && q('#filtersToggle').textContent.includes('1'),'live filtered counts');
click('#pAll');click('#filtersToggle');
check(q('#filterPanel').hidden && q('.ring strong').textContent==='3','reset filters');
click('.remaining summary');
check(q('.remaining').open && d.querySelectorAll('.attentionRow').length===10,'all checks');
click('.attentionRow');fits('external list');
check(d.querySelectorAll('#view tr.row').length===2,'attention drilldown');
click('#pAll');
click('#view .seg button:nth-child(2)');fits('diagram');
check(q('#flow [data-ex]'),'paths');
w.setMode('list');
click('#inventoryNav');fits('inventory');
check(q('#q').hidden && q('#inventoryQuery'),'scoped search');
click('#execNav');fits('executive');
click('.priorityHead button');
const endpoint=q('.mapNode:last-child');
endpoint.focus();endpoint.click();
check(d.activeElement===endpoint&&endpoint.getAttribute('aria-pressed')==='true','resource path focus');
check(q('.pathConfidence')&&q('#mapDetail').scrollWidth<=q('#mapDetail').clientWidth+1,'confidence fits');
const picker=q('#scenario');
picker.selectedIndex=1;
picker.dispatchEvent(new w.Event('change'));
check(q('.mapLink.cut') && q('#mbox').scrollWidth<=q('#mbox').clientWidth+1,'comparison fits');
click('#mapScale');
check(q('#mapScroll').scrollWidth<=q('#mapScroll').clientWidth+1,'graph fits');
for(const mode of ['dark','light']){
  w.setTheme(mode==='dark');
  contrast('.mapNode.removed small','.mapNode.removed');
  contrast('.mapNode.origin small','.mapNode.origin');
}
click('#modalClose');
click('#side .nav');
w.setTheme(true);
fits('dark overview');
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('binary')
    parser.add_argument('--mobile',type=Path)
    args = parser.parse_args()
    payload = json.dumps(document(load_model())).replace('<',r'\u003c')
    for width in [360,390,768,1024,1280,1920]:
        outer = ('<!doctype html><html><body style="margin:0"><script></script>'
                 f'<iframe width="{width}" height="990" style="border:none;display:block"></iframe></body></html>')
        script = CHECKS.replace('WIDTH',str(width)).replace('SOURCE',payload)
        browser(script,outer,args.binary,width,args.mobile if width==390 else None,asynchronous=True)


if __name__ == '__main__':
    main()
