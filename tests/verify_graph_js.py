"""Optional cross-runtime contract check. Requires a local Node.js on PATH."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_report import graph_cases

from exposure_engine.graph import Graph


def main():
    cases, expected = [], []
    for model, start, depth in graph_cases():
        for reverse in (False, True):
            for typed in (False, True):
                labels = ["binding", "identity", "member", "read", "net", "peer", "neighbor", "role"]
                graph = dict(model)
                if typed:
                    graph["edges"] = [[a, b, labels[i % len(labels)], text, refs]
                                      for i, (a, b, _, text, refs) in enumerate(model["edges"])]
                options = dict(reverse=reverse, network=depth%2 == 1, readers=start%2 == 0,
                               max_edges=25 if start%3==0 else 10000, max_nodes=9 if depth==3 else 2000)
                cases.append([graph, start, depth, options])
                expected.append(Graph(graph).walk(start, depth, **options))
    js = (ROOT/"exposure_engine/walk.js").read_text(encoding="utf-8")
    js += """
    const cases=JSON.parse(require('fs').readFileSync(0, 'utf8'));
    process.stdout.write(JSON.stringify(cases.map(([g,i,d,o])=>indexGraph(g)(i,d,o))));
    """
    run = subprocess.run(["node", "-e", js], input=json.dumps(cases), capture_output=True, text=True,
                         timeout=30, check=True)
    actual = json.loads(run.stdout)
    if json.loads(json.dumps(expected)) != actual:
        raise AssertionError("Graph runtime mismatch")
    print(f"{len(cases)} matching Python and JavaScript graph results")


if __name__ == "__main__":
    main()
