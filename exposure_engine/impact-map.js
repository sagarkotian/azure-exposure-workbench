/* Draw each graph node and recorded edge once, even when several paths share them.
   Keep original depths as anchors so changing a scenario does not move the trunk. */
const mapPageSize=12;
let impactView;
function mapSlice(c,shown,start,reverse,page){
  const ends=new Set(shown.slice(page*mapPageSize,(page+1)*mapPageSize));
  if(c.active)ends.add(G.edges[c.excluded][reverse?0:1]);
  const ids=new Set([start]),links=new Map(),traces=[];
  // Include the route to every intermediate node in each snapshot. A downstream
  // interruption must not turn a surviving upstream connection into a broken one.
  const pending=new Set(ends);
  for(const i of pending){
    for(const result of c.active?[c.before,c.after]:[c.before]){
      const nodes=result.paths[i],edges=result.via[i];
      if(!nodes)continue;
      if(result===c.before||c.status.get(i)!=='retained')traces.push({nodes,edges});
      for(const id of nodes){
        ids.add(id);
        if(id!==start)pending.add(id);
      }
      for(const idx of edges){
        if(!links.has(idx))links.set(idx,{idx,before:false,after:false});
        links.get(idx)[result===c.before?'before':'after']=true;
      }
    }
  }
  const layers=[];
  for(const id of ids){
    const d=(c.before.paths[id]||c.after.paths[id]).length-1;
    (layers[d]??=[]).push(id);
  }
  if(reverse)layers.reverse();
  const order=new Map();
  layers.forEach((col,j)=>col?.forEach(id=>order.set(id,j)));
  const pairs=new Map();
  for(const link of links.values()){
    const {idx,before,after}=link,[a,b]=G.edges[idx],key=a+'-'+b;
    const state=idx===c.excluded?'cut':!c.active?'related':!before?'alternate':
      after?'retained':c.partial?'unknown':'removed';
    const parallel=pairs.get(key)||[];
    Object.assign(link,{a,b,state,parallel,skip:order.get(b)!==order.get(a)+1});
    parallel.push(idx);pairs.set(key,parallel);
  }
  return {layers,links:[...links.values()],traces};
}
const mapStates={related:'Related',retained:'Remains',alternate:'Alternate route',removed:'Interrupted',cut:'Simulated cut',unknown:'Indeterminate',origin:'Starting point'};
const mapIcons={
  'Public entry':'globe','VM':'monitor','Identity':'bIam','Role scope':'bCov',
  'Key Vault':'vault','Storage account':'storage','Network context':'flow','Peered context':'flow'
};
Object.assign(paths,{
  monitor:'M3 4h18v13H3zM12 17v4m-4 0h8',
  vault:'M3 3h18v18H3zM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0M5 8h1m-1 8h1m12-8v8',
  storage:'M4 6c0-5 16-5 16 0S4 11 4 6v12c0 5 16 5 16 0V6M4 12c0 5 16 5 16 0',
  resource:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10'
});
function mapScene(view){
  const {c,slice,start}=view,{layers,links}=slice;
  const width=158,height=70,gap=76,step=height+12,pad=12;
  const W=2*pad+layers.length*(width+gap)-gap;
  const rows=Math.max(1,...layers.map(col=>col?.length||0));
  const lanes=links.filter(e=>e.skip).length,top=lanes?20+lanes*17:0;
  const H=top+Math.max(190,rows*step+2*pad-12);
  const pos=new Map();
  layers.forEach((col,j)=>col.forEach((id,k)=>pos.set(id,{
    x:pad+j*(width+gap),y:Math.round((H+top-height)/2+(k-(col.length-1)/2)*step)
  })));
  let lane=0;
  const wires=links.map(({idx,a,b,state,parallel,skip})=>{
    const from=pos.get(a),to=pos.get(b);
    const offset=(parallel.indexOf(idx)-(parallel.length-1)/2)*32;
    const x=from.x+width,y=from.y+height/2+offset,u=to.x,v=to.y+height/2+offset;
    const laneY=14+17*lane;
    const d=skip?`M${x} ${y}H${x+12}V${laneY}H${u-12}V${v}H${u}`:
      `M${x} ${y}C${x+gap*.55} ${y} ${u-gap*.55} ${v} ${u} ${v}`;
    if(skip)lane++;
    const mx=(x+u)/2,my=skip?laneY:(y+v)/2;
    const label=G.edges[idx][3],cut=state==='cut';
    const key=G.edges[idx][2];
    const {level}=edgeEvidence(idx);
    const caption=level==='missing'?'Unknown':level==='assumed'?'Possible':({binding:'Bound to',identity:'Attached',read:'Reader',role:label.length<=12?label:'Role'})[key];
    const single=!skip&&y===v&&parallel.length===1&&links.filter(e=>e.a===a||e.b===b).length===1;
    return `<g class="mapLink ${state} ev-${level}" data-edge="${idx}"><title>${evidenceNames[level]} · ${esc(label)} · ${mapStates[state]}</title>
      <path class="wire" d="${d}"/><path class="tip" d="M${u-8} ${v-4}l8 4-8 4z"/>
      ${single&&caption?`<text x="${mx}" y="${my-15}">${esc(caption)}</text>`:''}
      ${cut?`<g transform="translate(${mx} ${my})"><circle r="10"/><path class="cross" d="M-4 -4L4 4M-4 4L4 -4"/></g>`:''}</g>`;
  }).join('');
  const nodes=[...pos].map(([id,{x,y}])=>{
    const n=G.nodes[id],state=id===start?'origin':c.status.get(id)||'alternate';
    const name=id===start?n.label:c.label(id);
    const badge=nodeBadge(id);
    const status=state==='origin'?'Starting point':c.active?mapStates[state]:
      pathSummary(c.before.via[id]);
    return `<button class="mapNode ${state}" data-node="${id}" aria-pressed="false"
      style="left:${x}px;top:${y}px;width:${width}px;height:${height}px"
      title="${esc(name+' · '+n.id)}" onclick="selectImpact(${id})">
      <span>${glyph(mapIcons[n.type]||'resource')}${esc(n.type)}${badge?`<span class="classification crown" aria-label="Crown jewel">${gem}</span>`:''}</span>
      <b translate="no">${esc(name)}</b><small>${esc(status)}</small></button>`;
  }).join('');
  return `<div class="mapScene" style="width:${W}px;height:${H}px">
    <svg width="${W}" height="${H}" aria-hidden="true">${wires}</svg>${nodes}</div>`;
}
function markTrace(id){
  const scene=$('.mapScene');
  if(!scene)return;
  const trace=impactView.slice.traces.filter(t=>t.nodes.includes(id));
  const nodes=new Set(trace.flatMap(t=>t.nodes)),edges=new Set(trace.flatMap(t=>t.edges));
  for(const el of scene.querySelectorAll('[data-node]'))
    el.classList.toggle('mutedPath',trace.length>0&&!nodes.has(+el.dataset.node));
  for(const el of scene.querySelectorAll('[data-edge]'))
    el.classList.toggle('mutedPath',trace.length>0&&!edges.has(+el.dataset.edge));
}
function selectImpact(id){
  const view=impactView,{c,reverse,start}=view;
  if(id===view.focus)id=null;
  view.focus=id;
  markTrace(id);
  for(const b of document.querySelectorAll('.mapNode'))b.setAttribute('aria-pressed',String(id===+b.dataset.node));
  const detail=$('#mapDetail');
  if(id==null){detail.innerHTML='Select a resource to see path confidence and missing evidence.';return}
  const proof=(result,title)=>{
    const order=arr=>reverse?arr.slice().reverse():arr;
    const ids=order(result.paths[id]),edges=order(result.via[id]);
    const label=ids.map(k=>G.nodes[k].label).join(' → ');
    return `<div><b>${title}</b> ${esc(label)} ${edges.length?pathConfidence(ids,edges):''}
      <details><summary>Evidence and IDs</summary>${ids.map((k,j)=>{
        const edge=G.edges[edges[j]];
        return `<div>${esc(G.nodes[k].id)}</div>${edge?`<b>${esc(edge[2]==='identity'?'Identity attached':edge[3])}</b> · ${evidenceNames[edgeEvidence(edges[j]).level]} · ${esc(edgeSources(edges[j]).join(', '))}`:''}`;
      }).join('')}</details></div>`;
  };
  const state=c.status.get(id),changed=c.active&&!!state&&state!=='retained';
  const after=state==='unknown'?'Search limit reached. Impact is unknown.':
    'No remaining modeled path within '+BR.depth+' hops.';
  detail.innerHTML=`<div class="traceHeading"><b>${esc(G.nodes[id].label)}</b> ${nodeBadge(id)} ${esc(stateLabel[state]||(id===start?'Starting point':'Partial result'))}
    <button class="chip" onclick="clearImpact()">Clear highlight</button></div>
    ${c.before.paths[id]?proof(c.before,changed?'Before':'Current'):proof(c.after,'Alternate path')}
    ${changed?c.after.paths[id]?proof(c.after,'After'):`<div><b>After</b> ${after}</div>`:''}`;
  detail.scrollIntoView({block:'nearest'});
}
function clearImpact(){
  const node=$('.mapNode[aria-pressed="true"]');
  selectImpact(null);
  node?.focus();
  markTrace(null);
}
function mapPage(page){
  BR.page=page;
  brRender();
  $('#mapScroll').focus();
}
function zoomImpact(step){
  const scene=$('.mapScene'),box=$('#mapScroll');
  const fit=Math.min(1,(box.clientWidth-4)/scene.offsetWidth);
  const zoom=step===0?fit:Math.max(Math.min(.6,fit),Math.min(2,(Number(scene.style.zoom)||1)+step));
  scene.style.zoom=zoom;
  $('#mapScale').textContent=Math.round(zoom*100)+'%';
}
function wireImpact(){
  const scene=$('.mapScene');
  if(!scene)return;
  const fit=$('#mapScroll').clientWidth/scene.offsetWidth;
  if(fit>.8)zoomImpact(0);
  scene.addEventListener('focusin',ev=>{
    if(impactView.focus==null&&ev.target.matches('.mapNode:focus-visible'))markTrace(+ev.target.dataset.node);
  });
  scene.addEventListener('focusout',()=>{if(impactView.focus==null)markTrace(null)});
  scene.addEventListener('pointerover',ev=>{
    const node=ev.target.closest('.mapNode');
    if(node&&impactView.focus==null)markTrace(+node.dataset.node);
  });
  scene.addEventListener('pointerout',ev=>{
    if(!ev.target.closest('.mapNode')||impactView.focus!=null)return;
    if(!ev.target.closest('.mapNode').contains(ev.relatedTarget))markTrace(null);
  });
}
function impactMap(c,shown,reverse){
  const page=Math.min(BR.page||0,Math.floor((shown.length-1)/mapPageSize)),start=BR.node;
  const slice=mapSlice(c,shown,start,reverse,page);
  impactView={c,reverse,start,slice,focus:null};
  const legend=c.active?['retained','cut','removed','alternate','unknown']:[];
  const levels=new Set(slice.links.map(l=>edgeEvidence(l.idx).level));
  const paging=shown.length>mapPageSize;
  return `<section class="impactMap" aria-label="Blast radius graph">
    <div class="mapTools">
      <div class="mapLegend">${c.active?'':Object.keys(evidenceNames).filter(k=>levels.has(k)).map(k=>
        `<span class="ev-${k}"><i aria-hidden="true"></i>${evidenceNames[k]}</span>`).join('')}${legend.filter(s=>slice.links.some(l=>l.state===s)).map(s=>
        `<span class="${s}"><i aria-hidden="true"></i>${mapStates[s]}</span>`).join('')}</div>
      ${paging?`<label>Destinations <select aria-label="Destination range" onchange="mapPage(+this.value)">
        ${Array.from({length:Math.ceil(shown.length/mapPageSize)},(_,j)=>`<option value="${j}" ${j===page?'selected':''}>${j*mapPageSize+1}–${Math.min(shown.length,(j+1)*mapPageSize)} of ${shown.length}</option>`).join('')}
        </select></label>`:''}
      <div class="mapZoom"><button aria-label="Zoom out" onclick="zoomImpact(-.15)">−</button>
      <button id="mapScale" title="Fit graph" aria-label="Fit graph" onclick="zoomImpact(0)">100%</button>
      <button aria-label="Zoom in" onclick="zoomImpact(.15)">+</button></div>
    </div>
    <div id="mapScroll" tabindex="0" role="region" aria-label="Relationship graph. Select a node to inspect its path.">${mapScene(impactView)}</div>
    <div id="mapDetail" aria-live="polite">Select a resource to see path confidence and missing evidence.</div>
  </section>`;
}
