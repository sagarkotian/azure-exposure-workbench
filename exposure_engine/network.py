"""Identity-safe endpoint inventory. Offline observations are scoped to one transport tuple."""
from collections import defaultdict
from datetime import timedelta
from ipaddress import ip_address

from .identity import resource, sequence
from .inputs import arm, number, subscription, utc


def child(parent, category, name):
    if not name or "/" in name:
        return ""
    return arm(f"{parent}/{category}/{name}")


def address(value):
    try:
        return str(ip_address(value))
    except ValueError:
        return ""


def observations(rows, tenant, collected):
    observed = defaultdict(list)
    for row in rows:
        key = arm(row.get("frontend", ""))
        entry = tenant["entries"].get(key)
        at = utc(row.get("observedat"))
        port = number(row.get("port"))
        protocol = row.get("protocol", "").upper()
        result = {"reachable": "observed_reachable",
                  "not reachable": "observed_failure"}.get(row.get("result", "").lower())
        if (not entry or not collected or not at or at > collected or not row.get("origin")
                or not result or not port or port > 65535 or protocol not in {"TCP", "UDP"}
                or arm(row.get("resourceid", "")) != entry["resource"]
                or not entry["ip"] or address(row.get("publicip")) != entry["ip"]
                or (entry["kind"] != "publicips" and
                    (protocol != entry["protocol"] or str(port) != entry["port"]))):
            tenant["warnings"].append(row["_ref"] + " unmatched or invalid observation")
            continue
        observed[key].append(dict(origin=row["origin"], at=at.isoformat(), port=port,
                                  protocol=protocol, result=result, evidence=row["_ref"],
                                  stale=collected - at > timedelta(hours=24)))
    for key, records in observed.items():
        entry = tenant["entries"][key]
        entry["observations"] = records
        results = {r["result"] for r in records if not r["stale"]}
        entry["reachability"] = ("stale" if not results else next(iter(results))
                                 if len(results) == 1 else "mixed")


def index_network(tables, tenant, links, collected):
    entries = tenant["entries"]
    warnings = tenant["warnings"]

    def incomplete(row, reason):
        warnings.append(row["_ref"] + " " + reason)
        name = row["_ref"].split(".")[0]
        tenant["coverage"][name].update(status="partial", reason="unresolved_reference")

    def add(key, row, config, *, pip="", targets=(), sources=(), dependencies=(), **attrs):
        if not key:
            incomplete(row, "missing stable rule ID")
            return
        kind = row["_ref"].split(".")[0]
        target_ids = sorted(set(targets) - {""})
        record = dict(kind=kind, resource=resource(row), configuration=config,
                      ip=entries[pip]["ip"] if pip else address(row.get("ip")),
                      public_ip_id=pip or (key if kind == "publicips" else ""),
                      protocol="", port="", targets=target_ids,
                      principals=sorted({p for vm in target_ids for p in links.get(vm, ())}),
                      dependencies=sorted({kind, *dependencies}), evidence=[row["_ref"], *sources],
                      observations=[], reachability="untested")
        record.update(attrs)
        if key in entries:
            raise ValueError("Conflicting or duplicate endpoint ID in " + row["_ref"])
        entries[key] = record

    nics = defaultdict(dict)
    for row in tables["vm_nics"]:
        nic = resource(row)
        if row.get("nicid") and arm(row["nicid"]) != nic:
            raise ValueError("Inconsistent NIC IDs")
        cfg = child(nic, "ipconfigurations", row.get("ipconfigurationname"))
        vm = arm(row.get("vmresourceid", ""))
        if vm and subscription(vm) != subscription(nic):
            vm = ""
        if cfg:
            nics[cfg][vm] = row
        if vm:
            tenant["assets"].setdefault(vm, dict(original_id=row["vmresourceid"],
                                                name=row.get("vmname"), evidence=[row["_ref"]]))

    for row in tables["publicips"]:
        key = resource(row)
        if row.get("pipid") and arm(row["pipid"]) != key:
            raise ValueError("Inconsistent public IP IDs")
        raw = row.get("ipconfigid", "")
        cfg = arm(raw)
        if raw and not cfg:
            raise ValueError("Invalid public IP binding")
        bound = nics.get(cfg, {})
        vm = next(iter(bound)) if len(bound) == 1 else ""
        if vm and bound[vm].get("publicip") and address(bound[vm]["publicip"]) != address(row.get("ip")):
            vm = ""
        config = "unattached" if "ipconfigid" in row and not raw and not row.get("natgatewayid") else "unknown"
        if vm:
            config = "configured"
        elif cfg:
            config = "attached"
            if "/networkinterfaces/" in cfg:
                warnings.append(row["_ref"] + " unconfirmed NIC or VM binding")
                if bound:
                    tenant["coverage"]["vm_nics"].update(status="partial", reason="ambiguous_binding")
        # Address existence comes from publicips. The NIC query is a dependency
        # only when comparing backend bindings for a surviving address.
        add(key, row, config, targets=[vm], binding=cfg or arm(row.get("natgatewayid", "")),
            sources=[bound[vm]["_ref"]] if vm else [])

    for row in tables["appservices"]:
        key = resource(row)
        config = {"enabled": "configured", "disabled": "disabled"}.get(
            row.get("publicnetworkaccess", "").lower(), "unknown")
        add(key, row, config, targets=[key], host=row.get("defaulthost", ""))

    frontends = {}
    for query in ("lb_frontends", "appgw_frontends"):
        for row in tables[query]:
            parent = resource(row)
            fe = arm(row.get("feid", ""))
            if not fe.startswith(parent + "/frontendipconfigurations/") or fe in frontends:
                raise ValueError("Invalid or duplicate frontend reference")
            frontends[fe] = row

    members = defaultdict(list)
    for row in tables["lb_members"]:
        pool = arm(row.get("poolid", ""))
        if pool and pool.startswith(resource(row) + "/"):
            members[pool].append(row)

    listeners = {}
    for query in ("lb_rules", "lb_nat_rules", "appgw_listeners", "appgw_rules"):
        gateway = query.startswith("appgw")
        frontend_query = "appgw_frontends" if gateway else "lb_frontends"
        for row in tables[query]:
            parent = resource(row)
            listener = arm(row.get("listenerid", ""))
            if query == "appgw_listeners":
                if not listener.startswith(parent + "/httplisteners/") or listener in listeners:
                    raise ValueError("Invalid or duplicate Application Gateway listener")
                listeners[listener] = row
            binding = listeners.get(listener) if query == "appgw_rules" else row
            if not binding or resource(binding) != parent:
                incomplete(row, "unresolved listener")
                continue
            fe = arm(binding.get("feid", ""))
            front = frontends.get(fe)
            if not front or resource(front) != parent or "pipid" not in front:
                incomplete(row, "unresolved frontend")
                continue
            if not front["pipid"]:
                continue
            pip = arm(front["pipid"])
            if (not pip or pip not in entries or entries[pip]["kind"] != "publicips"
                    or entries[pip]["binding"] not in ("", fe)):
                incomplete(row, "unconfirmed public IP binding")
                continue
            refs = [front["_ref"], *entries[pip]["evidence"]]
            deps = [frontend_query, "publicips"]
            pool = arm(row.get("poolid", ""))
            if pool and not pool.startswith(parent + "/"):
                incomplete(row, "inconsistent pool ID")
                continue
            targets = []
            if gateway:
                key = listener
                if query == "appgw_rules":
                    key = child(parent, "requestroutingrules", row.get("rule"))
                    refs.append(binding["_ref"])
                    deps.append("appgw_listeners")
            elif query == "lb_rules":
                key = child(parent, "loadbalancingrules", row.get("rule"))
                for member in members.get(pool, []):
                    targets.append(arm(member.get("vmid", "")))
                    refs.append(member["_ref"])
            else:
                key = child(parent, "inboundnatrules", row.get("natrule"))
                candidates = nics.get(arm(row.get("backendipconfig", "")), {})
                if len(candidates) == 1:
                    targets.extend(candidates)
                    refs.extend(r["_ref"] for r in candidates.values())
            add(key, row, "configured", pip=pip, targets=targets, sources=refs, dependencies=deps,
                frontend=fe, listener=listener, pool=pool, protocol=binding.get("protocol",
                row.get("proto", "")).upper(), port=row.get("frontport", ""),
                port_id=arm(binding.get("portid", "")), backend_port=row.get("backport", ""),
                backend_config=arm(row.get("backendipconfig", "")),
                host=binding.get("hostname", "").lower(),
                hosts=sorted(sequence(binding.get("hostnames")) or []),
                path_map=arm(row.get("urlpathmapid", "")))

    # Keep each map rule once even when multiple listeners refer to the map.
    for row in tables["appgw_pathmaps"]:
        path_map = arm(row["urlpathmapid"])
        paths = sequence(row["paths"])
        if not path_map.startswith(resource(row) + "/urlpathmaps/") or paths is None:
            incomplete(row, "invalid URL path mapping")
            continue
        add(child(path_map, "pathrules", row["pathrule"]), row, "unknown", path_map=path_map,
            paths=sorted(paths), pool=arm(row.get("poolid", "")),
            default_pool=arm(row.get("defaultpool", "")))

    # A policy rule alone does not establish a public binding. Preserve the
    # declared configuration and never infer a workload from a translated IP.
    for row in tables["firewall_nat_rules"]:
        parent = resource(row)
        collection = child(parent, "rulecollections", row.get("collection"))
        key = child(collection, "rules", row.get("rule")) if collection else ""
        add(key, row, "unknown", collection=row.get("collection"), rule=row.get("rule"),
            ports=sorted(sequence(row.get("destinationports")) or []),
            destinations=sorted(sequence(row.get("destinationaddresses")) or []),
            sources_allowed=sorted(sequence(row.get("sourceaddresses")) or []),
            translation=[row.get(k) for k in ("translatedaddress", "translatedfqdn", "translatedport")])
    observations(tables["reachability"], tenant, collected)
