/* The loopback Workbench is authoritative. A standalone file has no database session. */
const dbSession=D.workbench;
const reviewed=new Map();
let undoRows=[],saving=false;
function syncReviews(rows){
  for(const row of rows)reviewed.set(row.index,row);
  review.committed(rows);
}
function revision(a){
  return {index:a.index,rev:reviewed.get(a.index)?.rev||0};
}
function canRevert(){
  return dbSession?undoRows.length>0&&undoRows.every(r=>scoped(review.assets[r.index])):review.canUndo(F.tenant);
}
function undoReviews(){
  if(!canRevert())return;
  if(dbSession)return commitReviews('undo',undoRows);
  review.revert(F.tenant);finishChange('Last change undone.');
}
async function localRequest(endpoint,payload){
  let response,result;
  try{
    response=await fetch(location.pathname+'/'+endpoint,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(payload),cache:'no-store',redirect:'error'});
    result=await response.json();
  }catch(_){throw Error('Workbench disconnected. Reopen it to check the last saved state.')}
  if(!response.ok)throw Error(result.error||'Request refused. Reopen the Workbench.');
  return result;
}
async function commitReviews(action,rows,skipped=0){
  if(saving)return;
  const payload={action,rows,reason:inv.reason};
  const owner=inv.owner.trim();
  if(action==='owner'&&!owner&&!confirm('Remove the assigned owner from the selected assets?'))return;
  if(action==='owner'||(owner&&['crown','non'].includes(action)))payload.owner=owner;
  saving=true;inv.message='Saving…';drawInventory();
  try{
    const {changed}=await localRequest('change',payload);
    syncReviews(changed);
    undoRows=action==='undo'?[]:changed.map(({index,rev})=>({index,rev}));
    clearChoice();
    inv.message=(action==='import'?'Imported '+changed.length+' · Skipped '+skipped:
      action==='undo'?'Reversed '+changed.length+' changes':'Saved '+changed.length+' changes')+'.';
  }catch(error){inv.message=error.message}
  finally{saving=false;render()}
}
function displayState(item){
  return [states[item.status]||'No manual decision',item.owner||'Unassigned'].join(' · ');
}
async function audit(index=null,before=null){
  const tenant=F.tenant;
  const title=index===null?'Review history':'History · '+review.assets[index].name;
  try{
    const {events,more}=await localRequest('history',{index,tenant,...(before?{before}:{})});
    if(tenant!==F.tenant||S.v!=='i')return;
    const labels={owner:'Owner change',clear:'Clear decision',undo:'Undo',import:'Import',...states};
    const rows=events.map(e=>{
      const a=review.assets[e.index];
      return [esc(e.time.replace('T',' ').slice(0,19))+'<br>'+esc(e.actor),
        '<details><summary>'+esc(a.name)+'</summary>'+esc(a.tenant)+'<br>'+esc(a.id)+'</details>',
        esc(labels[e.action]),esc(displayState(e.before)),esc(displayState(e.after)),
        esc(e.reason||'—')+'<details><summary>Revision '+e.rev+'</summary>Batch '+esc(e.batch)+
        '<br>Snapshot '+esc(e.snapshot)+'<br>Decision date '+esc(e.after.at||'—')+'</details>'];
    });
    const paging=(before?'<button class="chip" onclick="audit('+index+')">Latest</button> ':'')+
      (more?'<button class="chip" onclick="audit('+index+','+events.at(-1).rev+')">Older changes</button>':'');
    showPanel(title,'<div class="audit"><p>Local account and UTC time · Assets in the current inventory</p>'+
      (rows.length?table(['Time / actor','Resource','Action','Previous decision / owner','New decision / owner','Reason / record'],rows):
        '<p>No changes recorded.</p>')+paging+'</div>');
  }catch(error){showPanel(title,'<p>'+esc(error.message)+'</p>')}
}
