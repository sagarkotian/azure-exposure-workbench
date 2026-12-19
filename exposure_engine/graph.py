"""Tenant-local evidence graphs. Scope membership and hypothetical neighbors are terminal."""
from collections import defaultdict, deque


class Graph:
    def __init__(self, model):
        self.nodes = model["nodes"]
        self.adj = (defaultdict(list), defaultdict(list))
        for idx, (a, b, kind, _, _) in enumerate(model["edges"]):
            if self.nodes[a]["tenant"] != self.nodes[b]["tenant"]:
                continue
            self.adj[0][a].append((b, kind, idx))
            self.adj[1][b].append((a, kind, idx))

    def walk(self, start, depth=3, *, reverse=False, network=False, readers=False,
             max_nodes=2000, max_edges=10000):
        """One shortest explanation per node, plus explicit visit and depth limits."""
        if not (0 <= start < len(self.nodes) and 1 <= depth <= 5 and max_nodes > 0 and max_edges > 0):
            raise ValueError("Invalid traversal parameters")
        paths, via = {start: [start]}, {start: []}
        queue = deque([start])
        scans, boundary = 0, False
        result = dict(paths=paths, via=via, truncated=False, boundary=False)
        while queue:
            source = queue.popleft()
            for target, kind, idx in self.adj[reverse][source]:
                scans += 1
                if scans > max_edges:
                    result["truncated"] = True
                    return result
                terminal = kind in {"member", "neighbor"}
                if reverse and terminal and source != start:
                    continue
                if kind in {"net", "neighbor", "peer"} and not network:
                    continue
                if kind == "read" and not readers:
                    continue
                if target in paths:
                    continue
                if len(paths[source]) > depth:
                    boundary = True
                    continue
                if len(paths) >= max_nodes:
                    result["truncated"] = True
                    return result
                paths[target] = paths[source] + [target]
                via[target] = via[source] + [idx]
                if reverse or not terminal:
                    queue.append(target)
        result["boundary"] = boundary
        return result


def asset_type(key):
    types = {"virtualmachines": "VM", "virtualmachinescalesets": "Scale set",
             "managedclusters": "AKS", "storageaccounts": "Storage account", "vaults": "Key Vault",
             "sites": "App Service", "containerapps": "Container app", "userassignedidentities": "Managed identity",
             "applicationgateways": "Application Gateway", "loadbalancers": "Load balancer",
             "networkinterfaces": "NIC", "publicipaddresses": "Public IP", "virtualnetworks": "Virtual network",
             "privateendpoints": "Private endpoint", "networksecuritygroups": "NSG",
             "azurefirewalls": "Firewall", "subscriptions": "Subscription", "resourcegroups": "Resource group"}
    return types.get(key.split("/")[-2], "Resource")


def identity_names(tenant):
    return {a["principal"]: tenant["assets"][a["identity"]]["name"]
            for a in tenant["attachments"] if a["identity"] in tenant["assets"]}


def build_graph(snapshot):
    """Compile indexes through shared scopes, never one grant per asset pair."""
    nodes, edges, index = [], [], {}
    for tenant_id, tenant in sorted(snapshot["tenants"].items()):
        assets = tenant["assets"]
        names = identity_names(tenant)
        scopes = {g["scope"] for g in tenant["assignments"]}

        def node(kind, key, label, tenant_id=tenant_id, **metadata):
            identity = (tenant_id, kind, key)
            if identity not in index:
                index[identity] = len(nodes)
                nodes.append(dict(type=kind, id=key, tenant=tenant_id, label=label, **metadata))
            return index[identity]

        def asset(key, assets=assets):
            item = assets.get(key, {})
            return node(asset_type(key), key, item.get("name") or key.split("/")[-1],
                        setting=item.get("public_network"))

        def principal(key, names=names):
            return node("Identity", key, names.get(key, key))

        def scope(key, assets=assets):
            return node("Role scope", key, assets.get(key, {}).get("name") or key.split("/")[-1])

        for key, item in sorted(assets.items()):
            if asset_type(key) in ("Subscription", "Resource group", "Public IP", "NIC", "Managed identity"):
                continue
            target = asset(key)
            parts = key.split("/")
            ancestors = ["/".join(parts[:end]) for end in range(3, len(parts)+1, 2)]
            for parent in ancestors:
                if parent in scopes:
                    edges.append([scope(parent), target, "member", "In scope · needs validation", item["evidence"]])
        for link in tenant["attachments"]:
            edges.append([asset(link["resource"]), principal(link["principal"]), "identity",
                          "Uses identity", link["evidence"]])
        for role in tenant["assignments"]:
            label = role["name"] or "Unresolved role"
            # The optional reader filter only covers explicitly named Reader roles.
            kind = "read" if label.lower() == "reader" else "role"
            edges.append([principal(role["principal"]), scope(role["scope"]), kind,
                          label + (" (conditional)" if role["conditional"] else ""), role["evidence"]])
        for key, row in sorted(tenant["entries"].items()):
            if row["configuration"] != "configured":
                continue
            entry = node("Public entry", key, row["ip"] or row.get("host") or key.split("/")[-1])
            for target in row["targets"]:
                workload = asset(target)
                nodes[workload]["public"] = True
                edges.append([entry, workload, "binding", "Configured binding", row["evidence"]])
        inbound = {peer for net in tenant["networks"].values() for peer in net["peers"]}
        for network, details in sorted(tenant["networks"].items()):
            local = node("Network context", network, network.split("/")[-1])
            hubs = [local]
            if network in inbound:
                hubs.append(node("Peered context", network, network.split("/")[-1]))
            for vm, ref in sorted(details["members"].items()):
                edges.append([asset(vm), local, "net", "VNet context", [ref]])
                for hub in hubs:
                    edges.append([hub, asset(vm), "neighbor", "Network hypothesis only", [ref]])
            for peer, ref in sorted(details["peers"].items()):
                if peer in tenant["networks"]:
                    edges.append([local, node("Peered context", peer, peer.split("/")[-1]),
                                  "peer", "Peering recorded", [ref]])
    return {"nodes": nodes, "edges": edges}, index


def rg(key):
    parts = key.split("/")
    return parts[4] if len(parts) >= 5 and parts[3] == "resourcegroups" else "(subscription)"


def role_view(grant):
    scope = grant["scope"]
    level = "Management group" if scope.startswith("/providers/") else asset_type(scope)
    broad = (grant["name"] or "").lower() in {"owner", "contributor", "user access administrator"} or (
        "*" in (grant["actions"] or []))
    tier = ("Privileged" if level in {"Subscription", "Management group"} else "Elevated") if broad else "Standard"
    return dict(role=grant["name"] or "Unresolved", scope=scope, level=level, tier=tier,
                conditional=grant["conditional"], evidence=grant["evidence"])
