"""Milestone 1 acceptance checks against raw v7-shaped offline exports."""
import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from exposure_engine import analyze, compare, save
from exposure_engine.demo import (
    PRINCIPAL,
    SCOPE,
    TENANT,
    demo,
    fixture,
    summarize,
    write_rows,
)

NET = SCOPE + "/resourcegroups/rg-apps/providers/microsoft.network/"
LB = NET + "loadbalancers/main"
FE = LB + "/frontendipconfigurations/web"
PIP = NET + "publicipaddresses/pip-reports"


def rows(folder, query):
    with (folder / (query + ".csv")).open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src))


def balancer(folder, ports=(80, 443)):
    ips = rows(folder, "publicips")
    ips[0]["ipConfigId"] = FE
    write_rows(folder, "publicips", ips)
    write_rows(folder, "lb_frontends", [dict(id=LB, feId=FE, pipId=PIP)])
    write_rows(folder, "lb_rules", [
        dict(id=LB, feId=FE, rule="web" + str(i), proto="Tcp", frontPort=port,
             backPort=8080, poolId=LB + "/backendaddresspools/app")
        for i, port in enumerate(ports)])
    summarize(folder)


class Accuracy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = self.root / "run"
        self.folder = demo(self.run)

    def tenant(self):
        return analyze(self.run)["tenants"][TENANT]

    def test_contract(self):
        t = self.tenant()
        self.assertEqual(len(t["entries"]), 3)
        self.assertEqual(t["entries"][PIP]["principals"], [PRINCIPAL])
        self.assertEqual(t["entries"][PIP]["configuration"], "configured")
        self.assertEqual(t["entries"][NET+"publicipaddresses/pip-portal"]["principals"], [])
        self.assertEqual(t["entries"][NET+"publicipaddresses/unused"]["configuration"], "unattached")
        self.assertEqual(len(t["attachments"]), 2)
        self.assertEqual(len(t["assignments"]), 1)
        self.assertTrue({"kv-lab", "labreports"} <= {a["name"] for a in t["assets"].values()})
        self.assertTrue(all(e["reachability"] == "untested" for e in t["entries"].values()))

    def test_raw_baseline_without_tenant_metadata(self):
        root = self.root / "raw"
        fixture(root)
        snap = analyze(root)
        t, = snap["tenants"].values()
        self.assertFalse(t["identified"])
        self.assertEqual(t["entries"][PIP]["principals"], [PRINCIPAL])
        self.assertEqual(t["coverage"]["identities"]["status"], "unknown")
        self.assertTrue(all(d["change"] == "unknown" for d in compare(snap, snap)))

    def test_same_name_different_group(self):
        root = self.root / "collision"
        demo(root, collision=True)
        t = analyze(root)["tenants"][TENANT]
        self.assertEqual(t["entries"][PIP]["principals"], [])
        self.assertEqual(len(t["attachments"]), 2)

    def test_management_role_does_not_imply_vault_data(self):
        assignment, = self.tenant()["assignments"]
        self.assertEqual(assignment["scope"], SCOPE)
        self.assertEqual(assignment["actions"], ["*"])
        self.assertEqual(assignment["data_actions"], [])
        self.assertEqual(assignment["effective_access"], "not_assessed")
        self.assertEqual(assignment["data_access"], "not_established")

    def test_more_than_eight_roles_and_conditional_data_permission(self):
        role, = rows(self.folder, "role_assignments")
        write_rows(self.folder, "role_assignments", [
            dict(role, id=f"{SCOPE}/providers/microsoft.authorization/roleassignments/{i}",
                 condition="constraint" if i == 8 else "") for i in range(9)])
        definition, = rows(self.folder, "role_definitions")
        write_rows(self.folder, "role_definitions", [dict(definition, dataActions='["*"]')])
        summarize(self.folder)
        grants = self.tenant()["assignments"]
        self.assertEqual(len(grants), 9)
        self.assertEqual(sum(g["conditional"] for g in grants), 1)
        self.assertTrue(all(g["data_actions"] == ["*"] and g["data_access"] == "not_established"
                            for g in grants))

    def test_failed_collection_and_valid_empty_collection(self):
        prior = analyze(self.run)
        now = self.root / "now"
        folder = demo(now, missing=True)
        failed = analyze(now)
        self.assertEqual(failed["tenants"][TENANT]["coverage"]["publicips"]["status"], "failed")
        self.assertEqual([c["change"] for c in compare(prior, failed)], ["unknown"] * 3)
        summarize(folder)
        self.assertEqual([c["change"] for c in compare(prior, analyze(now))], ["removed"] * 3)

    def test_missing_export_count_mismatch_partial_paging_and_scope_loss(self):
        prior = analyze(self.run)
        path = self.folder / "publicips.csv"
        path.unlink()
        def assert_unknown():
            changes = compare(prior, analyze(self.run))
            self.assertEqual([c["change"] for c in changes], ["unknown"] * 3)

        assert_unknown()
        path.touch()
        assert_unknown()
        summarize(self.folder)
        records = rows(self.run, "collection_summary")
        for r in records:
            if r["Query"] == "publicips":
                r["PaginationComplete"] = "False"
        write_rows(self.run, "collection_summary", records)
        assert_unknown()
        summarize(self.folder)
        write_rows(self.folder, "accessible_subscriptions", [])
        assert_unknown()

    def test_failed_signin_without_directory(self):
        now = self.root / "now"
        now.mkdir()
        write_rows(now, "collection_summary", [dict(Tenant="Fictional-Lab", Query="(sign-in)",
                                                     Status="FAILED: private message", Rows=0)])
        failed = analyze(now)
        self.assertNotIn("private message", json.dumps(failed))
        self.assertEqual([c["change"] for c in compare(analyze(self.run), failed)], ["unknown"] * 3)

    def test_listener_change_is_scoped_to_rule(self):
        balancer(self.folder)
        before = analyze(self.run)
        balancer(self.folder, (80, 8443))
        change, = compare(before, analyze(self.run))
        self.assertEqual(change["change"], "modified")
        self.assertEqual(change["before"]["port"], "443")
        self.assertEqual(change["after"]["port"], "8443")
        balancer(self.folder, (80,))
        change, = compare(before, analyze(self.run))
        self.assertEqual(change["change"], "removed")
        summarize(self.folder, failed={"lb_rules"})
        self.assertNotIn("removed", [c["change"] for c in compare(before, analyze(self.run))])

    def test_precise_observation_scope(self):
        balancer(self.folder)
        key = LB + "/loadbalancingrules/web1"
        observation = dict(ResourceId=LB, PublicIP="192.0.2.11", Frontend=key, Protocol="TCP",
                           Port=443, Origin="external-lab", Result="Reachable",
                           ObservedAt="2026-01-15T11:00:00Z")
        for update, expected in [({}, "observed_reachable"), ({"Port": 80}, "untested"),
                                 ({"ObservedAt": "2025-11-01T12:00:00Z"}, "stale"),
                                 ({"Result": "Not reachable"}, "observed_failure")]:
            write_rows(self.folder, "reachability", [dict(observation, **update)])
            entries = self.tenant()["entries"]
            self.assertEqual(entries[key]["reachability"], expected)
            self.assertEqual(entries[PIP]["reachability"], "untested")
            self.assertEqual(entries[LB + "/loadbalancingrules/web0"]["reachability"], "untested")

    def test_invalid_inputs_fail_closed(self):
        (self.folder / "identities.csv").write_text("id,id\nfake,fake\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            analyze(self.run)

    def test_sqlite_idempotent_and_immutable(self):
        snap = analyze(self.run)
        db = self.root / "evidence.sqlite3"
        save(db, snap)
        save(db, analyze(self.run))
        with sqlite3.connect(db) as conn:
            self.assertEqual(conn.execute("select count(*) from snapshots").fetchone()[0], 1)
            self.assertEqual(conn.execute("select count(*) from entries").fetchone()[0], 3)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("delete from entries")
        conn.close()

    def test_backend_binding_change_and_failed_query(self):
        prior = analyze(self.run)
        bindings = rows(self.folder, "vm_nics")
        bindings[0]["VMResourceId"] = bindings[2]["VMResourceId"]
        write_rows(self.folder, "vm_nics", bindings)
        change, = compare(prior, analyze(self.run))
        self.assertEqual(change["change"], "modified")
        self.assertNotEqual(change["before"]["targets"], change["after"]["targets"])
        summarize(self.folder, failed={"vm_nics"})
        self.assertTrue(all(c["change"] == "unknown" for c in compare(prior, analyze(self.run))))

    def test_fresh_and_contradictory_observations(self):
        observation = dict(ResourceId=PIP, PublicIP="192.0.2.11", Frontend=PIP, Protocol="TCP",
                           Port=443, Origin="lab", Result="Reachable", ObservedAt="2026-01-15T11:00:00Z")
        write_rows(self.folder, "reachability", [observation, dict(observation, Result="Not reachable")])
        entry = self.tenant()["entries"][PIP]
        self.assertEqual(entry["reachability"], "mixed")
        self.assertEqual(entry["configuration"], "configured")
        self.assertEqual(len(entry["observations"]), 2)

    def test_lb_nat_and_firewall_rules(self):
        balancer(self.folder)
        write_rows(self.folder, "lb_nat_rules", [
            dict(id=LB, feId=FE, natRule="redirect", frontPort=8081, backPort=80,
                 backendIpConfig=NET+"networkinterfaces/nic-portal/ipconfigurations/main")])
        group = NET + "firewallpolicies/test/rulecollectiongroups/inbound"
        write_rows(self.folder, "firewall_nat_rules", [
            dict(id=group, collection="web", rule="app", destinationPorts='["443"]', translatedPort=8443)])
        summarize(self.folder)
        before = analyze(self.run)
        entries = before["tenants"][TENANT]["entries"]
        self.assertEqual(entries[LB+"/inboundnatrules/redirect"]["port"], "8081")
        self.assertEqual(entries[group+"/rulecollections/web/rules/app"]["configuration"], "unknown")
        write_rows(self.folder, "firewall_nat_rules", [
            dict(id=group, collection="web", rule="app", destinationPorts='["443"]', translatedPort=9443)])
        change, = compare(before, analyze(self.run))
        self.assertEqual(change["id"], group+"/rulecollections/web/rules/app")
        self.assertEqual(change["change"], "modified")

    def test_cli_demo_repeats_without_touching_previous_outputs(self):
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        out = self.root / "demo-run"
        command = [sys.executable, "-B", "-m", "exposure_engine", "demo", "--out", str(out), "--no-workbench"]
        subprocess.run(command, cwd=root, capture_output=True, check=True, timeout=20)
        original = (out / "run_manifest.json").read_bytes()
        other = out.with_name("demo-run-2")
        other.write_text("keep", encoding="utf-8")
        result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        new = out.with_name("demo-run-3")
        self.assertTrue((new / "Azure_Tenant_Exposure_Map.html").is_file())
        self.assertTrue((new / "collection_loss.json").is_file())
        self.assertIn("demo-run-3", result.stdout)
        self.assertEqual(original, (out / "run_manifest.json").read_bytes())
        self.assertEqual(other.read_text(encoding="utf-8"), "keep")

    def test_cli_roundtrip_and_no_overwrite(self):
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        now, output = self.root / "now", self.root / "out"
        demo(now, missing=True)
        command = [sys.executable, "-B", "-m", "exposure_engine", "import", str(now),
                   "--previous", str(self.run), "--out", str(output), "--no-workbench"]
        subprocess.run(command, cwd=root, capture_output=True, check=True, timeout=20)
        report = json.loads((output / "run_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(report["changes"], {"unknown": 3})
        self.assertEqual(report["previous"], analyze(self.run)["snapshot"])
        self.assertNotEqual(subprocess.run(command, cwd=root, capture_output=True, timeout=20).returncode, 0)
        with sqlite3.connect(output / "evidence.sqlite3") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM snapshots").fetchone()[0], 2)
        db.close()

    def test_path_rules_keep_separate_keys_and_ignore_order(self):
        parent = NET + "applicationgateways/one"
        pathmap = parent + "/urlpathmaps/reports"
        one = dict(id=parent, urlPathMapId=pathmap, pathRule="documents", paths='["/docs/*","/doc/*"]',
                   poolId=parent+"/backendaddresspools/docs")
        two = dict(one, pathRule="api", paths='["/api/*"]')
        write_rows(self.folder, "appgw_pathmaps", [one, two])
        summarize(self.folder)
        before = analyze(self.run)
        write_rows(self.folder, "appgw_pathmaps", [dict(two, paths='["/new/*"]'),
                                                   dict(one, paths='["/doc/*","/docs/*"]')])
        change, = compare(before, analyze(self.run))
        self.assertEqual(change["id"], pathmap+"/pathrules/api")
        self.assertEqual(change["after"]["paths"], ["/new/*"])
        self.assertEqual(change["after"]["configuration"], "unknown")

    def test_reordered_rows_preserve_configuration(self):
        prior = analyze(self.run)
        write_rows(self.folder, "publicips", list(reversed(rows(self.folder, "publicips"))))
        self.assertEqual(compare(prior, analyze(self.run)), [])

    def test_legacy_zero_row_file_and_failed_collection_in_other_query(self):
        prior = analyze(self.run)
        write_rows(self.folder, "publicips", [])
        summarize(self.folder, failed={"identities"})
        summary = rows(self.run, "collection_summary")
        for r in summary:
            r.pop("Pages")
            r.pop("PaginationComplete")
        write_rows(self.run, "collection_summary", summary)
        changes = compare(prior, analyze(self.run))
        self.assertEqual([c["change"] for c in changes], ["removed"] * 3)

    def test_tenants_with_overlapping_ids_and_reused_ips(self):
        import shutil
        other = self.run / "Second_Lab"
        shutil.copytree(self.folder, other)
        second = TENANT[:-1] + "2"
        (other / "tenant.json").write_text(json.dumps(
            dict(tenantId=second, name="Second Lab", collectedUtc="2026-01-15T12:00:00Z")), encoding="utf-8")
        identity, = rows(other, "managed_identities")
        write_rows(other, "managed_identities", [dict(identity, principalId=PRINCIPAL[:-1]+"2")])
        summary = rows(self.run, "collection_summary")
        write_rows(self.run, "collection_summary", summary + [dict(r, Tenant="Second Lab") for r in summary])
        data = analyze(self.run)["tenants"]
        self.assertEqual(data[second]["entries"][PIP]["principals"], [PRINCIPAL[:-1]+"2"])
        self.assertEqual(data[TENANT]["entries"][PIP]["principals"], [PRINCIPAL])
        self.assertEqual(data[second]["coverage"]["publicips"]["status"], "complete")

    def test_case_normalization_and_no_ip_fallback(self):
        identities = rows(self.folder, "identities")
        identities[0]["id"] = identities[0]["id"].upper() + "/"
        write_rows(self.folder, "identities", identities)
        self.assertEqual(self.tenant()["entries"][PIP]["principals"], [PRINCIPAL])
        ips = rows(self.folder, "publicips")
        ips[0]["ipConfigId"] = ips[0]["ipConfigId"] + "-other"
        write_rows(self.folder, "publicips", ips)
        self.assertEqual(self.tenant()["entries"][PIP]["principals"], [])

    def test_stale_failed_export_is_ignored(self):
        summarize(self.folder, failed={"identities"})
        self.assertEqual(self.tenant()["entries"][PIP]["principals"], [])

    def test_ambiguous_identity_is_not_a_grant(self):
        identity, = rows(self.folder, "managed_identities")
        write_rows(self.folder, "managed_identities", [identity, dict(identity, principalId=PRINCIPAL[:-1]+"2")])
        summarize(self.folder)
        t = self.tenant()
        self.assertEqual(t["entries"][PIP]["principals"], [])
        self.assertTrue(t["warnings"])

    def test_legacy_unverified_paging_has_asymmetric_evidence(self):
        prior = analyze(self.run)
        write_rows(self.folder, "publicips", rows(self.folder, "publicips")[1:])
        summarize(self.folder)
        summary = rows(self.run, "collection_summary")
        for row in summary:
            row.pop("PaginationComplete")
            row.pop("Pages")
        write_rows(self.run, "collection_summary", summary)
        after = analyze(self.run)
        self.assertEqual(len(after["tenants"][TENANT]["entries"]), 2)
        change, = compare(prior, after)
        self.assertEqual(change["change"], "unknown")
        self.assertEqual(change["reason"], "publicips_reported")

    def test_unknown_web_setting_is_preserved(self):
        site = SCOPE + "/resourcegroups/rg-apps/providers/microsoft.web/sites/reports"
        write_rows(self.folder, "appservices", [dict(id=site, publicNetworkAccess="")])
        summarize(self.folder)
        self.assertEqual(self.tenant()["entries"][site]["configuration"], "unknown")

    def test_app_gateway_same_listener_name_on_different_gateway(self):
        gw = NET + "applicationgateways/one"
        fe = gw + "/frontendipconfigurations/public"
        listener = gw + "/httplisteners/web"
        rule = gw + "/requestroutingrules/r"
        ips = rows(self.folder, "publicips")
        ips[0]["ipConfigId"] = fe
        write_rows(self.folder, "publicips", ips)
        write_rows(self.folder, "appgw_frontends", [dict(id=gw, feId=fe, pipId=PIP)])
        write_rows(self.folder, "appgw_listeners", [dict(id=gw, listenerId=listener, feId=fe,
                                                        protocol="Https", hostName="reports.example.test")])
        write_rows(self.folder, "appgw_rules", [dict(id=gw, listenerId=listener, rule="r")])
        summarize(self.folder)
        before = analyze(self.run)
        self.assertEqual(before["tenants"][TENANT]["entries"][rule]["listener"], listener)
        write_rows(self.folder, "appgw_rules", [dict(id=gw, listenerId=listener.replace("/one/", "/two/"), rule="r")])
        change, = compare(before, analyze(self.run))
        self.assertEqual(change["change"], "unknown")

    def test_unknown_and_all_zero_ids_rejected(self):
        (self.folder / "tenant.json").write_text('{"tenantId":"00000000-0000-0000-0000-000000000000"}',
                                                 encoding="utf-8")
        with self.assertRaises(ValueError):
            analyze(self.run)

    def test_incompatible_cloud_and_reverse_time(self):
        old = analyze(self.run)
        with self.assertRaises(ValueError):
            compare(old, analyze(self.run, "OtherCloud"))
        p = self.folder / "tenant.json"
        p.write_text(p.read_text(encoding="utf-8").replace("2026-", "2025-"), encoding="utf-8")
        self.assertEqual([c["change"] for c in compare(old, analyze(self.run))], ["unknown"]*3)

    def test_malformed_header_must_not_produce_removals(self):
        (self.folder / "publicips.csv").write_text("unexpected,header\n", encoding="utf-8")
        summarize(self.folder)
        with self.assertRaises(ValueError):
            analyze(self.run)

    def test_conflicting_vm_attachment_rows_are_not_combined(self):
        identities = rows(self.folder, "identities")
        write_rows(self.folder, "identities", identities + [dict(identities[0], userAssignedIds="[]")])
        summarize(self.folder)
        self.assertEqual(self.tenant()["entries"][PIP]["principals"], [])

    def test_failed_sqlite_transaction_rolls_back(self):
        snap = analyze(self.run)
        db = self.root / "db.sqlite3"
        save(db, snap)
        invalid = analyze(self.run, "TestCloud")
        invalid["tenants"][TENANT]["assignments"][0]["invalid"] = float("nan")
        with self.assertRaises(ValueError):
            save(db, invalid)
        with sqlite3.connect(db) as conn:
            self.assertEqual(conn.execute("select count(*) from snapshots").fetchone()[0], 1)
            self.assertEqual(conn.execute("select count(*) from entries").fetchone()[0], 3)
        conn.close()
