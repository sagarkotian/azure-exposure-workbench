/* Standalone review workspace. No blob uploads, tenant calls or Azure writes. */
const review=createReview(D);
const inv={q:'',sub:'',rg:'',type:'',state:'',page:0,size:50,selection:new Set(),message:'',reason:'',owner:'',
           filtered:[],pageRows:[],saved:true,active:false};
const states={crown:'Crown jewel',non:'Not a crown jewel',candidate:'Candidate',unreviewed:'Unreviewed'};
const gem='<svg class="gem" viewBox="0 0 20 18" aria-hidden="true"><path d="M5 2h10l4 5-9 10L1 7zM1 7h18M6 7l4 10 4-10-4-5z"/></svg>';
const assetBadge=state=>`<span class="classification ${state}">${state==='crown'?gem:''}${states[state]}</span>`;
const nodeBadge=i=>review.byNode.has(i)&&review.status(review.byNode.get(i))==='crown'?' '+assetBadge('crown'):'';
function entryBadge(e){
  if(e.cj==='Confirmed')return assetBadge('crown');
  if(e.confirmedScope.length)return `<span class="classification crown">${gem}${e.confirmedScope.length} in role scope</span>`;
  if(e.cj==='Yes')return assetBadge('candidate');
  if(e.cjrn)return pill('med','In scope '+e.cjrn);
  return e.cj==='No'?pill('','Non-crown asset'):'';
}
function reviewPanel(e){
  return '<h3>Asset classification</h3>'+e.direct.map(a=>`<div class="review-link"><button class="chip" onclick="openInventory(${a.index})">${esc(a.name)}</button> ${assetBadge(review.status(a))}</div>`).join('')+
    (e.confirmedScope.length?`<div class="note">Crown jewels in declared scope · ${esc(e.confirmedScope.slice(0,10).map(a=>a.name).join(', '))}. Effective access needs validation.</div>`:'');
}
function loadReviews(){
  try{inv.saved=review.load(localStorage)}
  catch(_){inv.saved=false}
}
if(dbSession){
  $('#bLink').remove();
  syncReviews(dbSession.rows);
}
else loadReviews();
if(!dbSession)window.addEventListener('storage',event=>{
  if(event.key!==review.storageKey&&event.key!==null)return;
  loadReviews();
  if(inv.saved){
    clearChoice();
    inv.message='Decisions updated in another tab.';
  }
  render();
});
function persist(){
  try{
    review.save(localStorage);
    inv.saved=true;
  }catch(_){inv.saved=false}
}
function clearChoice(){
  inv.selection.clear();inv.message='';inv.reason='';inv.owner='';
}
function resetInventory(){
  clearChoice();
  Object.assign(inv,{q:'',sub:'',rg:'',type:'',state:'',page:0});
}
function openInventory(i){
  resetInventory();
  if(i!=null){
    const a=review.assets[i];
    if(!scoped(a))return;
    inv.q=a.id; inv.sub=a.tenant+'.'+a.sub;
    if(a.identified)inv.selection.add(i);
  }
  go('i');
}
function saveReviews(){
  const payload=review.encode(F.tenant);
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}));
  link.download='crown-jewel-decisions.json';link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
async function readReviews(file){
  if(!file)return;
  const scope=F.tenant;
  try{
    if(file.size>16*1024*1024)throw Error('Review file exceeds 16 MiB.');
    const plan=review.prepare(JSON.parse(await file.text()),scope);
    if(S.v!=='i'||scope!==F.tenant)return;
    if(!plan.updates.size)throw Error('No matching asset IDs in this tenant selection.');
    if(!confirm(`Import ${plan.updates.size} decisions into this report? Matching decisions will be replaced. ${plan.skipped} unmatched or out-of-scope records will be skipped.`))return;
    if(dbSession)return await commitReviews('import',[...plan.updates.values()].map(r=>({
      ...revision(review.find(r.tenant,r.id)),status:r.status,at:r.at,reason:r.reason,owner:r.owner})),plan.skipped);
    review.apply(plan.updates);
    finishChange(`Imported ${plan.updates.size} decisions. Skipped ${plan.skipped}.`);
  }catch(error){
    inv.message=error instanceof SyntaxError?'Invalid JSON. No decisions imported.':error.message;
    if(S.v==='i')drawInventory();
  }
}
function finishChange(message){
  persist(); clearChoice();inv.message=message;render();
}
function markSelection(status){
  const rows=inv.filtered.filter(a=>a.identified&&inv.selection.has(a.index));
  if(!rows.length||rows.length!==inv.selection.size)return;
  const tenants=new Set(rows.map(a=>a.tenant));
  if(tenants.size>1&&!confirm(`Apply this change to ${rows.length} resources in ${tenants.size} tenants?`))return;
  if(dbSession)return commitReviews(status,rows.map(revision));
  review.mark(rows,status,inv.reason);
  finishChange(`${rows.length} asset${rows.length===1?'':'s'} updated · ${states[status]||'Decision cleared'}.`);
}
function inventoryCsv(){
  download('asset-inventory.csv',['Tenant','Tenant ID','Subscription','Subscription ID','Resource group','Name',
    'Type','Resource ID','Classification','Suggestion','Decision reason','Reviewed UTC','Assigned owner','Reviewer','Revision'],
    inv.filtered.map(a=>[tenantLabel(a.tenant),a.tenant,a.subscription,a.sub,a.rg,a.name,a.type,a.id,
      states[review.status(a)],a.suggestion,review.decision(a)?.reason,review.decision(a)?.at,
      reviewed.get(a.index)?.owner,reviewed.get(a.index)?.reviewer,reviewed.get(a.index)?.rev]));
}
function filterInventory(field,value){
  clearChoice();inv.page=0;inv[field]=value;
  if(field==='sub')inv.rg='';
  drawInventory();
}
function toggleSelection(i,checked){
  if(checked)inv.selection.add(i);else inv.selection.delete(i);
  updateSelection();
}
function selectAssets(all,checked){
  for(const a of (all?inv.filtered:inv.pageRows)){
    if(!a.identified)continue;
    if(checked)inv.selection.add(a.index);else inv.selection.delete(a.index);
  }
  updateSelection();
}
function updateSelection(){
  const count=inv.selection.size;
  const rows=inv.pageRows.filter(a=>a.identified);
  const checked=rows.filter(a=>inv.selection.has(a.index)).length;
  $('#checkPage').checked=checked>0&&checked===rows.length;
  $('#checkPage').indeterminate=checked>0&&checked<rows.length;
  $('#checkPage').disabled=!rows.length;
  document.querySelectorAll('[data-asset]').forEach(el=>{
    el.checked=inv.selection.has(Number(el.dataset.asset));
    el.closest('tr').classList.toggle('marked',el.checked);
  });
  $('#selectedCount').textContent=count+' selected';
  $('#allMatches').disabled=inv.filtered.filter(a=>a.identified).length===count;
  $('#clearSelection').disabled=!count;
  document.querySelectorAll('[data-review]').forEach(b=>b.disabled=!count||saving);
}
function inventoryRow(a){
  const record=review.decision(a), info=[a.location,a.app,a.owner].filter(Boolean).join(' · ');
  const group=`${esc(a.subscription)}<div class="hint">${esc(a.rg)}</div>`;
  return `<tr>
    <td><input type="checkbox" data-asset="${a.index}" aria-label="Select ${esc(a.name)}" ${a.identified?'':'disabled'} onchange="toggleSelection(${a.index},this.checked)"></td>
    <td><details><summary>${esc(a.name)}</summary><div class="hint">${esc(a.id)}<br>${esc(info)}</div></details><div class="hint">${esc(a.type)}</div></td>
    <td>${group}</td>
    ${multiT()?`<td title="${esc(a.tenant)}">${esc(tenantLabel(a.tenant))}</td>`:''}
    <td>${assetBadge(review.status(a))}</td>
    ${dbSession?`<td>${esc(reviewed.get(a.index)?.owner||'Unassigned')}</td>`:''}
    <td class="decision-info">${!a.identified?'Tenant ID unavailable':record?esc(record.reason||'Manual review')+`<div class="hint">Reviewed ${esc(record.at.slice(0,10))}</div>`:esc(a.suggestion||'—')}</td>
    <td>${a.node==null?'':openButton(a.node,'r','Ways in')}${dbSession&&a.identified?`<button class="chip" onclick="audit(${a.index})">History</button>`:''}</td>
  </tr>`;
}
function inventoryOptions(rows,field,label,format=v=>v){
  const options=new Map(rows.map(a=>[field==='sub'?a.tenant+'.'+a.sub:a[field], format(a[field],a)]));
  return `<select aria-label="${label}" id="inv-${field}" onchange="filterInventory('${field}',this.value)">
    <option value="">${label}</option>${[...options].sort((a,b)=>a[1].localeCompare(b[1])).map(([val,text])=>
      `<option value="${esc(val)}" ${inv[field]===val?'selected':''}>${esc(text)}</option>`).join('')}</select>`;
}

function drawInventory(){
  const input=$('#inventoryQuery'), active=input&&document.activeElement===input;
  const caret=active?input.selectionStart:0;
  const all=review.assets.filter(scoped);
  const sub=all.filter(a=>!inv.sub||a.tenant+'.'+a.sub===inv.sub);
  const terms=inv.q.trim().toLowerCase().split(/\s+/);
  const filtered=sub.filter(a=>(!inv.type||a.type===inv.type)&&(!inv.rg||a.rg===inv.rg)&&
    terms.every(term=>a.search.includes(term)||reviewed.get(a.index)?.owner.toLowerCase().includes(term)));
  const counts={crown:0,non:0,candidate:0,unreviewed:0};
  filtered.forEach(a=>counts[review.status(a)]++);
  inv.filtered=filtered.filter(a=>!inv.state||inv.state===review.status(a));
  const total=inv.filtered.length, pages=Math.max(1,Math.ceil(total/inv.size));
  inv.page=Math.min(inv.page,pages-1);
  const begin=inv.page*inv.size;
  inv.pageRows=inv.filtered.slice(begin,begin+inv.size);
  const decisions=review.encode(F.tenant).decisions.length;
  const eligible=inv.filtered.filter(a=>a.identified).length;
  const labels={'':'All assets',crown:'Crown jewels',non:'Not crown jewels',candidate:'Candidates',unreviewed:'Unreviewed'};
  $('#view').innerHTML=`<div class="inventory">
    <div class="inv-head">
      <div><h2>Asset inventory</h2><div class="hint">Classify collected resources for business impact. Suggestions need review.</div></div>
      <div class="inv-tools">
        ${dbSession?'<button class="chip" id="reviewHistory" onclick="audit()">Review history</button>':''}
        <input hidden type="file" id="reviewFile" accept=".json,application/json" onchange="readReviews(this.files[0]);this.value=''">
        <button class="chip" onclick="$('#reviewFile').click()">Import decisions</button>
        <button class="chip" id="exportDecisions" onclick="saveReviews()" ${decisions?'':'disabled'}>Export decisions (${decisions})</button>
      </div>
    </div>
    ${all.some(a=>!a.identified)?'<div class="note">Assets lacking a tenant ID are read-only. Include tenant.json in the raw export to enable review.</div>':''}
    <div class="inv-stats">${Object.entries(labels).map(([k,label])=>`<button class="${k}" aria-pressed="${k===inv.state}" data-state="${k}" onclick="filterInventory('state','${k}')"><b>${k?counts[k]:filtered.length}</b>${label}</button>`).join('')}</div>
    <div class="inv-filter">
      <input id="inventoryQuery" value="${esc(inv.q)}" type="search" aria-label="Search assets" placeholder="Search names, resource IDs, owners…" oninput="filterInventory('q',this.value)">
      ${inventoryOptions(all,'sub','All subscriptions',(_,a)=>a.subscription+(multiT()?' · '+tenantLabel(a.tenant):'')+' · '+a.sub.slice(0,8))}
      ${inventoryOptions(sub,'rg','All resource groups')}
      ${inventoryOptions(all,'type','All types')}
      <button class="chip" onclick="resetInventory();drawInventory()">Reset filters</button>
    </div>
    <div class="inv-box">
      <div class="inv-actions">
        <strong id="selectedCount" aria-live="polite"></strong>
        <button class="chip" id="allMatches" onclick="selectAssets(true,true)">Select all ${eligible} matches</button>
        <button class="chip" id="clearSelection" onclick="selectAssets(true,false)">Deselect</button>
        ${dbSession?`<input id="invOwner" maxlength="120" value="${esc(inv.owner)}" placeholder="Owner or team" aria-label="Assigned owner" oninput="inv.owner=this.value">
        <button class="chip" data-review="owner" onclick="markSelection('owner')">Set owner</button>`:''}
        <input id="invReason" maxlength="240" value="${esc(inv.reason)}" placeholder="Reason (optional)" aria-label="Decision reason" oninput="inv.reason=this.value">
        <button class="chip jewel" data-review="crown" onclick="markSelection('crown')">${gem} Mark crown jewel</button>
        <button class="chip" data-review="non" onclick="markSelection('non')">Not a crown jewel</button>
        <button class="chip" data-review="clear" onclick="markSelection('clear')">Clear decision</button>
      </div>
      <div class="inv-status" role="status">
        <span>${esc(inv.message)} ${dbSession?'Local SQLite · Changes recorded as '+esc(dbSession.actor):inv.saved?'Standalone file · Browser storage only. Open the Python Workbench for SQLite and history.':'Auto-save unavailable. Export decisions before closing this report.'}</span>
        ${canRevert()?'<button class="chip" id="invUndo" onclick="undoReviews()">Undo last change</button>':''}
      </div>
      <div class="inv-scroll">
        <table><thead><tr><th><input type="checkbox" id="checkPage" aria-label="Select this page" title="Select this page" onchange="selectAssets(false,this.checked)"></th>
        <th>Resource / type</th><th>Subscription / group</th>${multiT()?'<th>Tenant</th>':''}<th>Classification</th>${dbSession?'<th>Owner</th>':''}<th>Reason</th><th>Actions</th></tr></thead>
        <tbody>${inv.pageRows.map(inventoryRow).join('')}</tbody></table>
        ${total?'':'<div class="empty">No assets match. Clear the filters or check collection coverage.</div>'}
      </div>
      <div class="inv-pager"><span>${total?begin+1:0}–${Math.min(total,begin+inv.size)} of ${total} assets</span>
      <button class="chip" ${inv.page?'':'disabled'} onclick="inv.page--;drawInventory()">Previous</button>
      <button class="chip" ${inv.page+1<pages?'':'disabled'} onclick="inv.page++;drawInventory()">Next</button></div>
    </div>
  </div>`;
  updateSelection();
  if(active){const field=$('#inventoryQuery');field.focus();field.setSelectionRange(caret,caret)}
}
function inventoryMode(){
  const enabled=S.v==='i';
  if(inv.active&&!enabled)resetInventory();
  inv.active=enabled;
  $('#q').hidden=enabled;
  $('#bCsv').textContent=enabled?'Export inventory (CSV)':'Export list (CSV)';
  if(enabled)drawInventory();
  return enabled;
}
