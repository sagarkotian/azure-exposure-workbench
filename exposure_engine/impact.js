/* A preview removes exactly one recorded relationship from the existing bounded view.
   Re-evaluate the same start and filters to preserve alternate explanations. */
const controlNames={binding:'Remove binding',identity:'Detach identity',role:'Remove role assignment',read:'Remove Reader assignment'};
function compareImpact(graph,traverse,start,depth,opts,excluded=-1){
  const before=traverse(start,depth,opts);
  const nodeIds=r=>Object.keys(r.paths).map(Number).filter(i=>i!==start);
  const ids=nodeIds(before);
  const available=[...new Set(ids.flatMap(i=>before.via[i]))].filter(i=>controlNames[graph.edges[i][2]]);
  const active=available.includes(excluded);
  const after=active?traverse(start,depth,{...opts,excluded}):before;
  const status=new Map();
  for(const i of ids){
    let state='retained';
    if(!active)state='related';
    else if(!after.paths[i])state=after.truncated||before.truncated?'unknown':'removed';
    else if(before.via[i].includes(excluded))state='alternate';
    status.set(i,state);
  }
  return {before,after,ids,available,active,status,excluded:active?excluded:-1,
          partial:before.truncated||after.truncated,limited:before.boundary||after.boundary};
}

function evidenceBadge(e){
  const observed=['observed_reachable','observed_failure'].includes(e.reachability);
  return `<span class="signal ${observed?'signalObserved':'signalReview'}" title="${esc(observed?'Scoped observation only':'Reachability needs validation')}">${esc(reachLabel(e))}</span>`;
}
// Confidence describes the recorded relationships, never the feasibility of an attack.
const evidenceNames={confirmed:'Confirmed relationship',assumed:'Assumption',missing:'Missing evidence'};
const relationshipFacts=new Map([
    ['binding','Public binding configured'],['identity','Identity attached'],
    ['role','Role assigned'],['read','Role assigned'],
    ['net','VNet membership recorded'],['peer','Peering recorded'],
    ['member','Scope may allow access to this resource'],['neighbor','Network neighbors may communicate']
]);
function edgeSources(idx){
  const refs=G.edges[idx][4];
  return Array.isArray(refs)?refs.filter(r=>typeof r==='string'&&r.trim()):[];
}
function edgeEvidence(idx){
  const [,,kind,label]=G.edges[idx];
  if(!relationshipFacts.has(kind)||!edgeSources(idx).length)
    return {level:'missing',text:'Unverified link · '+label};
  return {level:['member','neighbor'].includes(kind)?'assumed':'confirmed',text:relationshipFacts.get(kind)+(['role','read'].includes(kind)?' · '+label:'')};
}
function pathSummary(edges){
  const levels=edges.map(i=>edgeEvidence(i).level);
  if(levels.includes('missing'))return 'Missing evidence';
  if(levels.includes('assumed'))return 'Assumption';
  return 'Confirmed configuration';
}
function pathEvidence(edges){
  const label=pathSummary(edges);
  return pill(label==='Confirmed configuration'?'i':'med',label);
}
function pathConfidence(ids,edges){
  const groups={confirmed:[],assumed:[],missing:[]};
  for(const idx of edges){
    const {level,text}=edgeEvidence(idx);
    if(level==='assumed'&&G.edges[idx][2]==='member')groups.confirmed.push('Resource in scope');
    groups[level].push(text);
  }
  const kinds=edges.map(i=>G.edges[i][2]);
  const entry=ids.find(id=>G.nodes[id].type==='Public entry');
  if(entry!==undefined){
    const row=D.ex.find(e=>e.entryNode===entry);
    const observation=reachLabel(row||{});
    if(['observed_reachable','observed_failure'].includes(row?.reachability))
      groups.confirmed.push(observation+' · tested origin and time only');
    else groups.missing.push('Reachability · '+observation);
  }
  if(kinds.includes('binding'))groups.missing.push('Workload compromise unverified');
  if(kinds.includes('identity'))groups.assumed.push('Workload could use the identity');
  if(kinds.some(k=>['net','peer','neighbor'].includes(k)))groups.missing.push('Network traffic unverified');
  if(kinds.some(k=>['role','read','member'].includes(k)))
    groups.missing.push(ids.some(i=>G.nodes[i].type==='Key Vault')?'Key Vault data access unverified':'Effective permissions unverified');
  const status=groups.assumed.length||groups.missing.length?'Needs validation':'Configuration only';
  const headings={confirmed:'Confirmed',assumed:'Assumptions',missing:'Missing evidence'};
  return `<div class="pathConfidence"><b>Path confidence</b> · ${status}
    <div class="confidenceGroups">${Object.entries(groups).filter(([,items])=>items.length).map(([level,items])=>
      `<div class="ev-${level}"><b>${headings[level]}</b><ul>${[...new Set(items)].map(t=>`<li>${esc(t)}</li>`).join('')}</ul></div>`
    ).join('')}</div></div>`;
}
function describeControl(idx){
  const [a,b,kind,title]=G.edges[idx];
  const source=G.nodes[a],dest=G.nodes[b];
  const role=['role','read'].includes(kind)?' · '+title:'';
  return controlNames[kind]+role+' · '+source.label+' → '+dest.label+' · #'+(idx+1);
}
function impactPath(result,target,start){
  const ids=result.paths[target],edges=result.via[target];
  return '<div class="impactPath">'+ids.map((id,k)=>{
    const node=G.nodes[id],idx=edges[k],edge=G.edges[idx];
    const state=id===start?'origin':'related';
    const level=edge&&edgeEvidence(idx).level;
    const caption=edge&&(level==='confirmed'?(edge[2]==='identity'?'Attached':edge[3]):evidenceNames[level]);
    return `<span title="${esc(node.id)}" class="impactNode ${state}"><small>${esc(node.type)}</small>
      <b>${esc(node.label)}</b>${nodeBadge(id)}</span>${edge?`<span class="connector ev-${level}" title="${esc(caption)}"><span>${esc(caption)}</span>
      <svg viewBox="0 0 64 12" aria-hidden="true"><path d="M0 6H61M55 1l6 5-6 5"/></svg></span>`:''}`;
  }).join('')+'</div>';
}
const stateLabel={removed:'Path interrupted',alternate:'Alternate path remains',unknown:'Indeterminate',retained:'Path retained',related:'Related'};
function impactResult(){
  const c=compareImpact(G,walk,BR.node,BR.depth,{reverse:BR.dir==='r',network:BR.net,readers:BR.read},BR.exclude);
  const labels=new Map();
  for(const id of c.ids){const name=G.nodes[id].label;labels.set(name,(labels.get(name)||0)+1)}
  c.label=id=>G.nodes[id].label+(labels.get(G.nodes[id].label)>1?' · #'+(id+1):'');
  return c;
}
function impactExport(){
  const c=impactResult();
  const format=(result,id,edges=false)=>{
    const values=edges?result.via[id]:result.paths[id];
    if(!values)return '';
    return (BR.dir==='r'?values.slice().reverse():values).map(k=>edges?G.edges[k][3]+' ('+edgeSources(k).join(', ')+')':G.nodes[k].id).join(' -> ');
  };
  download('simulated-impact.csv',['Tenant','Proposed change','Type','Resource ID','Outcome','Before','After','Prior evidence','Remaining evidence','Hops','Search limits'],
    c.ids.map(i=>[G.nodes[i].tenant,describeControl(c.excluded),G.nodes[i].type,G.nodes[i].id,stateLabel[c.status.get(i)],
    format(c.before,i),format(c.after,i),format(c.before,i,true),format(c.after,i,true),BR.depth,c.partial?'Partial':c.limited?'Depth limited':'Within selected view']));
}
function selected(){
  const start=BR.node,n=G.nodes[start],c=impactResult(),reverse=BR.dir==='r';
  const resources=c.ids.filter(i=>review.byNode.has(i));
  const targets=c.ids.filter(i=>review.byNode.has(i)||G.nodes[i].type==='Public entry');
  const categories=['removed','alternate','unknown','retained','related'];
  const count=(arr,state)=>arr.filter(i=>c.status.get(i)===state).length;
  const rank=i=>categories.indexOf(c.status.get(i));
  const sort=(i,j)=>rank(i)-rank(j)||Number(!!nodeBadge(j))-Number(!!nodeBadge(i))||
    Number(G.nodes[j].type==='Key Vault')-Number(G.nodes[i].type==='Key Vault')||G.nodes[i].label.localeCompare(G.nodes[j].label);
  const intermediates=new Set(c.ids.flatMap(i=>c.before.paths[i].slice(0,-1)));
  const ends=c.ids.filter(i=>!intermediates.has(i));
  const shown=[...new Set([...ends,...targets])].sort(sort);
  const impacted=resources.filter(i=>c.status.get(i)!=='retained');
  const chosen=G.edges[c.excluded];
  const stats=c.active?[[targets.length,'Endpoints before'],[c.partial?'?':targets.length-count(targets,'removed'),'Still connected'],
    [count(targets,'removed'),'Paths interrupted'],[count(targets,'alternate'),'Alternate paths'],[impacted.filter(i=>nodeBadge(i)).length,'Crown jewels to review']]:
    [[resources.length,'Related resources'],[resources.filter(i=>nodeBadge(i)).length,'Crown jewels'],[c.ids.filter(i=>G.nodes[i].type==='Identity').length,'Identities'],
    [c.ids.filter(i=>G.nodes[i].type==='Role scope').length,'Role scopes'],[shown.length,'Modeled paths']];
  const check=chosen&&({binding:'Verify the listener or public IP binding and retest intended connectivity.',
    identity:'Check workload dependencies before detaching the identity. Verify required operations afterward.',
    role:'Review least privilege and verify effective access, including other grants and inherited roles.',
    read:'Review read dependencies and verify remaining assignments.'})[chosen[2]];
  return `<div class="brsel">${pill('i',n.type)} <b>${esc(n.label)}</b> ${nodeBadge(start)} ${n.public?pill('med','Public entry configured'):''}
    ${openButton(null,BR.dir,'Change asset')} <button class="chip" onclick="brCsv()">Export current paths</button></div>
    <details class="hint"><summary>${esc(tenantLabel(n.tenant))} · Starting point ID</summary>${esc(n.id)}</details>
    ${c.available.length?`<div class="changeBlock"><label for="scenario">Compare a change</label>
      <select id="scenario" onchange="brSet('exclude',Number(this.value))"><option value="-1">Current configuration</option>
      ${c.available.map(i=>`<option value="${i}" ${c.excluded===i?'selected':''}>${esc(describeControl(i))}</option>`).join('')}</select>
      ${c.active?'<button class="chip" onclick="brSet(\'exclude\',-1)">Reset</button><button class="chip" onclick="impactExport()">Export comparison</button>':''}</div>`:
      '<p class="hint">No editable binding, attachment or grant in this view. Try another asset or direction.</p>'}
    ${c.active?`<div class="simulation"><strong>Simulation only · Azure is unchanged.</strong> ${esc(check)}
      <details><summary>Selected relationship and evidence</summary>${[G.nodes[chosen[0]].id,chosen[3],G.nodes[chosen[1]].id,...chosen[4]].map(x=>'<div>'+esc(x)+'</div>').join('')}</details></div>`:''}
    <div class="counts impactStats" aria-live="polite">${stats.map(([v,t])=>`<div><b>${v}</b><span>${t}</span></div>`).join('')}</div>
    ${c.partial?'<div class="note">Partial result · search limit reached. Missing paths are indeterminate.</div>':c.limited?'<div class="note">Additional relationships exist beyond the hop limit.</div>':''}
    <h3>${reverse?'Ways in':'Blast radius'} · ${c.active?'Remediation comparison':'Related resources and paths'} ${pill('med','Needs validation')}</h3>
    ${shown.length?impactMap(c,shown,reverse):'<div class="empty">No related path found within the selected limits and available evidence.</div>'}
    <p class="hint">One shortest path per destination within ${BR.depth} hops. Counts exclude the starting point. Scope membership does not establish access.</p>`;
}
