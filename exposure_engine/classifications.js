/* Manual classification is an overlay. Never mutate graph edges or inferred access. */
function createReview(data) {
  const schema='azure-exposure.crown-jewels.v1';
  const prefix=[schema,data.cloud,data.synthetic?'demo':'private',''].join(':');
  const storageKey=prefix+'shared';
  const identity=(tenant,id)=>tenant+'|'+id;
  const assets=data.inventory;
  const byKey=new Map(), byNode=new Map();
  const names=new Map(data.subs.map(s=>[s.id,s.name]));
  const decisions=new Map();
  const dirty=new Set();
  let undo=null;
  const key=a=>identity(a.tenant,a.id);
  const find=(tenant,id)=>byKey.get(identity(tenant,id));
  const decision=a=>decisions.get(key(a));
  const status=a=>decision(a)?.status || (a.suggestion?'candidate':'unreviewed');
  for(const [i,a] of assets.entries()){
    a.index=i;
    a.subscription=names.get(a.tenant+'.'+a.sub)||a.sub;
    a.search=[a.name,a.id,a.type,a.rg,a.subscription,a.tenant,data.aliases[a.tenant],a.owner,
              a.location,a.app,a.suggestion].join(' ').toLowerCase();
    byKey.set(key(a),a);
    if(a.node!=null)byNode.set(a.node,a);
  }
  const scopeMembers=new Map();
  for(const [scope,target,type] of data.graph.edges){
    if(type!=='member'||!byNode.has(target))continue;
    const n=data.graph.nodes[scope], k=identity(n.tenant,n.id);
    if(!scopeMembers.has(k))scopeMembers.set(k,[]);
    scopeMembers.get(k).push(byNode.get(target));
  }
  function refresh(){
    const cache=new Map();
    for(const e of data.ex){
      e.originalSuggestions??=e.cjw.slice();
      e.direct=e.assetIds.map(id=>find(e.tenant,id)).filter(Boolean);
      const confirmed=e.direct.filter(a=>status(a)==='crown');
      const negative=e.direct.filter(a=>status(a)==='non');
      const pending=e.direct.filter(a=>status(a)==='candidate');
      // A group/subscription tag can suggest a path without classifying any resource.
      const hint=e.originalSuggestions.length && negative.length===0;
      e.cj=confirmed.length?'Confirmed':pending.length||hint?'Yes':negative.length?'No':'Unassessed';
      e.cjLabel={Confirmed:'Crown jewel',Yes:'Candidate',No:'Reviewed non-crown asset',Unassessed:'Unassessed'}[e.cj];
      e.cjw=confirmed.length?confirmed.map(a=>a.name+' · marked crown jewel'):
        pending.length?pending.map(a=>a.name+' · '+a.suggestion):hint?e.originalSuggestions.slice():[];
      e.cjwS=e.cjw.join('; ');
      const related=new Set();
      for(const principal of e.iam){
        const id=identity(e.tenant,principal.pr);
        if(!cache.has(id)){
          const refs=new Set();
          for(const role of principal.roles){
            for(const a of scopeMembers.get(identity(e.tenant,role.scope))||[]){
              if(status(a)==='crown'||(status(a)==='candidate'&&['Storage account','Key Vault'].includes(a.type)))refs.add(a);
            }
          }
          cache.set(id,[...refs].sort((a,b)=>Number(status(b)==='crown')-Number(status(a)==='crown')));
        }
        const refs=cache.get(id);
        principal.candidates=refs.slice(0,50).map(a=>a.node);
        principal.candidate_count=refs.length;
        for(const a of refs) related.add(a);
      }
      const scoped=[...related].filter(a=>!e.direct.includes(a));
      e.confirmedScope=scoped.filter(a=>status(a)==='crown');
      e.scopeNames=e.confirmedScope.map(a=>a.name).join('; ');
      const suggested=scoped.filter(a=>status(a)==='candidate');
      e.cjr=suggested.slice(0,10).map(a=>a.name);
      e.cjrn=suggested.length;
    }
  }
  function encode(tenant=''){
    return {schema,cloud:data.cloud,synthetic:data.synthetic,
      decisions:[...decisions.values()].filter(r=>!tenant||r.tenant===tenant)};
  }
  function decode(payload){
    if(payload?.schema!==schema||payload.cloud!==data.cloud||payload.synthetic!==data.synthetic||
       !Array.isArray(payload.decisions))throw Error('Choose a matching review file for this cloud and report mode.');
    const records=new Map();
    for(const r of payload.decisions){
      if(!r||typeof r.tenant!=='string'||r.tenant.includes('|')||typeof r.id!=='string'||!['crown','non'].includes(r.status)||
         typeof r.at!=='string'||!Number.isFinite(Date.parse(r.at))||r.at.length>40||
         typeof r.reason!=='string'||r.reason.length>240)throw Error('Invalid decision record. No changes applied.');
      if(records.has(key(r)))throw Error('Duplicate asset in review file. No changes applied.');
      if(r.owner!==undefined&&(typeof r.owner!=='string'||r.owner.length>120))throw Error('Invalid owner.');
      records.set(key(r),{tenant:r.tenant,id:r.id,status:r.status,reason:r.reason,at:r.at,
        ...(r.owner!==undefined?{owner:r.owner}:{})});
    }
    return records;
  }
  function matches(records,tenant=''){
    const updates=new Map();
    for(const [k,r] of records){
      if(byKey.get(k)?.identified&&(!tenant||tenant===r.tenant))updates.set(k,r);
    }
    return updates;
  }
  function prepare(payload,tenant=''){
    const records=decode(payload),updates=matches(records,tenant);
    return {updates,skipped:records.size-updates.size};
  }
  function apply(updates){
    if(!updates.size)return;
    undo=new Map();
    for(const [k,v] of updates){
      undo.set(k,decisions.get(k));
      dirty.add(k);
      if(v)decisions.set(k,v);else decisions.delete(k);
    }
    refresh();
  }
  function mark(rows,value,reason=''){
    if(!['crown','non','clear'].includes(value))throw Error('Invalid status');
    const at=new Date().toISOString(), updates=new Map();
    for(const a of rows){
      if(!a.identified)throw Error('A tenant ID is required for asset decisions.');
      updates.set(key(a),value==='clear'?null:{tenant:a.tenant,id:a.id,status:value,
        reason:reason.trim().slice(0,240),at});
    }
    apply(updates);
  }
  function canUndo(tenant=''){
    return !!undo&&(!tenant||[...undo.keys()].every(k=>k.startsWith(tenant+'|')));
  }
  function revert(tenant=''){if(canUndo(tenant)){apply(undo);undo=null}}
  function replaceVisible(records){
    decisions.clear();
    for(const [k,r] of matches(records))decisions.set(k,r);
    dirty.clear();undo=null;refresh();
  }
  function write(storage,records){
    storage.setItem(storageKey,JSON.stringify({schema,cloud:data.cloud,synthetic:data.synthetic,
      decisions:[...records.values()]}));
  }
  function read(storage){
    const saved=storage.getItem(storageKey);
    if(saved!==null)return decode(JSON.parse(saved));
    // Upgrade old snapshot keys once. An empty shared store is an intentional clear.
    const legacy=new Map();
    for(let i=0;i<storage.length;i++){
      const name=storage.key(i);
      if(!name?.startsWith(prefix)||!/^[a-f0-9]{64}$/.test(name.slice(prefix.length)))continue;
      for(const [k,r] of decode(JSON.parse(storage.getItem(name)))){
        if(!legacy.has(k)||Date.parse(r.at)>Date.parse(legacy.get(k).at))legacy.set(k,r);
      }
    }
    return legacy;
  }
  function load(storage){
    if(dirty.size)return false;
    const records=read(storage);
    if(records.size||decisions.size||undo)replaceVisible(records);
    if(records.size&&storage.getItem(storageKey)===null)write(storage,records);
    return true;
  }
  function save(storage){
    // Patch only edited IDs. A partial report has no authority to remove absent assets.
    const records=read(storage);
    for(const k of dirty){
      if(decisions.has(k))records.set(k,decisions.get(k));
      else records.delete(k);
    }
    write(storage,records);
    dirty.clear();
  }
  function committed(rows){
    for(const r of rows){
      const a=assets[r.index];
      if(r.status)decisions.set(key(a),{tenant:a.tenant,id:a.id,status:r.status,reason:r.reason,at:r.at,owner:r.owner});
      else decisions.delete(key(a));
    }
    refresh();
  }
  refresh();
  return {assets,byNode,find,status,decision,mark,encode,prepare,apply,revert,
    canUndo,storageKey,load,save,committed};
}
