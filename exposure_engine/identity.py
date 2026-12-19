"""Index tenant-local attachments and declared assignment scope. Never infer effective access."""
import json
from collections import defaultdict

from .inputs import arm, guid, subscription


def sequence(value):
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, list) and all(isinstance(v, str) for v in parsed) else None


def resource(row, key="id"):
    value = arm(row.get(key, ""))
    if not value or (row.get("subscriptionid") and subscription(value) != row["subscriptionid"].lower()):
        raise ValueError("Invalid or inconsistent ARM reference in " + row["_ref"])
    return value


def index_identity(tables, tenant):
    assets, warnings = tenant["assets"], tenant["warnings"]
    for query in ("subscriptions", "resourcegroups", "publicips", "identities", "managed_identities",
                  "appservices", "storage_accounts", "keyvaults", "lb_frontends", "appgw_frontends",
                  "firewalls", "vm_nics"):
        for row in tables[query]:
            key = resource(row)
            value = assets.setdefault(key, dict(original_id=row["id"], name=row.get("name") or
                                                row.get("subname") or key.split("/")[-1], evidence=[]))
            value["evidence"].append(row["_ref"])
            if query in {"appservices", "storage_accounts", "keyvaults"}:
                setting = row.get("publicnetworkaccess", "").lower()
                value["public_network"] = setting if setting in ("enabled", "disabled") else "unknown"
                value["default_action"] = row.get("defaultaction", "") or "unknown"
            if query == "keyvaults":
                value["authorization"] = {"true": "rbac", "false": "access_policy"}.get(
                    row.get("rbacauth", "").lower(), "unknown")

    managed = defaultdict(dict)
    for row in tables["managed_identities"]:
        key = resource(row)
        if row.get("uamiid") and arm(row["uamiid"]) != key:
            raise ValueError("Inconsistent managed identity reference")
        managed[key][guid(row.get("principalid"))] = row["_ref"]

    # v7 emits one identity bag per workload. Conflicting copies may represent
    # different points in time and their union would invent a larger grant.
    profiles = defaultdict(dict)
    for row in tables["identities"]:
        signature = tuple(row.get(field, "").lower() for field in
                          ("systemprincipalid", "kubeletobjectid", "userassignedids"))
        profiles[resource(row)][signature] = row

    links = defaultdict(set)
    seen = set()
    for source, bags in profiles.items():
        if len(bags) != 1:
            warnings.append("Conflicting workload identities at " + next(iter(bags.values()))["_ref"])
            tenant["coverage"]["identities"].update(status="partial", reason="conflicting_profiles")
            continue
        row = next(iter(bags.values()))
        refs = [(role, guid(row[field]), "", []) for role, field in
                (("system", "systemprincipalid"), ("kubelet", "kubeletobjectid")) if row.get(field)]
        assigned = sequence(row.get("userassignedids"))
        if assigned is None:
            warnings.append(row["_ref"] + " malformed identity list")
        for raw in assigned or []:
            identity = arm(raw)
            candidates = managed.get(identity, {})
            if len(candidates) != 1:
                warnings.append(row["_ref"] + " unresolved or ambiguous managed identity")
                continue
            principal, ref = next(iter(candidates.items()))
            refs.append(("user", principal, identity, [ref]))
        for kind, principal, identity, extra in refs:
            if not principal:
                warnings.append(row["_ref"] + " missing principal ID")
                continue
            edge = (source, principal, kind, identity)
            if edge in seen:
                continue
            seen.add(edge)
            links[source].add(principal)
            tenant["attachments"].append(dict(resource=source, principal=principal, kind=kind,
                                              identity=identity, evidence=[row["_ref"], *extra]))

    definitions = defaultdict(dict)
    for row in tables["role_definitions"]:
        key = guid(row.get("roleguid"))
        if key:
            signature = tuple(row.get(f, "") for f in ("rolename", "actions", "dataactions"))
            definitions[key][signature] = row

    seen = set()
    for row in tables["role_assignments"]:
        principal = guid(row.get("principalid"))
        scope = arm(row.get("scope", ""))
        if not scope and row.get("scope", "").lower().startswith("/providers/microsoft.management/managementgroups/"):
            scope = row["scope"].lower()
        if not scope or not principal:
            warnings.append(row["_ref"] + " unresolved assignment scope or principal")
            continue
        role = guid(row.get("roledefinitionid", "").rstrip("/").split("/")[-1])
        candidates = definitions.get(role, {})
        definition = next(iter(candidates.values())) if len(candidates) == 1 else {}
        if not definition:
            warnings.append(row["_ref"] + " unresolved or ambiguous role definition")
        key = (row.get("id", "").lower(), scope, principal, role, row.get("condition", ""))
        if key in seen:
            continue
        seen.add(key)
        tenant["assignments"].append(dict(
            assignment_id=key[0], principal=principal, scope=scope, role_id=role,
            name=definition.get("rolename"), conditional=bool(row.get("condition")),
            actions=sequence(definition["actions"]) if "actions" in definition else None,
            data_actions=sequence(definition["dataactions"]) if "dataactions" in definition else None,
            permission_coverage="partial" if definition else "unknown",
            effective_access="not_assessed", data_access="not_established",
            evidence=[row["_ref"]] + ([definition["_ref"]] if definition else [])))
    return links
