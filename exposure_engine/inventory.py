"""Selected display facts from the same validated raw exports used by the engine."""
import json

from .identity import resource
from .inputs import arm

TAGS = {"applicationname": "app", "environment": "env", "owner": "own", "businessunit": "bu",
        "assetclassification": "tier", "pci-compliance": "pci"}


def parsed(value, default):
    try:
        data = json.loads(value)
        return data if isinstance(data, type(default)) else default
    except (ValueError, TypeError):
        return default


def enrich(tables, tenant):
    assets = tenant["assets"]
    networks = tenant["networks"] = {}
    for query in ("subscriptions", "resourcegroups", "publicips", "appservices", "keyvaults",
                  "storage_accounts", "vnets", "nsg_internet_inbound", "private_endpoints", "vm_nics"):
        for row in tables[query]:
            key = resource(row)
            item = assets.setdefault(key, dict(name=row.get("name") or key.split("/")[-1],
                                               original_id=row["id"], evidence=[row["_ref"]]))
            tags = parsed(row.get("tags"), {})
            if tags:
                item["tags"] = {TAGS[k.lower()]: str(v) for k, v in tags.items()
                                if k.lower() in TAGS and isinstance(v, str)}
            for field in ("location", "allocation", "fqdn", "state", "kind", "allowblobpublicaccess"):
                if row.get(field):
                    item[field] = row[field]
            if query == "subscriptions":
                item["mg"] = [str(v["displayName"]) for v in reversed(parsed(row.get("mgchain"), []))
                              if isinstance(v, dict) and v.get("displayName")]
            if query == "vm_nics":
                vm = arm(row.get("vmresourceid", ""))
                if vm not in assets:
                    continue
                info = dict(ip=row.get("privateip", ""), allocation=row.get("privateipallocation", ""),
                            binding=key + "/ipconfigurations/" + row["ipconfigurationname"].lower(),
                            ref=row["_ref"])
                assets[vm].setdefault("interfaces", []).append(info)
                network = arm(row.get("vnetid", ""))
                if network:
                    networks.setdefault(network, dict(members={}, peers={}))["members"][vm] = row["_ref"]
            if query == "vnets":
                net = networks.setdefault(key, dict(members={}, peers={}))
                for peer in parsed(row.get("peerings"), []):
                    props = peer.get("properties") if isinstance(peer, dict) else None
                    if not isinstance(props, dict) or props.get("peeringState") != "Connected":
                        continue
                    remote = props.get("remoteVirtualNetwork")
                    if isinstance(remote, dict) and isinstance(remote.get("id"), str) and arm(remote["id"]):
                        net["peers"][arm(remote["id"])] = row["_ref"]
            if query == "nsg_internet_inbound":
                item.setdefault("inbound", []).append([row.get("nsg"), row.get("rule"), row.get("priority"),
                    row.get("proto"), row.get("destports") or row.get("destportsmulti"),
                    row.get("destprefix") or row.get("destprefixes"), "Review", "Inbound configuration only"])

    # IP/FQDN pool members are display evidence only. Do not attach an identity by IP.
    for query in ("appgw_pools", "lb_ip_members", "lb_members"):
        for row in tables[query]:
            parent = resource(row)
            pool = arm(row.get("poolid", ""))
            if parent in assets and pool.startswith(parent + "/"):
                assets[parent].setdefault("pools", {}).setdefault(pool, []).append(dict(
                    ip=row.get("backendip") or row.get("privateip", ""), host=row.get("backendfqdn", ""),
                    vm=arm(row.get("vmid", "")), ref=row["_ref"]))
