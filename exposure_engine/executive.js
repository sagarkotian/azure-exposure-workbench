/* Each series belongs to one tenant. Show counts only for collected records. */
function trendSeries(series){
  const last=series.at(-1),prev=series.at(-2);
  const peak=Math.max(1,...series.map(p=>p.configured));
  const delta=prev?last.configured-prev.configured:0;
  const message=!prev?'One dated collection. Collect again to compare.':
    !prev.complete||!last.complete?'Partial coverage. Change unknown.':
    prev.scope!==last.scope?'Subscriptions changed. Counts are not comparable.':
    (delta>0?'+':'')+delta+' configured entries since the previous collection';
  return `<div class="series">
    <div class="seriesTitle"><b>${esc(tenantLabel(last.tenant))}</b><span>${esc(message)}</span></div>
    <div class="trendBars">${series.map(p=>{
      const stamp=p.at.slice(0,10)+' '+p.at.slice(11,19)+' UTC';
      const label=p.complete||p.configured?p.configured:'?';
      const info=stamp+' · '+label+' configured · '+p.observed+' observed reachable'+(p.complete?'':' · incomplete coverage');
      return `<div class="sample ${p.complete?'':'incomplete'}" title="${esc(info)}" aria-label="${esc(info)}" role="img">
        <span>${label}</span><i style="height:${45*p.configured/peak}px"></i><time>${esc(p.at.slice(5,10))}</time></div>`;
    }).join('')}</div>
    <small>${series.some(p=>!p.complete)?'Striped bars show partial counts. ':''}${esc(series[0].at.slice(0,10))} – ${esc(last.at.slice(0,10))} UTC</small>
  </div>`;
}
function trendView(){
  const groups=new Map();
  for(const point of D.trends.filter(scoped)){
    if(!groups.has(point.tenant))groups.set(point.tenant,[]);
    groups.get(point.tenant).push(point);
  }
  const all=[...groups.values()];
  return `<section class="trend"><h3>Configured entries over time</h3>
    ${all.length?trendSeries(all[0]):'<p>History needs a collection time and an identified tenant.</p>'}
    ${all.length>1?`<details><summary>${all.length-1} more tenant histories</summary>${all.slice(1).map(trendSeries).join('')}</details>`:''}
    </section>`;
}
function executivePath(e){
  if(e.entryNode==null)return '';
  const c=compareImpact(G,walk,e.entryNode,4,{});
  const score=i=>(nodeBadge(i)?100:0)+(G.nodes[i].type==='Key Vault'?10:0)+c.before.paths[i].length;
  const target=c.ids.sort((i,j)=>score(j)-score(i))[0];
  if(target==null)return '<p>No downstream relationship recorded.</p>';
  return `<div class="execExample">${impactPath(c.before,target,e.entryNode)}
    ${pathEvidence(c.before.via[target])} <span>${c.partial?'Partial path search. ':''}This example shows a possible path. Effective access is unverified.</span></div>`;
}
function executiveView(){
  const rows=D.ex.filter(scoped),entries=rows.filter(e=>e.cls==='exposed');
  const jewels=e=>[...e.direct.filter(a=>review.status(a)==='crown'),...e.confirmedScope];
  const confirmed=new Set(entries.flatMap(jewels));
  const observed=entries.filter(e=>e.reachability==='observed_reachable').length;
  const untested=entries.filter(e=>e.reachability==='untested').length;
  const ordered=entries.map(e=>({e,count:jewels(e).length})).sort((a,b)=>b.count-a.count||b.e.rsk-a.e.rsk);
  const top=ordered[0]?.e;
  const metrics=[[entries.length,'Configured entries'],[observed,'Observed reachable'],[untested,'Untested'],[confirmed.size,'Linked crown jewels']];
  const scope=F.tenant?tenantLabel(F.tenant):D.tenants.length===1?tenantLabel(D.tenants[0]):D.tenants.length+' tenants';
  const dates=new Set(D.trends.filter(p=>scoped(p)&&p.snapshot===D.snapshot).map(p=>p.at.slice(0,10)));
  const date=dates.size===1?'Collected '+[...dates][0]:'Report generated '+D.generated;
  const other=entries.length-observed-untested;
  const reviewCount=rows.filter(e=>e.cls==='review').length;
  const title=top?untested===entries.length?'All configured entries need reachability checks':
    observed?observed+' of '+entries.length+' configured entries observed reachable':'Review the reachability evidence':
    'No configured entry in the collected records';
  return `<div class="executive">
    <div class="scopeBar"><span>${esc(scope)} · ${esc(date)}${D.synthetic?' · Synthetic example':''}</span>${warnBar()}</div>
    <h2>${title}</h2>
    <dl class="execMetrics">${metrics.map(([v,t])=>`<div><dt>${t}</dt><dd>${v}</dd></div>`).join('')}</dl>
    <p>${other?other+' entries have failed, mixed, stale or missing observations. ':''}${reviewCount?reviewCount+' additional entries need configuration review. ':''}Linked crown jewels include confirmed assets in declared role scopes.</p>
    ${top?`<section class="execPriority"><div class="priorityHead"><div><h3>Review first</h3>
      <b>${esc(top.front||top.ip||top.host||top.fe)}</b> · ${evidenceBadge(top)}</div>
      ${top.entryNode!=null?openButton(top.entryNode,'f','Explore impact'):''}</div>
      ${executivePath(top)}</section>`:'<button class="chip" onclick="$(\'#bCov\').click()">Review collection coverage</button>'}
    <div class="execLower">${trendView()}
      <section class="priorities"><h3>Priority checks</h3>
      ${ordered.slice(0,3).map(({e,count})=>`<button onclick="openEx(${e.i})">
        <span><b>${esc(e.ip||e.host||e.fe||e.front)}</b> · ${esc(e.front)}${multiT()?' · '+esc(tenantLabel(e.tenant)):''}
        <small>${count?'Check access to '+count+' linked crown jewel'+(count===1?'':'s'):e.priv==='Privileged'?'Review privileged role assignments':e.reachability==='untested'?'Validate reachability':'Confirm the business need for public access'}</small></span>${glyph('next')}</button>`).join('')||'<p>Check the inventory and coverage before drawing conclusions.</p>'}
      </section>
    </div></div>`;
}
