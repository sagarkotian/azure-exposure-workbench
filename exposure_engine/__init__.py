"""Offline Azure exposure evidence engine. No Azure SDK or network access."""
from datetime import datetime, timezone
from time import perf_counter

from .identity import index_identity
from .inputs import VERSION, Source, guid, utc
from .inventory import enrich
from .network import index_network
from .store import save

__all__ = ["analyze", "compare", "save"]


def analyze(root, cloud="AzureCloud"):
    started = perf_counter()
    started_utc = datetime.now(timezone.utc).isoformat()
    source = Source(root, cloud)
    tenants = {}
    for folder, key, collected, summary, display_name, preflight in source.folders():
        if key in tenants:
            raise ValueError("Duplicate tenant ID in run")
        tenant_start = perf_counter()
        tables, coverage = source.tables(folder, summary)
        visible = sorted({guid(r.get("subscriptionid")) for r in tables["accessible_subscriptions"]
                          if r.get("state", "").lower() == "enabled"} - {""})
        graph = sorted({guid(r.get("subscriptionid")) for r in tables["subscriptions"]
                        if r.get("state", "").lower() == "enabled"} - {""})
        tenant = dict(name=display_name, identified=bool(guid(key)), collected=collected.isoformat() if collected else None,
                      visible=visible, subscriptions=graph, coverage=coverage,
                      assets={}, entries={}, attachments=[], assignments=[], warnings=[])
        if preflight == "Partial":
            tenant["warnings"].append("Partial preflight. Check subscription visibility and query probes in raw/run_manifest.json.")
        if not tenant["identified"]:
            tenant["warnings"].append("No verified tenant identifier. Comparisons disabled.")
        if not visible or visible != graph:
            tenant["warnings"].append("Subscription visibility missing or inconsistent.")
        links = index_identity(tables, tenant)
        index_network(tables, tenant, links, collected)
        enrich(tables, tenant)
        tenant["analysis_ms"] = round(1000 * (perf_counter() - tenant_start), 3)
        tenants[key] = tenant
    if not tenants and not source.unmatched:
        raise ValueError("No raw tenant exports or query summaries found")
    return dict(version=VERSION, cloud=cloud.lower(), snapshot=source.hash.hexdigest(),
                tenants=tenants, unmatched=source.unmatched, adapter="v7-raw",
                started_utc=started_utc, finished_utc=datetime.now(timezone.utc).isoformat(),
                analysis_ms=round((perf_counter() - started) * 1000, 3))


def _blocker(old, new, before, after):
    if not old or not new or not old["identified"] or not new["identified"]:
        return "tenant_unavailable"
    previous, current = utc(old["collected"]), utc(new["collected"])
    if not previous or not current or current < previous:
        return "collection_time_unavailable_or_reversed"
    if old["visible"] != new["visible"]:
        return "visibility_changed"
    row = before or after
    sub = row["resource"].split("/")[2]
    dependencies = set(row["dependencies"])
    if before and after:
        dependencies.update(after["dependencies"])
        if before["targets"] != after["targets"]:
            binding = {"lb_rules": "lb_members", "lb_nat_rules": "vm_nics",
                       "publicips": "vm_nics"}.get(row["kind"])
            if binding and any(t["coverage"][binding]["status"] != "complete" for t in (old, new)):
                return "backend_coverage"
    for tenant, present in ((old, before), (new, after)):
        if sub not in tenant["visible"] or tenant["visible"] != tenant["subscriptions"]:
            return "scope_unverified"
        if tenant["coverage"]["subscriptions"]["status"] not in {"complete", "reported"}:
            return "subscription_coverage"
        for query in sorted(dependencies):
            status = tenant["coverage"][query]["status"]
            # Positive rows survive legacy paging uncertainty. Absence requires
            # explicit completion or an observed, successful zero-row export.
            if status != "complete" and not (present and status == "reported"):
                return f"{query}_{status}"
    return None


def _config(entry):
    if not entry:
        return None
    # Identity, observation and row-order changes are separate from listener configuration.
    return {k: v for k, v in entry.items() if k not in {
        "evidence", "observations", "reachability", "principals", "dependencies"}}


def compare(previous, current):
    """Diff stable, tenant-scoped public addressing and rule configuration."""
    if (previous["cloud"], previous["version"]) != (current["cloud"], current["version"]):
        raise ValueError("Cannot compare different clouds or schema versions")
    changes = []
    for tenant in sorted(previous["tenants"].keys() | current["tenants"].keys()):
        old, new = previous["tenants"].get(tenant), current["tenants"].get(tenant)
        left, right = (old or {}).get("entries", {}), (new or {}).get("entries", {})
        for key in sorted(left.keys() | right.keys()):
            before, after = left.get(key), right.get(key)
            reason = _blocker(old, new, before, after)
            first, second = _config(before), _config(after)
            if reason:
                change = "unknown"
            elif first == second:
                continue
            elif before and after:
                change = "modified"
            else:
                change = "added" if after else "removed"
            changes.append(dict(tenant=tenant, id=key, change=change, reason=reason,
                                last_seen=(old if before else new)["collected"],
                                before=first, after=second))
    return changes
