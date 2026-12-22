"""Regression scenarios for the executive view and local relationship comparisons."""
import argparse

from browser_m2 import browser

from exposure_engine.report import document
from exposure_engine.workbench import load_model

CHECKS = r"""
function check(v,label){if(!v)throw Error(label);completed.push(label)}
try{
  const graphBefore=JSON.stringify(G);
  const metric=()=>[...document.querySelectorAll('.execMetrics dd')].map(n=>n.textContent).join(',');
  F.q='nonsense';
  $('#execNav').click();
  check(metric()==='2,0,2,0'&&$('#q').hidden&&$('#bCsv').hidden,'summary independent of analysis filters');
  check($('.execExample').textContent.includes('kv-lab')&&$('.execExample').textContent.includes('mi-reporting'),'scoped example');
  check($('.trend').textContent.includes('Change unknown')&&document.querySelectorAll('.incomplete').length===2,'partial coverage');
  const series=D.trends.map(p=>({...p,complete:true}));
  series[0].configured=1;
  check(trendSeries(series).includes('+1 configured'),'comparable collections');
  series[0].scope='other';
  check(trendSeries(series).includes('not comparable'),'scope changed');
  series[1].complete=false;series[1].configured=0;
  check(trendSeries(series).includes('>?<')&&!trendSeries(series).includes('-1 configured'),'failed collection is not zero');
  check(evidenceBadge({reachability:'observed_reachable'}).includes('Observed reachable'),'observed');
  check(evidenceBadge({reachability:'mixed'}).includes('signalReview'),'mixed');
  check(evidenceBadge({reachability:'stale'}).includes('signalReview'),'stale');
  const vault=G.nodes.findIndex(n=>n.label==='kv-lab');
  review.mark([review.byNode.get(vault)],'crown');
  render();
  check(metric()==='2,0,2,1','manual decisions only');
  $('.priorityHead button').click();
  const entry=D.ex.find(e=>e.ip==='192.0.2.11').entryNode;
  check(BR.node===entry&&$('.mapNode .classification.crown'),'start at public entry');
  const nodes=()=>[...document.querySelectorAll('.mapNode')];
  const links=()=>[...document.querySelectorAll('.mapLink')];
  check(nodes().length===8&&new Set(nodes().map(n=>n.dataset.node)).size===8,'one node per asset');
  check(links().length===7&&new Set(links().map(l=>l.dataset.edge)).size===7,'one line per relationship');
  const chooseKind=kind=>impactResult().available.find(i=>G.edges[i][2]===kind);
  check($('.mapLink.ev-confirmed')&&$('.mapLink.ev-assumed')&&$('.mapLegend .ev-assumed'),'line evidence');
  const binding=G.edges[chooseKind('binding')],refs=binding[4];
  binding[4]=[];
  check(edgeEvidence(chooseKind('binding')).level==='missing'&&pathSummary(impactResult().before.via[vault])==='Missing evidence','missing source overrides assumptions');
  binding[4]=refs;
  const row=D.ex.find(x=>x.entryNode===entry),original=row.reachability;
  for(const status of ['observed_reachable','observed_failure','stale','mixed','untested']){
    row.reachability=status;
    const summary=pathConfidence([entry,binding[1]],[chooseKind('binding')]);
    check(summary.includes(reachLabel(row))&&summary.includes('Workload compromise unverified')&&
      summary.includes('tested origin')===status.startsWith('observed_'),'scope '+status);
  }
  row.reachability=original;
  const select=$('#scenario');
  select.value=chooseKind('role');select.dispatchEvent(new Event('change'));
  check($('.simulation')&&$('.mapLink.cut .cross'),'simulated relationship');
  check($('.mapNode.removed[data-node="'+vault+'"]')&&$('.mapNode.retained').textContent.includes('reports'),'named resources');
  check(links().filter(l=>l.matches('.retained')).length===2&&links().filter(l=>l.matches('.removed')).length===4,'surviving trunk and interrupted branches');
  check($('.mapLink[data-edge="'+chooseKind('identity')+'"]').matches('.retained'),'upstream identity still connected');
  check(impactResult().status.get(vault)==='removed'&&$('.impactStats').textContent.includes('4Paths interrupted'),'role comparison');
  $('.mapNode.retained').click();
  check($('#mapDetail').textContent.includes('Path retained'),'retained path selectable');
  $('.mapNode[data-node="'+vault+'"]').click();
  check($('.mapNode.mutedPath')&&$('#mapDetail').textContent.includes('No remaining modeled path')&&
        $('#mapDetail').textContent.includes('role_assignments.csv'),'cut path evidence');
  check($('.pathConfidence .ev-confirmed').textContent.includes('Identity attached')&&
    $('.pathConfidence .ev-assumed').textContent.includes('Scope may')&&
    $('.pathConfidence .ev-missing').textContent.includes('Key Vault data access unverified'),'vault evidence');
  $('.traceHeading button').click();
  check(!$('.mutedPath')&&!$('.mapNode[aria-pressed=true]'),'clear highlight');
  $('.mapZoom button:last-child').click();
  check(parseInt($('#mapScale').textContent)>100,'zoom in');
  $('#mapScale').click();
  check($('#mapScroll').scrollWidth<=$('#mapScroll').clientWidth,'fit map');
  let csv;
  const save=download;
  download=(n,h,rows)=>csv=rows;
  impactExport();download=save;
  check(csv.some(r=>r[3]===G.nodes[vault].id&&r[5]&&!r[6]&&r[7].includes('role_assignments')),'before and after export');
  $('.changeBlock button').click();
  check(!$('.simulation')&&impactResult().before.paths[vault],'reset');
  brSet('exclude',chooseKind('identity'));
  check(impactResult().status.get(vault)==='removed','attachment removal');
  brSet('depth',1);
  check(!impactResult().active&&!$('#mbox').textContent.includes('kv-lab'),'changing limits clears simulation');
  brSet('exclude',chooseKind('binding'));
  check(!impactResult().after.paths[G.edges[BR.exclude][1]],'binding removal');
  brSet('depth',4);brOpen(vault,'r');
  brSet('exclude',chooseKind('role'));
  check(impactResult().status.get(entry)==='removed'&&$('.mapNode').textContent.includes('Public entry'),'reverse direction');
  selectImpact(entry);
  check($('.pathConfidence').textContent.includes('Reachability')&&$('.pathConfidence').textContent.includes('Key Vault'),'reverse evidence');
  check(JSON.stringify(G)===graphBefore,'unchanged source');
  brClose();go('t');
  check(!$('#q').hidden&&!$('#bCsv').hidden,'analysis controls restored');
  const graph={nodes:Array.from({length:5},(_,i)=>({tenant:i===4?'b':'a'})),
    edges:[[0,1,'binding'],[0,2,'binding'],[1,3,'role'],[2,3,'role'],[0,4,'binding']]};
  const traverse=indexGraph(graph);
  const c=compareImpact(graph,traverse,0,3,{},2);
  check(c.status.get(3)==='alternate'&&c.after.paths[3].join()==='0,2,3','alternate route');
  check(!c.status.has(4),'tenant boundary');
  const limited=compareImpact(graph,traverse,0,3,{max_edges:3},0);
  check(limited.partial&&limited.status.get(1)==='unknown','cutoff cannot prove removal');
  check(!compareImpact(graph,traverse,0,3,{},4).active,'unrelated change ignored');
  graph.edges[3][2]='read';
  check(compareImpact(graph,indexGraph(graph),0,3,{},2).status.get(3)==='removed','reader excluded');
  check(compareImpact(graph,indexGraph(graph),0,3,{readers:true},2).status.get(3)==='alternate','reader included');
  D.ex=[];D.subs=[];D.trends=[];go('e');
  check($('.executive h2').textContent.includes('No configured')&&$('.trend').textContent.includes('collection time'),'empty snapshot');
  $('.executive button').click();
  check($('#mbox').textContent.includes('publicips'),'coverage drilldown');
}catch(e){err.push(e.message+' '+e.stack)}
"""

BRANCHES = r"""
function check(v,label){if(!v)throw Error(label);completed.push(label)}
try{
  brOpen(D.ex.find(e=>e.ip==='192.0.2.11').entryNode);
  const cut=impactResult().available.find(i=>G.edges[i][2]==='role');
  brSet('exclude',cut);
  const vault=G.nodes.findIndex(n=>n.label==='kv-lab');
  const target=$('.mapNode[data-node="'+vault+'"]');
  check(target.matches('.alternate')&&$('.mapLink.alternate')&&$('.mapLink.cut'),'remaining route and interrupted edge');
  check(document.querySelectorAll('.mapNode[data-node="'+vault+'"]').length===1,'rejoined destination appears once');
  target.click();
  check($('#mapDetail').textContent.includes('mi-reporting')&&$('#mapDetail').textContent.includes('mi-fallback')&&
        $('#mapDetail').textContent.includes('After'),'both explanations for selected destination');
  check(document.querySelectorAll('.pathConfidence').length===2,'separate confidence for alternate path');
  check(!$('.mapLink.cut.mutedPath')&&!$('.mapLink.alternate.mutedPath'),'both branches highlighted');
  const pages=$('.mapTools select');
  check(pages.options.length>1,'large graph has ranges');
  pages.selectedIndex=1;pages.dispatchEvent(new Event('change'));
  check($('.mapLink.cut')&&$('.mapNode.alternate')&&document.activeElement===$('#mapScroll'),'cut retained across ranges');
  check(!$('.mapNode[data-node="'+vault+'"]')&&$('.mapScene').textContent.includes('test-store'),'next destinations');
}catch(e){err.push(e.message+' '+e.stack)}
"""


def branch_fixture():
    data = load_model()
    nodes, edges = data['graph']['nodes'], data['graph']['edges']
    vm, principal, *_ = next(e for e in edges if e[2]=='identity' and nodes[e[0]]['label']=='reports')
    scope = next(e[1] for e in edges if e[0]==principal and e[2]=='role')
    alternate = len(nodes)
    nodes.append(dict(nodes[principal], id='other-principal', label='mi-fallback'))
    edges.extend([[vm, alternate, 'identity', 'Uses identity', ['fixture']],
                  [alternate, scope, 'role', 'Contributor', ['fixture']]])
    for n in range(18):
        edges.append([scope, len(nodes), 'member', 'In scope', ['fixture']])
        nodes.append(dict(tenant=nodes[vm]['tenant'], type='Storage account', label=f'test-store-{n}', id=f'store/{n}'))
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    binary = parser.parse_args().binary
    browser(CHECKS, document(load_model()), binary, 1280)
    browser(BRANCHES, document(branch_fixture()), binary, 1280)
