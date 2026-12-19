/* Same bounded evidence traversal as graph.py. Node tests compare both implementations. */
function indexGraph(graph) {
  const adj = [new Map(), new Map()];
  graph.edges.forEach(([a, b, kind], index) => {
    if (graph.nodes[a].tenant !== graph.nodes[b].tenant) return;
    for (const [map, source, target] of [[adj[0], a, b], [adj[1], b, a]]) {
      if (!map.has(source)) map.set(source, []);
      map.get(source).push([target, kind, index]);
    }
  });
  return function walk(start, depth=3, {reverse=false, network=false, readers=false,
                                         max_nodes=2000, max_edges=10000, excluded=-1}={}) {
    if (!Number.isInteger(start) || !graph.nodes[start] || !Number.isInteger(depth) ||
        depth<1 || depth>5 || max_nodes<1 || max_edges<1) throw Error('Invalid traversal parameters');
    const paths = {[start]: [start]}, via = {[start]: []};
    const result = {paths, via, truncated:false, boundary:false};
    const queue = [start];
    let count=1, scans=0, boundary=false;
    for (let cursor=0; cursor<queue.length; cursor++) {
      const source = queue[cursor];
      for (const [target, kind, idx] of adj[+reverse].get(source)||[]) {
        if (++scans>max_edges) return {...result,truncated:true};
        if (idx===excluded) continue;
        const terminal = kind==='member' || kind==='neighbor';
        if (reverse && terminal && source!==start) continue;
        if (['net','peer','neighbor'].includes(kind) && !network) continue;
        if (kind==='read' && !readers) continue;
        if (paths[target]) continue;
        if (paths[source].length>depth) {boundary=true;continue;}
        if (count>=max_nodes) return {...result,truncated:true};
        count++;
        paths[target]=[...paths[source],target];
        via[target]=[...via[source],idx];
        if (reverse || !terminal) queue.push(target);
      }
    }
    result.boundary=boundary;
    return result;
  };
}
