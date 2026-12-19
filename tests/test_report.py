"""M2 contract, bounded graph and portable report acceptance tests."""
import csv
import json
import random
import tempfile
import unittest
from pathlib import Path

from exposure_engine import analyze
from exposure_engine.__main__ import export
from exposure_engine.demo import PRINCIPAL, TENANT, demo
from exposure_engine.graph import Graph


def graph_cases():
    for seed in range(100):
        rand = random.Random(seed)
        size = rand.randint(3, 20)
        edges = [[u, v, "binding", "", []] for u in range(size) for v in range(size)
                 if rand.random() < (0.6 if seed % 7 == 0 else 0.12)]
        graph = {"nodes": [dict(tenant=TENANT, label=str(i)) for i in range(size)], "edges": edges}
        yield graph, rand.randrange(size), rand.randint(1, 5)


class Traversal(unittest.TestCase):
    def test_forward_and_reverse_against_exhaustive_oracle(self):
        for model, start, depth in graph_cases():
            for reverse in [False, True]:
                expected = {start}
                for _ in range(depth):
                    expected |= {edge[not reverse] for edge in model["edges"] if edge[reverse] in expected}
                result = Graph(model).walk(start, depth, reverse=reverse)
                self.assertEqual(set(result["paths"]), expected)
                for target, route in result["paths"].items():
                    self.assertEqual(route[0], start)
                    self.assertEqual(route[-1], target)
                    self.assertLessEqual(len(route), depth + 1)

    def test_limits_and_tenant_isolation(self):
        model = {"nodes": [dict(tenant=TENANT)] * 6 + [dict(tenant="second")],
                 "edges": [[0, i, "binding", "", []] for i in range(1, 7)]}
        graph = Graph(model)
        self.assertNotIn(6, graph.walk(0)["paths"])
        self.assertTrue(graph.walk(0, max_nodes=2)["truncated"])
        self.assertEqual(len(graph.walk(0, max_edges=2)["paths"]), 3)
        with self.assertRaises(ValueError):
            graph.walk(0, depth=99)

    def test_scope_does_not_authorize_further_hops(self):
        model = {"nodes": [dict(tenant=TENANT)] * 6,
                 "edges": [[i, i+1, kind, "", []] for i, kind in
                           enumerate(["identity", "role", "member", "identity", "role"])]}
        graph = Graph(model)
        self.assertEqual(set(graph.walk(0, 5)["paths"]), {0, 1, 2, 3})
        self.assertNotIn(0, graph.walk(5, 5, reverse=True)["paths"])
        self.assertIn(0, graph.walk(3, 5, reverse=True)["paths"])


class PortableReport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = demo(self.root / "run")
        self.out = self.root / "out"

    def render(self, previous=None):
        export(self.out, analyze(self.root / "run"), previous, synthetic=True)
        self.html = (self.out / "Azure_Tenant_Exposure_Map.html").read_text(encoding="utf-8")
        return json.JSONDecoder().raw_decode(self.html.split("const D=", 1)[1])[0]

    def rows(self, name):
        with (self.out / "combined" / (name + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_raw_to_ui_and_csv(self):
        d = self.render()
        self.assertEqual(len(d["ex"]), 3)
        self.assertEqual(len(d["subs"][0]["rgs"]), 2)
        self.assertIn("Flow diagram", self.html)
        report = next(e for e in d["ex"] if e["ip"] == "192.0.2.11")
        self.assertEqual(report["iam"][0]["pr"], PRINCIPAL)
        self.assertEqual(report["reachability"], "untested")
        self.assertEqual(len(self.rows("Exposure_List")), 3)
        self.assertEqual(len(self.rows("Backend_Detail")), 2)
        self.assertEqual(len(self.rows("IAM_Attack_Paths")), 1)
        self.assertEqual(len(self.rows("Data_Store_Exposure")), 2)
        self.assertNotIn("reads data", self.html)
        self.assertEqual(len(list((self.out/"combined").glob("*.csv"))), 11)
        graph = Graph(d["graph"])
        nodes = d["graph"]["nodes"]
        vm = next(i for i, n in enumerate(nodes) if n["label"] == "reports" and n["type"] == "VM")
        vault = next(i for i, n in enumerate(nodes) if n["label"] == "kv-lab")
        self.assertIn(vault, graph.walk(vm)["paths"])
        self.assertIn(vm, graph.walk(vault, reverse=True)["paths"])
        self.assertNotIn(vault, graph.walk(vm, depth=1)["paths"])
        self.assertEqual([n["label"] for n in nodes if n["type"]=="Identity"], ["mi-reporting"])

    def test_loss_comparison_and_no_false_removals(self):
        before = analyze(self.root / "run")
        self.folder = demo(self.root / "new", missing=True)
        export(self.out, analyze(self.root / "new"), before)
        self.assertEqual([r["Change"] for r in self.rows("Changes_Since_Last_Run")], ["unknown"]*3)

    def test_inventory_includes_private_assets_and_separate_suggestions(self):
        data = self.render()
        items = data["inventory"]
        self.assertEqual(len(items), 12)
        self.assertEqual(len({(r["tenant"], r["id"]) for r in items}), len(items))
        by_name = {r["name"]: r for r in items}
        self.assertIn("worker", by_name)
        self.assertTrue(by_name["kv-lab"]["suggestion"])
        self.assertTrue(by_name["reports"]["suggestion"])
        self.assertFalse(by_name["pip-reports"]["suggestion"])
        self.assertEqual(data["cloud"], "azurecloud")
        self.assertIn("Asset inventory", self.html)
        self.assertIn("Not a crown jewel", self.html)
        self.assertTrue(all(row["tenant"] == TENANT for row in items))
        self.assertTrue(all(row["identified"] for row in items))

    def test_csv_and_inline_script_safety(self):
        bad = "=1+</script><img src=x onerror=alert(1)>"
        path = self.folder / "subscriptions.csv"
        path.write_text(path.read_text().replace("Example Production", bad), encoding="utf-8")
        self.render()
        self.assertNotIn("</script><img", self.html)
        self.assertTrue(self.rows("Exposure_List")[0]["Subscription"].startswith("'="))
