"""Offline report projection. All UI and CSV facts originate in one selected snapshot."""
import json
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

from . import trends
from .exports import write_exports
from .graph import asset_type, build_graph, identity_names, rg, role_view
from .inputs import subscription

ROOT = Path(__file__).parent
PATHS = {"lb_rules": "Load balancing rule", "lb_nat_rules": "Inbound NAT rule",
         "appgw_listeners": "Application Gateway listener", "appgw_rules": "Application Gateway rule",
         "appservices": "App Service", "publicips": "Public IP", "appgw_pathmaps": "URL path rule",
         "firewall_nat_rules": "Firewall NAT rule"}
LABELS = {"configured": "Public entry configured", "attached": "Infrastructure",
          "unknown": "Needs review", "unattached": "Unattached", "disabled": "Disabled"}
CLASSES = dict(configured="exposed", attached="infra", unknown="review", unattached="none", disabled="none")


def risk(e):
    """v7 point weights for available indicators only, with transparent reasons."""
    configured = e["cls"] == "exposed"
    factors = []
    if configured:
        factors += [(30, "Public configuration"), (8, "Direct configuration evidence")]
        if e["path"] == "Direct VM public IP":
            factors.append((6, "Direct VM address"))
    elif e["cls"] == "review":
        factors.append((12, "Unresolved configuration"))
    elif e["cls"] == "infra":
        factors.append((4, "Infrastructure address"))
    if e["cls"] in ("exposed", "review"):
        if e["priv"] == "Privileged":
            factors.append((25, "Broad role assignment"))
        elif e["priv"] == "Elevated":
            factors.append((18, "Elevated role assignment"))
        if e["vol"] == "High":
            factors.append((3, "Dynamic private address"))
    score = min(sum(p for p, _ in factors), 100)
    tier = "Critical" if score >= 70 else "High" if score >= 50 else "Medium" if score >= 30 else "Low"
    e.update(rsk=score, rtier=tier, rwhy=[f"{reason} +{points}" for points, reason in factors])


def backends(tenant, entry):
    assets = tenant["assets"]
    pool = assets.get(entry["resource"], {}).get("pools", {}).get(entry.get("pool"), [])
    bound = entry.get("binding") or entry.get("backend_config")
    result = []
    for target in entry["targets"]:
        vm = assets.get(target, {})
        candidates = [n for n in vm.get("interfaces", []) if not bound or n["binding"] == bound]
        pool_ips = {p["ip"] for p in pool if p["vm"] == target and p["ip"]}
        if pool_ips:
            candidates = [n for n in candidates if n["ip"] in pool_ips]
        # Never pick a different NIC by display name or by position.
        for nic in candidates or [{}]:
            alloc = nic.get("allocation", "")
            result.append(dict(id=target, name=vm.get("name", target.split("/")[-1]), type=asset_type(target),
                               ip=nic.get("ip", ""), alloc=alloc, ref=nic.get("ref", ""),
                               vol={"static": "Low", "dynamic": "High"}.get(alloc.lower(), "Unknown")))
    for member in pool:
        if not member["vm"] and (member["ip"] or member["host"]):
            result.append(dict(id=member["ref"], name=member["host"] or "Unresolved address",
                               ip=member["ip"], alloc="", type="Pool reference", vol="Unknown", ref=member["ref"]))
    return result


def project_tenant(d, tid, tenant, index):
    assets = tenant["assets"]
    subs, groups = {}, {}
    for key in sorted(set(assets) | set(tenant["entries"])):
        sub = subscription(key)
        skey = "/subscriptions/" + sub
        meta = assets.get(skey, {})
        if sub not in subs:
            tags = meta.get("tags", {})
            subs[sub] = dict(id=tid+"."+sub, uuid=sub, tenant=tid, name=meta.get("name") or sub,
                             mg=meta.get("mg") or ["Tenant Root Group"], state=meta.get("state", "Unknown"),
                             owner=tags.get("own", ""), **tags, rgs=[])
        if not key.startswith(skey + "/resourcegroups/"):
            continue
        group = rg(key)
        if (sub, group) not in groups:
            gmeta = assets.get(skey + "/resourcegroups/" + group, {})
            g = dict(n=group, loc=gmeta.get("location", ""), ex=[], vms=[], pe=0, agw=[], paas=[],
                     nsg=[], inventory=[], **gmeta.get("tags", {}))
            groups[sub, group] = g
            subs[sub]["rgs"].append(g)
        if key in assets:
            g = groups[sub, group]
            item = assets[key]
            kind = asset_type(key)
            g["inventory"].append([kind, item["name"], key, index.get((tid, kind, key))])
            g["pe"] += int(kind == "Private endpoint")
            g["nsg"].extend(item.get("inbound", []))
            g["vms"].extend([item["name"], n["ip"]] for n in item.get("interfaces", []))
    d["subs"].extend(subs.values())
    links, assignments = defaultdict(list), defaultdict(list)
    names = identity_names(tenant)
    for a in tenant["attachments"]:
        links[a["resource"]].append(a)
    for grant in tenant["assignments"]:
        assignments[grant["principal"]].append(role_view(grant))
    for key, item in sorted(assets.items()):
        kind = asset_type(key)
        if kind in ("Subscription", "Resource group"):
            continue
        tags = item.get("tags", {})
        hints = []
        if kind in ("Key Vault", "Storage account"):
            hints.append("Data store")
        if tags.get("tier", "").lower().replace(" ", "") in {"tier0", "tier1", "critical", "crownjewel"}:
            hints.append("Classification tag")
        if any(role["tier"] == "Privileged" for a in links.get(key, ())
               for role in assignments[a["principal"]]):
            hints.append("Broad identity role")
        d["inventory"].append(dict(tenant=tid, identified=tenant["identified"], id=key, name=item["name"],
                                   type=kind, sub=subscription(key), rg=rg(key), location=item.get("location", ""),
                                   owner=tags.get("own", ""), app=tags.get("app", ""),
                                   suggestion=" · ".join(hints), node=index.get((tid, kind, key))))
    stores = defaultdict(set)
    for key in assets:
        if asset_type(key) in ("Key Vault", "Storage account"):
            for scope in (key, "/".join(key.split("/")[:5]), "/".join(key.split("/")[:3])):
                stores[scope].add(key)

    cached = {}

    def scope_candidates(principal):
        if principal in cached:
            return cached[principal]
        found = set()
        for role in assignments[principal]:
            found.update(stores.get(role["scope"], ()))
        cached[principal] = found
        return found
    for key, row in tenant["entries"].items():
        sub, group = subscription(key), rg(key)
        s = subs[sub]
        if (sub, group) not in groups:
            g = dict(n=group, loc="", ex=[], vms=[], pe=0, agw=[], paas=[], nsg=[], inventory=[])
            groups[sub, group] = g
            s["rgs"].append(g)
        g = groups[sub, group]
        pip = assets.get(row["public_ip_id"], {})
        parent = assets.get(row["resource"], {})
        kind, config = row["kind"], row["configuration"]
        be = backends(tenant, row)
        iam, graph_ids, candidates = [], [], set()
        for target in row["targets"]:
            graph_ids.append(index[tid, asset_type(target), target])
            for link in links[target]:
                pr = link["principal"]
                related = scope_candidates(pr)
                candidates.update(related)
                iam.append(dict(pr=pr, pname=names.get(pr, pr), res=assets.get(target, {}).get("name", target),
                                candidate_count=len(related),
                                candidates=[index[tid, asset_type(k), k] for k in sorted(related)[:50]],
                                rtype=asset_type(target), resource=target, kind=link["kind"],
                                roles=assignments[pr], evidence=link["evidence"]))
        levels = {r["tier"] for i in iam for r in i["roles"]}
        privilege = next((x for x in ("Privileged", "Elevated", "Standard") if x in levels), "Unassessed")
        direct = kind == "publicips" and bool(row["targets"])
        front = be[0]["name"] if direct else parent.get("name") or key.split("/")[-1]
        tags, sources = {}, {}
        for level, source in [("Subscription", s), ("Resource group", g), ("Resource", parent.get("tags", {})),
                              ("Public IP", pip.get("tags", {}))]:
            for k in ("app", "env", "own", "tier", "pci"):
                if source.get(k):
                    tags[k], sources[k] = source[k], level
        alloc = sorted({b["alloc"] for b in be if b["alloc"]})
        vol = "High" if "Dynamic" in alloc else "Low" if alloc == ["Static"] else "Unknown" if be else "n/a"
        tier = tags.get("tier", "")
        reasons = []
        if tier.lower().replace(" ", "") in {"tier0", "tier1", "critical", "crownjewel"}:
            reasons.append("Classification tag · needs validation")
        if privilege == "Privileged":
            reasons.append("Broad role assignment · needs owner review")
        host = ", ".join(dict.fromkeys(filter(None, [row.get("host"), *row.get("hosts", [])])))
        rule = key.split("/")[-1] if kind not in ("publicips", "appservices") else ""
        path = "Direct VM public IP" if direct else PATHS[kind]
        if kind == "appgw_listeners":
            g["agw"].append([front, rule, host, "PUBLIC", row.get("pool")])
        if kind == "appservices":
            g["paas"].append([front, parent.get("kind"), host, "", parent.get("public_network"), "", LABELS[config]])
        conf = "High" if config in ("configured", "disabled", "unattached") else "Low"
        e = dict(tenant=tid, sid=s["id"], sub=sub, rg=group, id=f"E{len(d['ex'])+1:03d}", key=key,
                 assetIds=sorted({row["resource"], row["public_ip_id"], *row["targets"]} - {""}),
                 pn=pip.get("name", ""), ip=row["ip"], fqdn=pip.get("fqdn", ""), host=host,
                 cls=CLASSES[config], expl=LABELS[config], conf=conf, reachability=row["reachability"],
                 observations=row["observations"], refs=row["evidence"], graphIds=graph_ids,
                 entryNode=index.get((tid, "Public entry", key)), path=path, front=front, fe=rule,
                 ports=" ".join(filter(None, [row["protocol"], row["port"] or ", ".join(row.get("ports", []))])),
                 pool=row.get("pool", ""), be=be, tgt=", ".join(b["ip"] or b["name"] for b in be),
                 ttype="Unresolved backend" if not be and config=="configured" else "No confirmed backend" if not be else be[0]["type"],
                 priv=privilege, iam=iam, irisk="", alloc=pip.get("allocation", ""), reg=pip.get("location", ""),
                 vol=vol, palloc=", ".join(alloc), cj="Yes" if reasons else "Unassessed", cjw=reasons,
                 cjrn=len(candidates), cjr=[assets[k]["name"] for k in sorted(candidates)[:10]],
                 app=tags.get("app", ""), env=tags.get("env", ""), own=tags.get("own", ""), tier=tier,
                 pci=tags.get("pci", ""), asrc=sources.get("app", ""), esrc=sources.get("env", ""),
                 osrc=sources.get("own", ""), nm=[], tgth="", inf="", why="", note="")
        risk(e)
        g["ex"].append(len(d["ex"]))
        d["ex"].append(e)


def model(snapshot, changes, synthetic):
    graph, index = build_graph(snapshot)
    d = dict(tenants=sorted(snapshot["tenants"]), ex=[], subs=[], graph=graph, warn=[], cov=[],
             inventory=[], cloud=snapshot["cloud"], snapshot=snapshot["snapshot"], trends=trends.points(snapshot),
             aliases={k: t["name"] for k, t in snapshot["tenants"].items()},
             changes=changes, generated=snapshot["finished_utc"][:10], synthetic=synthetic,
             gaps=[["01", "Reachability", "Only matching observations count", "Scoped observations", "Review"],
                   ["02", "Role scope", "Effective permission unassessed", "Complete authorization evidence", "Review"],
                   ["03", "Network context", "Peering does not establish connectivity", "Route and policy evidence", "Review"]])
    for tid in d["tenants"]:
        t = snapshot["tenants"][tid]
        project_tenant(d, tid, t, index)
        for query, detail in sorted(t["coverage"].items()):
            d["cov"].append(dict(tenant=tid, query=query, **detail))
        stats = Counter(v["status"] for v in t["coverage"].values())
        missing = sum(count for k, count in stats.items() if k not in {"complete", "observed"})
        if missing:
            d["warn"].append(f"{tid} · {missing} inputs missing, incomplete or without paging confirmation.")
        d["warn"].extend(f"{tid} · {warning}" for warning in t["warnings"])
    for record in snapshot["unmatched"]:
        d["warn"].append("Unmatched tenant summary · " + record["status"])
    return d


def document(data):
    template = (ROOT / "report.html").read_text(encoding="utf-8")
    if "workbench" in data:
        template = template.replace("default-src 'none';", "default-src 'none'; connect-src 'self';", 1)
    for name in ("walk.js", "panels.js", "classifications.js", "reviews.js", "assets.js", "assets.css",
                 "dashboard.js", "dashboard.css", "impact.js", "executive.js", "impact.css", "impact-map.js", "impact-map.css"):
        template = template.replace("/*" + name + "*/", (ROOT / name).read_text(encoding="utf-8"))
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c").replace("&", "\\u0026")
    return template.replace("/*__DATA__*/null", payload, 1)


def render(out, snapshot, changes, previous, synthetic, baseline=None):
    start = perf_counter()
    data = model(snapshot, changes, synthetic)
    data["previous"] = previous
    data["trends"] = trends.merge(data["trends"], baseline or [])
    html = document(data)
    (out / "Azure_Tenant_Exposure_Map.html").write_text(html, encoding="utf-8")
    tables = write_exports(out / "combined", data, snapshot)
    return dict(report_ms=round((perf_counter()-start)*1000, 3), csv_rows=tables,
                graph_nodes=len(data["graph"]["nodes"]), graph_edges=len(data["graph"]["edges"]))
