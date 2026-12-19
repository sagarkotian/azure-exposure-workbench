"""v7-compatible column order, with trailing identity and evidence fields."""
import csv
import json
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

from .graph import asset_type, identity_names, rg, role_view
from .inputs import subscription


def cell(value):
    value = "" if value is None else str(value)
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_exports(folder, data, snapshot):
    columns = json.loads(Path(__file__).with_name("columns.json").read_text(encoding="utf-8"))
    if not data["previous"]:
        del columns["Changes_Since_Last_Run"]
    columns["Exposure_List"] += ["Entry ID", "Reachability", "Source references"]
    columns["Backend_Detail"] += ["Backend resource ID"]
    if data["previous"]:
        columns["Changes_Since_Last_Run"] += ["Entry ID", "Reason", "Before", "After"]
    folder.mkdir()
    counts = dict.fromkeys(columns, 0)
    subs = {s["id"]: s for s in data["subs"]}
    writers = {}
    with ExitStack() as stack:
        for name, fields in columns.items():
            f = stack.enter_context((folder / (name + ".csv")).open("x", newline="", encoding="utf-8-sig"))
            writers[name] = csv.writer(f, quoting=csv.QUOTE_ALL)
            writers[name].writerow(fields)

        def write(name, *values):
            if len(values) != len(columns[name]):
                raise ValueError(f"Incorrect export width for {name}")
            writers[name].writerow(map(cell, values))
            counts[name] += 1

        attached = set()
        for e in data["ex"]:
            s = subs[e["sid"]]
            base = [e["tenant"], s["name"]]
            common = [*base, e["rg"]]
            full = [*base, e["sub"]]
            names = sorted({n for n in (e["fqdn"], *e["host"].split(", ")) if n})
            status, risk, cj = e["expl"], e["rtier"], "Candidate" if e["cj"] == "Yes" else "Unassessed"
            stability = {"Low": "High", "High": "Low"}.get(e["vol"], e["vol"])
            write("Exposure_List", *full, " / ".join(s["mg"]), e["rg"], e["id"], e["ip"], e["pn"], e["reg"],
                  status, "Unverified", e["path"], e["front"], e["fe"], e["host"], e["ports"], e["tgt"],
                  e["tgth"], e["inf"], e["ttype"], e["palloc"], stability, e["why"], e["conf"], e["app"],
                  e["env"], e["own"], e["tier"], e["pci"], e["alloc"], e["note"], e["osrc"], e["asrc"],
                  e["priv"], "Unassessed", len(e["iam"]), "Declared relationships only", e["rsk"], risk,
                  " | ".join(e["rwhy"]), cj, " | ".join(e["cjw"]), "", "", ", ".join(names),
                  "Declared" if names else "", e["key"], e["reachability"], " | ".join(e["refs"]))
            for b in e["be"]:
                write("Backend_Detail", *full, e["rg"], e["id"], e["ip"], e["path"], e["pool"], b["ip"],
                      b["name"], b["type"], b["alloc"], stability, e["why"], b["id"] if b["id"].startswith("/") else "")
            for name in names:
                write("Public_FQDN_IP_List", e["tenant"], name, e["ip"], "Frontend", "Declared", status,
                      s["name"], e["rg"], e["pn"], e["front"], e["path"], e["tgt"], e["conf"],
                      "", "", "", "", "", "")
            if status == "Unattached":
                write("Cleanup_Candidates", *common, e["ip"], e["pn"], e["alloc"], e["path"], e["front"],
                      status, e["own"], e["osrc"], "Verify ownership and dependencies before any change")
            if not names and e["cls"] in ("exposed", "review"):
                write("Missing_Name_IPs", *common, e["id"], e["ip"], e["pn"], status, e["path"], e["front"],
                      e["tgt"], e["own"], "Review authoritative DNS")
            if cj == "Candidate":
                write("Crown_Jewels", *common, "Candidate", e["front"], e["ip"], e["id"], status,
                      " | ".join(e["cjw"]), risk, e["own"])
            for identity in e["iam"]:
                if e["cls"] in ("exposed", "review"):
                    attached.add((e["tenant"], identity["pr"]))
                for role in identity["roles"]:
                    write("IAM_Attack_Paths", *common, e["id"], e["ip"], status, e["path"], e["front"],
                          identity["res"], identity["rtype"], identity["kind"], identity["pr"], identity["pname"],
                          role["role"], role["level"], role["scope"], role["tier"], "", "", "", "", "", risk,
                          e["conf"], "Declared scope only. Effective access unassessed.")
        for s in data["subs"]:
            groups = s["rgs"]
            entries = [data["ex"][i] for g in groups for i in g["ex"]]
            c = Counter(e["cls"] for e in entries)
            write("Subscription_Summary", s["tenant"], s["name"], s["uuid"], s["state"], " / ".join(s["mg"]),
                  s.get("env"), s.get("app"), s.get("bu"), s["owner"], len(groups),
                  sum(len(g["vms"]) for g in groups), sum(g["pe"] for g in groups),
                  len({e["ip"] for e in entries if e["ip"]}), c["exposed"], c["review"], c["infra"], c["none"],
                  sum(e["cls"] == "exposed" and e["vol"] == "High" for e in entries),
                  sum(len(g["agw"]) for g in groups), "")
        for tid, t in snapshot["tenants"].items():
            principals = identity_names(t)
            for a in t["assignments"]:
                r = role_view(a)
                if r["tier"] != "Standard":
                    write("Privileged_Assignments", tid, r["role"], r["level"], a["scope"], "",
                          a["principal"], principals.get(a["principal"]), "", "", "",
                          (tid, a["principal"]) in attached, a["conditional"], "")
            for key, item in t["assets"].items():
                kind = asset_type(key)
                if kind not in ("Key Vault", "Storage account"):
                    continue
                base = [tid, subs[tid+"."+subscription(key)]["name"], rg(key)]
                write("Data_Store_Exposure", *base, kind, item["name"], "Unverified",
                      item.get("allowblobpublicaccess"), "Not assessed",
                      " | ".join(item.get(k, "") for k in ("public_network", "default_action", "authorization")))
                write("Crown_Jewels", *base, kind, item["name"], "", "", "Candidate",
                      "Data store, needs owner review", "", "")
            for network, net in t["networks"].items():
                for peer in net["peers"]:
                    if peer not in t["networks"]:
                        matches = [k for k, v in snapshot["tenants"].items() if peer in v["networks"]]
                        write("Cross_Tenant_Peerings", network, tid, subscription(network), peer,
                              matches[0] if len(matches)==1 else "Unresolved", subscription(peer),
                              "Inventory only. Cross-tenant traversal disabled.")
        for c in data["changes"]:
            old, new = c["before"] or {}, c["after"] or {}
            row = new or old
            write("Changes_Since_Last_Run", c["change"], c["tenant"], row["ip"], row["kind"], row["resource"],
                  row.get("listener"), old.get("configuration"), new.get("configuration"),
                  ", ".join(old.get("targets", [])), ", ".join(new.get("targets", [])), data["previous"],
                  c["id"], c["reason"], json.dumps(old), json.dumps(new))
    return counts
