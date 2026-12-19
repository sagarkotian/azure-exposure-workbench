/* The graph is compiled by Python. The viewer only follows recorded edges. */
const G=D.graph, walk=indexGraph(G);
const reachLabel=e=>({untested:'Untested',observed_reachable:'Observed reachable',observed_failure:'Observed failure',stale:'Stale observation',mixed:'Mixed observations'}[e.reachability]||'Unassessed');
function table(headers,rows) {
  return `<div class="tw"><table><thead><tr>${headers.map(h=>'<th>'+esc(h)+'</th>').join('')}</tr></thead><tbody>${rows.map(r=>'<tr>'+r.map(v=>'<td>'+(v??'')+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
}
function download(name,headers,rows) {
  const cell=value=>{
    let v=String(value??'');
    if(/^[\t\r\n]|^\s*[=+\-@]/.test(v)) v="'"+v;
    return '"'+v.replace(/"/g,'""')+'"';
  };
  const csv=[headers,...rows].map(r=>r.map(cell).join(',')).join('\r\n');
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));
  a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
const scoped=o=>!F.tenant||o.tenant===F.tenant;
let previousFocus;
function showPanel(title,html) {
  if(!$('#modal').classList.contains('open')) previousFocus=document.activeElement;
  $('#mbox').className='box wide';
  $('#mbox').innerHTML=`<div class="panelhead"><h2 id="panelTitle">${esc(title)}</h2><button class="chip" id="modalClose" onclick="brClose()">Close</button></div>${html}`;
  $('#modal').classList.add('open');
  $('#mbox').scrollTop=0;
  $('#modalClose').focus();
}
function brClose(){
  $('#modal').classList.remove('open');
  if(previousFocus?.isConnected)previousFocus.focus();
}
$('#modal').setAttribute('role','dialog');
$('#modal').setAttribute('aria-modal','true');
$('#modal').setAttribute('aria-labelledby','panelTitle');
$('#modal').onclick=e=>{if(e.target.id==='modal')brClose()};
document.addEventListener('keydown',e=>{
  if($('#modal').classList.contains('open')){
    if(e.key==='Escape'){brClose();e.stopImmediatePropagation()}
    if(e.key==='Tab'){
      const focus=[...$('#mbox').querySelectorAll('button, input, select, summary, [tabindex="0"]')];
      const a=focus[0],b=focus[focus.length-1];
      if(e.shiftKey&&document.activeElement===a){e.preventDefault();b.focus()}
      else if(!e.shiftKey&&document.activeElement===b){e.preventDefault();a.focus()}
    }
  }
  if(e.key==='Enter'&&e.target.matches('#flow [tabindex]'))e.target.dispatchEvent(new MouseEvent('click',{bubbles:true}));
},true);
$('#bCov').onclick=()=>{
  const rows=D.cov.filter(scoped);
  showPanel('Coverage',`<p class="hint">Reported queries lack final paging evidence. Unknown inputs cannot establish absence.</p>`+
    table(['Tenant','Input','Coverage','Rows','Expected','Pages','Import ms','Reason'],rows.map(r=>
      [esc(r.tenant),esc(r.query),pill(['complete','observed'].includes(r.status)?'lo':'med',r.status),
       r.rows??'—',r.expected??'—',r.pages??'—',r.import_ms,esc(r.reason?.replaceAll('_',' '))])));
};
$('#bGaps').onclick=()=>showPanel('Open data gaps',table(['ID','Gap','Impact','Source needed','Priority'],D.gaps.map(g=>g.map(esc)))+
  '<ul>'+D.warn.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>');
function summaryOf(c){
  if(!c)return '—';
  return esc([c.configuration,c.ip,c.protocol,c.port,c.backend_port,c.host,...(c.targets||[])].filter(Boolean).join(' · '));
}
$('#bChg').onclick=()=>{
  const changes=D.changes.filter(scoped);
  showPanel('Changes since last run',trendView()+(!D.previous?'<p>No earlier snapshot selected. Use --previous when importing raw runs.</p>':
    '<p>Compared with '+esc(D.previous.slice(0,12))+'. Unknown means evidence was insufficient to confirm a change.</p>'+
    (!changes.length?'<div class="empty">No differences recorded within comparable coverage.</div>':
      table(['Change','Tenant / rule','Before','After','Reason'],changes.map(c=>[
        pill(c.change==='unknown'?'med':'',c.change),`<details><summary>${esc(c.id.split('/').at(-1))}</summary>${esc(c.tenant)}<br>${esc(c.id)}<pre>${esc(JSON.stringify({before:c.before,after:c.after},null,2))}</pre></details>`,
        summaryOf(c.before),summaryOf(c.after),esc(c.reason?.replaceAll('_',' '))])))));
};

const BR={node:null,dir:'f',depth:4,net:false,read:false,q:'',page:0};
const openButton=(i,dir='f',label='Blast radius')=>`<button class="chip" onclick="brOpen(${i},'${dir}')">${esc(label)}</button>`;
function brDrawer(e){
  const ids=e.graphIds.length?e.graphIds:(e.entryNode!=null?[e.entryNode]:[]);
  return '<h3>Blast radius</h3>'+(e.entryNode!=null&&e.graphIds.length?openButton(e.entryNode,'f','Compare a change'):'')+(ids.length?ids.map(i=>`<p>${esc(G.nodes[i].label)}${nodeBadge(i)} ${openButton(i)} ${openButton(i,'r','Ways in')}</p>`).join(''):'No confirmed workload binding. '+openButton(null,'f','Choose asset'));
}
const colors={'VM':'#175CD3','Identity':'#7A2E9E','Role scope':'#344054','Public entry':'#B42318','Key Vault':'#B54708'};
function step(type,label,i){
  return `<div class="aps" style="border-left:3px solid ${colors[type]||'#087f78'}"><div class="apk">${esc(type)}</div><b>${esc(label)}</b>${i!=null?nodeBadge(i):''}${i!=null?`<div class="hint">${esc(G.nodes[i].id.split('/')[4]||'')}</div>`:''}</div>`;
}
function identityPaths(e,vertical=false){
  return e.iam.map(a=>`<div class="route"><div class="apf${vertical?' v':''}">${[
    step('Public entry',e.ip||e.host||e.fe),step(a.rtype,a.res),step('Identity',a.pname),
    step('Declared role',a.roles.map(r=>r.role+(r.conditional?' (conditional)':'')).join(', ')||'No recorded grant')
  ].join('<span class="pathlink">→</span>')}</div>${a.candidate_count?`<details><summary>${a.candidate_count} assets under review in declared scope</summary>${a.candidates.map(i=>`<div>${esc(G.nodes[i].label)}${nodeBadge(i)} ${openButton(i,'r','Ways in')}</div>`).join('')}${a.candidate_count>50?'Showing the first 50. See Data_Store_Exposure.csv for inventory.':''}</details>`:''}</div>`).join('');
}
$('#bIam').onclick=()=>{
  const entries=scopeList().filter(e=>e.iam.length);
  const scopes=G.edges.filter(([a,b,k])=>['role','read'].includes(k)&&scoped(G.nodes[a]));
  const stores=G.nodes.map((n,i)=>[n,i]).filter(([n])=>scoped(n)&&['Key Vault','Storage account'].includes(n.type));
  showPanel('Identity paths','<div class="sub">Declared attachments and scope. Effective access and data reads need validation.</div>'+
    '<h3>Entry to identity</h3>'+(entries.length?entries.map(e=>`<div>${pill('med',e.expl)} ${esc(sidName(e.sid))} / ${esc(e.rg)} · ${esc(reachLabel(e))} ${e.graphIds.map(i=>openButton(i)).join('')}${identityPaths(e)}</div>`).join(''):'No matching attachments in this view.')+
    '<h3>Role assignments</h3>'+table(['Principal','Declared role','Scope','Evidence'],scopes.map(([a,b,k,label,refs])=>[
      esc(G.nodes[a].label)+' '+openButton(a),esc(label),esc(G.nodes[b].id),esc(refs.join(', '))]))+
    '<h3>Data stores</h3>'+table(['Type','Asset','Public network setting','Ways in'],stores.map(([n,i])=>
      [esc(n.type),esc(n.label)+nodeBadge(i),esc(n.setting||'Unknown'),openButton(i,'r','Ways in')])));
};
function brOpen(i,dir='f'){
  if(i!=null&&(!G.nodes[i]||!scoped(G.nodes[i])))return;
  Object.assign(BR,{node:i,dir,q:'',page:0,exclude:-1});
  brRender();
}
function brSet(k,v){if(k!=='exclude')BR.exclude=-1;BR[k]=v;BR.page=0;brRender();if(k==='exclude')$('#scenario')?.focus()}
function choose(){
  const q=BR.q.toLowerCase();
  const nodes=G.nodes.map((n,i)=>[n,i]).filter(([n])=>scoped(n)&&!['Network context','Peered context'].includes(n.type)&&
    [n.label,n.id,n.tenant,n.type].join(' ').toLowerCase().includes(q));
  nodes.sort(([a],[b])=>Number(!!b.public)-Number(!!a.public)||a.label.localeCompare(b.label));
  return '<div class="hint">Showing '+Math.min(nodes.length,60)+' of '+nodes.length+'. Search to narrow the list.</div>'+
    table(['Type','Name','Tenant / resource','Explore'],nodes.slice(0,60).map(([n,i])=>[
      esc(n.type),esc(n.label)+nodeBadge(i)+(n.public?' '+pill('med','Configured'):''),
      '<div class="hint">'+esc(n.tenant)+'<br>'+esc(n.id)+'</div>',openButton(i,BR.dir,'Select')]));
}
function brCsv(){
  const reverse=BR.dir==='r';
  const result=walk(BR.node,BR.depth,{reverse,network:BR.net,readers:BR.read});
  download('relationship_paths.csv',['Tenant','Path','Relationships','Evidence','Depth','Crown jewel IDs','Status'],Object.keys(result.paths).map(Number).filter(i=>i!==BR.node).map(i=>{
    const route=result.paths[i],edges=result.via[i];
    if(reverse){route.reverse();edges.reverse()}
    return [G.nodes[i].tenant,route.map(id=>G.nodes[id].id).join(' -> '),edges.map(j=>G.edges[j][3]).join(' | '),edges.map(j=>G.edges[j][4].join(', ')).join(' | '),edges.length,route.filter(j=>nodeBadge(j)).map(j=>G.nodes[j].id).join(' | '),
      'Needs validation'+(result.truncated?' · partial':result.boundary?' · depth limited':'')];
  }));
}
function brRender(){
  showPanel('Blast radius and attack paths',`<div class="sub">Trace configuration and declared role scope. Review candidates are not confirmed access or compromise.</div>
  <div class="brbar"><div class="seg">${['f','r'].map(dir=>`<button class="chip ${BR.dir===dir?'on':''}" onclick="brSet('dir','${dir}')">${dir==='f'?'Blast radius (outward)':'Ways in (inward)'}</button>`).join('')}</div>
  <label>Hops <select onchange="brSet('depth',+this.value)">${[1,2,3,4,5].map(d=>`<option ${BR.depth===d?'selected':''}>${d}</option>`).join('')}</select></label>
  <label><input type="checkbox" ${BR.net?'checked':''} onchange="brSet('net',this.checked)"> Include network hypotheses</label>
  <label><input type="checkbox" ${BR.read?'checked':''} onchange="brSet('read',this.checked)"> Include Reader roles</label></div>
  ${BR.node==null?`<h3>Choose the asset</h3><input class="search" aria-label="Search assets" placeholder="Search name, type or resource ID" style="width:100%" value="${esc(BR.q)}" oninput="BR.q=this.value;$('#choices').innerHTML=choose()"><div id="choices">${choose()}</div>`:selected()}
  <details><summary>Assumptions and limits</summary><p>One shortest explanation per node. Each relationship counts as one hop. Review scope membership and network neighbors separately. They never imply a takeover or a data read. Effective authorization is unassessed. Network hypotheses are optional and stay within one tenant. Search stops at 2,000 nodes or 10,000 inspected edges. Check coverage for missing inputs.</p></details>`);
  wireImpact();
}
$('#bBr').onclick=()=>brOpen(null);
if(D.synthetic)$('header .tag').textContent='SYNTHETIC · OFFLINE DEMO';
