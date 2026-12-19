"""Synthetic raw exports shared with the v7 comparison harness."""
import csv
import json

TENANT = "10000000-0000-4000-8000-000000000001"
SUB = "20000000-0000-4000-8000-000000000001"
SCOPE = "/subscriptions/" + SUB
PRINCIPAL = "30000000-0000-4000-8000-000000000001"
ROLE = "40000000-0000-4000-8000-000000000001"


def write_rows(folder, name, rows):
    with (folder / (name + ".csv")).open("w", encoding="utf-8", newline="") as stream:
        if rows:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def fixture(folder, *, collision=False, missing=False):
    tenant = folder / "Fictional-Lab"
    tenant.mkdir(parents=True)
    edge = SCOPE + "/resourcegroups/rg-apps/providers/"
    data = SCOPE + "/resourcegroups/rg-data/providers/"
    network = edge + "microsoft.network/"
    identity = edge + "microsoft.managedidentity/userassignedidentities/mi-reporting"
    write_rows(tenant, "subscriptions", [dict(id=SCOPE, subscriptionId=SUB, subName="Example Production",
                                             state="Enabled", mgChain="[]", tags="{}")])
    write_rows(tenant, "resourcegroups", [
        dict(id=SCOPE + "/resourcegroups/" + group, subscriptionId=SUB, resourceGroup=group,
             location="example-region", tags="{}") for group in ("rg-apps", "rg-data")])
    ips, nics, identities = [], [], []
    for i, name in enumerate(("reports", "portal", "worker"), 1):
        vm = edge + "microsoft.compute/virtualmachines/" + name
        nic = network + "networkinterfaces/nic-" + name
        pip = network + "publicipaddresses/pip-" + name
        ip = f"192.0.2.{10+i}" if i < 3 else ""
        host = name + ".example.test" if ip else ""
        if ip:
            ips.append(dict(id=pip, pipId=pip, subscriptionId=SUB, resourceGroup="rg-apps",
                            name="pip-" + name, location="example-region", ip=ip, fqdn=host,
                            allocation="Static", ipConfigId=nic + "/ipconfigurations/main",
                            tags=json.dumps(dict(ApplicationName=name.title(), Environment="Demo"))))
        nics.append(dict(id=nic, NICId=nic, subscriptionId=SUB, resourceGroup="rg-apps",
                         VMName=name, VMResourceId=vm, NICName="nic-" + name,
                         IPConfigurationName="main", PrivateIP=f"10.20.0.{10+i}",
                         PrivateIPAllocation="Static", PublicIP=ip, PublicFQDN=host,
                         VNetName="vnet-lab", SubnetName="apps", VNetId=network + "virtualnetworks/vnet-lab"))
        if i != 2:
            if collision and i == 1:
                vm = vm.replace("rg-apps", "rg-data")
            identities.append(dict(id=vm, name=name, subscriptionId=SUB,
                                   resourceGroup="rg-data" if collision and i == 1 else "rg-apps",
                                   resType="microsoft.compute/virtualmachines", identityType="UserAssigned",
                                   userAssignedIds=json.dumps([identity])))
    ips.append(dict(ips[0], id=network + "publicipaddresses/unused",
                    pipId=network + "publicipaddresses/unused", ip="198.51.100.50",
                    name="unused", ipConfigId="", fqdn="", tags="{}"))
    write_rows(tenant, "publicips", [] if missing else ips)
    write_rows(tenant, "vm_nics", nics)
    write_rows(tenant, "identities", identities)
    write_rows(tenant, "managed_identities", [dict(id=identity, name="mi-reporting", subscriptionId=SUB,
                                                   resourceGroup="rg-apps", uamiId=identity, principalId=PRINCIPAL)])
    write_rows(tenant, "role_definitions", [dict(roleGuid=ROLE, roleName="Contributor", actions='["*"]',
                                                dataActions="[]")])
    write_rows(tenant, "role_assignments", [dict(scope=SCOPE, principalId=PRINCIPAL,
                                                principalType="ServicePrincipal", roleDefinitionId=ROLE)])
    write_rows(tenant, "keyvaults", [dict(id=data+"microsoft.keyvault/vaults/kv-lab", subscriptionId=SUB,
                                         resourceGroup="rg-data", name="kv-lab", publicNetworkAccess="Disabled",
                                         defaultAction="Deny", rbacAuth="true", purgeProtection="true")])
    write_rows(tenant, "storage_accounts", [dict(id=data+"microsoft.storage/storageaccounts/labreports",
                                               subscriptionId=SUB, resourceGroup="rg-data", name="labreports",
                                               publicNetworkAccess="Disabled", defaultAction="Deny",
                                               allowBlobPublicAccess="false")])
    write_rows(folder, "collection_summary", [dict(Tenant=tenant.name, Query="publicips",
                                                  Status="FAILED" if missing else "OK", Rows=0 if missing else len(ips))])



def demo(root, *, earlier=False, **options):
    fixture(root, **options)
    folder = root / "Fictional-Lab"
    (folder / "tenant.json").write_text(json.dumps({
        "name": folder.name, "tenantId": TENANT,
        "collectedUtc": "2026-01-14T12:00:00Z" if earlier else "2026-01-15T12:00:00Z"
    }), encoding="utf-8")
    if earlier:
        # Show a changed public address on the same resource ID.
        for name in ("publicips.csv", "vm_nics.csv"):
            path = folder / name
            path.write_text(path.read_text(encoding="utf-8").replace("192.0.2.12", "192.0.2.42"),
                            encoding="utf-8")
    write_rows(folder, "accessible_subscriptions", [dict(SubscriptionId=SUB, State="Enabled")])
    summarize(folder, failed={"publicips"} if options.get("missing") else set())
    return folder


def summarize(folder, failed=()):
    """Test helper for exports with explicit query completion and page counts."""
    rows = []
    for path in sorted(folder.glob("*.csv")):
        if path.stem in {"accessible_subscriptions", "reachability"}:
            continue
        with path.open(encoding="utf-8-sig", newline="") as stream:
            count = sum(1 for _ in csv.DictReader(stream))
        ok = path.stem not in failed
        rows.append(dict(Tenant=folder.name, Query=path.stem, Status="OK" if ok else "FAILED",
                         Rows=count, Pages=1, PaginationComplete=ok))
    write_rows(folder.parent, "collection_summary", rows)
