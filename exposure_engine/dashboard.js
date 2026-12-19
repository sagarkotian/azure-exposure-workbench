/* Navigation and chart presentation. All counts come from the report's existing predicates. */
const paths={
  brief:'M3 3h18v14H3zM7 13v-2m5 2V7m5 6V9M12 17v4m-4 0h8',
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  globe:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2c-5 5-5 15 0 20 5-5 5-15 0-20',
  bBr:'M12 2v4m0 12v4M2 12h4m12 0h4M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  bIam:'M10 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0M2 18v-2q0-4 5-4t5 4v2M14 8h4v6m-3 0h6v6h-6z',
  bCov:'M12 2 3 6v5q0 7 9 11 9-4 9-11V6zM8 12l3 3 5-6',
  bChg:'M3 4v6h6M3 10a9 9 0 1 1 1 7M12 7v5l4 2',
  bGaps:'M12 3 2 21h20zM12 9v5m0 3v.2',
  list:'M4 6h1m4 0h11M4 12h1m4 0h11M4 18h1m4 0h11',
  flow:'M3 9h6v6H3zM15 3h6v6h-6zM15 15h6v6h-6zM9 12h3M15 6h-3v12h3',
  filter:'M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
  menu:'M3 5h18M3 12h18M3 19h18',
  more:'M5 12h.2m6.8 0h.2m6.8 0h.2',
  moon:'M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11Z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M4 20l1.5-1.5m13-13L20 4',
  next:'M9 5l7 7-7 7'
};
const glyph=name=>`<svg aria-hidden="true" class="glyph" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>`;
const toolsNav=$('#toolsNav');
for(const button of toolsNav.querySelectorAll('button'))button.insertAdjacentHTML('afterbegin',glyph(button.id));
$('.globalSearch').insertAdjacentHTML('afterbegin',glyph('search'));
$('.options summary').innerHTML=glyph('more');
$('#navToggle').innerHTML=glyph('menu');
function showNav(on){
  $('#rail').classList.toggle('visible',on);
  $('#navToggle').setAttribute('aria-expanded',String(on));
}
$('#navToggle').onclick=()=>showNav(!$('#rail').classList.contains('visible'));
document.addEventListener('click',e=>{
  if(!e.target.closest('.options')||e.target.closest('.options button'))$('.options').open=false;
  const trail=e.composedPath();
  if(trail.some(n=>n.matches?.('.it,#toolsNav button'))||(!trail.includes($('#navToggle'))&&!trail.includes($('#rail'))))showNav(false);
});
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape')return;
  if($('.options').open){$('.options').open=false;$('.options summary').focus()}
  if($('#rail').classList.contains('visible')){showNav(false);$('#navToggle').focus()}
});
function setTheme(dark){
  document.documentElement.dataset.theme=dark?'dark':'light';
  $('meta[name="theme-color"]').content=dark?'#101928':'#0B2545';
  const button=$('#theme');
  button.innerHTML=glyph(dark?'sun':'moon');
  button.title=dark?'Switch to light theme':'Switch to dark theme';
  button.setAttribute('aria-label',button.title);
}
let preference;
try{preference=localStorage.getItem('exposure_theme')}catch(_){}
setTheme(preference?preference==='dark':matchMedia('(prefers-color-scheme: dark)').matches);
$('#theme').onclick=()=>{
  setTheme(document.documentElement.dataset.theme!=='dark');
  try{localStorage.setItem('exposure_theme',document.documentElement.dataset.theme)}catch(_){}
};
function decorateRail(){
  const nav=$('#side').querySelectorAll('.nav');
  nav[0].insertAdjacentHTML('afterbegin',glyph('grid'));
  nav[1].insertAdjacentHTML('afterbegin',glyph('globe'));
  nav[3].after(toolsNav);
  for(const node of $('#side').querySelectorAll('.it,.sh')){
    if(node.tagName!=='BUTTON')node.setAttribute('role','button');
    if(node.classList.contains('sel'))node.setAttribute('aria-current','page');
    if(node.classList.contains('sh'))node.setAttribute('aria-expanded',String(!node.classList.contains('shut')));
  }
}
let filtersOpen=false;
function dashboardHead(){
  const n=[F.cls.size!==4,F.conf.size!==3,F.risk.size!==5,F.vol.size!==5,F.sd.size!==4,F.cj,F.sort].filter(Boolean).length;
  const overview=S.v==='t'&&MODE==='list';
  return `<div class="scopeBar">${crumb()}${warnBar()}</div>
    <div class="pageTools">${overview?'<h2>Overview</h2>':''}${modeBar()}
    <button id="filtersToggle" class="chip ${n?'on':''}" aria-expanded="${filtersOpen}" aria-controls="filterPanel">${glyph('filter')}Filters${n?' ('+n+')':''}</button>
    </div><div id="kpis" class="kpis"></div>`;
}
function wireDashboard(){
  const panel=$('#kpis .filters'),button=$('#filtersToggle');
  panel.id='filterPanel';panel.hidden=!filtersOpen;
  button.onclick=()=>{filtersOpen=!filtersOpen;panel.hidden=!filtersOpen;button.setAttribute('aria-expanded',String(filtersOpen))};
  for(const select of panel.querySelectorAll('select'))select.previousElementSibling.htmlFor=select.id;
  for(const b of panel.querySelectorAll('[data-k]'))b.setAttribute('aria-pressed',String(b.classList.contains('on')));
  $('#view').querySelectorAll('.seg button').forEach((b,i)=>{
    b.insertAdjacentHTML('afterbegin',glyph(i?'flow':'list'));
    b.setAttribute('aria-pressed',String(b.classList.contains('on')));
  });
  for(const el of $('#view').querySelectorAll('.tile,.crumb a')){
    el.tabIndex=0;el.setAttribute('role','button');
  }
  for(const group of document.querySelectorAll('#flow [tabindex]')){
    group.onfocus=()=>hl(group.dataset.n);
    group.onblur=()=>hl(null);
  }
}
function overviewCharts(){
  const entries=D.ex.filter(m),counts=cnt(entries);
  let offset=0;
  const parts=Object.keys(counts).map(k=>{
    const size=entries.length?100*counts[k]/entries.length:0;
    const arc=size?`<circle class="${k}" r="61" cx="76" cy="76" pathLength="100" stroke-dasharray="${size} 100" stroke-dashoffset="-${offset}"/>`:'';
    offset+=size;return arc;
  });
  const legend=Object.entries(counts).map(([k,n])=>`<li class="${k}"><i></i>${esc(CL[k])}<b>${n}</b></li>`).join('');
  const selected=D.ex.filter(scoped);
  const items=Object.keys(ATT).map(k=>({k,n:selected.filter(ATT[k].f).length})).sort((a,b)=>b.n-a.n);
  const top=Math.max(1,items[0].n);
  const row=({k,n})=>`<button class="attentionRow" onclick="setAtt('${k}')">
    <span>${esc(ATT[k].t)}</span><i aria-hidden="true"><i style="width:${100*n/top}%"></i></i><b>${n}</b>${glyph('next')}</button>`;
  const visible=Math.min(5,items.filter(item=>item.n).length);
  return `<div class="summaryGrid">
    <section class="chart"><div class="chartHead"><h3>Public entry configuration</h3></div>
    <div class="breakdown"><div class="ring"><svg viewBox="0 0 152 152" aria-hidden="true">
      <circle r="61" cx="76" cy="76"/>${parts.join('')}</svg>
      <div><strong>${entries.length}</strong><span>${entries.length===1?'entry':'entries'}</span></div></div>
      <ul>${legend}</ul></div>
    <div class="chartNote">${entries.length?'Configuration does not prove reachability.':'No matching entries. Check filters and coverage.'}</div></section>
    <section class="chart"><div class="chartHead"><h3>Needs attention</h3><span title="Counts cover the selected tenant scope. An entry can match multiple checks.">Tenant scope</span></div>
    ${visible?items.slice(0,visible).map(row).join(''):'<p class="hint">No matching entries in this tenant scope. Check coverage.</p>'}
    <details class="remaining"><summary>Show ${items.length-visible} more checks</summary>${items.slice(visible).map(row).join('')}</details></section></div>`;
}
