"""Exercise the onboarding screens with fictional directory responses only."""
import sys
from pathlib import Path

from browser_m2 import ROOT, browser

doc = (ROOT/'exposure_engine/setup.html').read_text(encoding='utf8')
checks = """
function check(value,label){if(!value)throw Error(label);completed.push(label)}
window.fetch=async(url,opt)=>{
 const p=JSON.parse(opt.body);
 const replies={
 requirements:{shell:'7.5',accounts:true,graph:true},
 discover:{tenants:[{id:'lab',account:'analyst@example.test',name:'Example Production',cloud:'AzureCloud',state:'Available',subs:{one:'Production',two:'Development'}}],saved:{lab:['one','missing']}},
 check:{checks:[{tenantId:'lab',status:'Partial',authentication:'Context matched',matchedEnabled:1,probes:{inventory:'Observed',network:'Inconclusive',roleAssignments:'Query failed',roleDefinitions:'Observed'}}],token:'reviewed'}
 };
 if(p.action==='check')check(JSON.stringify(p.selection)==='{"lab":["one"]}','selection');
 return {ok:true,json:async()=>replies[p.action]};
};
check(view.querySelectorAll('.choice').length===3,'welcome');
await ready();check($('h1').textContent.includes('environment'),'requirements');
signin(false);await discover(false);
check($('.warn')&&$('#count').textContent==='1 selected','restore only available subscriptions');
allSubs(0,false);check($('#check').disabled,'no empty scope');
filter('Production');filter('Development');allSubs(0,true);
check($('#count').textContent==='1 selected','filtered select');
filter('');allSubs(0,false);$('input[type=checkbox]').click();
await checkScope();
check(view.textContent.includes('Collect with gaps')&&view.textContent.includes('Query failed'),'partial');
check(document.documentElement.scrollWidth<=innerWidth,'width');
"""
for width in (520,1280):
    out = Path(sys.argv[2])/f'preflight-{width}.png' if len(sys.argv)>2 else None
    browser(checks,doc,sys.argv[1],width,out,asynchronous=True)
