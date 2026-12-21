"""Strict, read-only adapter for v7 raw run folders. No discovery of adjacent runs."""
import csv
import hashlib
import io
import json
import re
import stat
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import UUID

QUERIES = """subscriptions resourcegroups publicips vm_nics lb_frontends lb_rules
lb_members lb_ip_members lb_nat_rules vmss_nics appgw_listeners appgw_rules
appgw_pools appgw_frontends appgw_pathmaps firewalls firewall_nat_rules
private_endpoints appservices nsg_internet_inbound role_assignments role_definitions
identities managed_identities keyvaults storage_accounts vnets dns_zones""".split()
AUX = ("accessible_subscriptions", "reachability")
VERSION = "2.0"
MAX_FILE = 64 * 1024 * 1024
REQUIRED_FIELDS = {
    "collection_summary": "tenant query status rows",
    "subscriptions": "id subscriptionid state",
    "accessible_subscriptions": "subscriptionid state",
    "publicips": "id ip ipconfigid",
    "vm_nics": "id ipconfigurationname vmresourceid",
    "role_assignments": "scope principalid roledefinitionid",
    "role_definitions": "roleguid",
    "managed_identities": "id principalid",
    "lb_frontends": "id feid pipid",
    "lb_members": "id poolid vmid",
    "lb_rules": "id feid rule",
    "lb_nat_rules": "id feid natrule",
    "appgw_frontends": "id feid pipid",
    "appgw_listeners": "id listenerid feid",
    "appgw_rules": "id listenerid rule",
    "appgw_pathmaps": "id urlpathmapid pathrule paths",
    "firewall_nat_rules": "id collection rule",
    "reachability": "resourceid publicip frontend protocol port origin result observedat",
}


def guid(value):
    try:
        uid = UUID(str(value))
        return str(uid) if uid.int else ""
    except ValueError:
        return ""


def utc(value):
    try:
        time = datetime.fromisoformat(value)
        if time.tzinfo:
            return time.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def arm(value):
    """Normalize complete Azure subscription resource IDs, never display names."""
    key = value.strip().lower().rstrip("/")
    if (len(key) > 2048 or re.search(r"[\x00-\x1f\\?#]", key)
            or any(part in ("", ".", "..") for part in key.split("/")[1:])):
        return ""
    parts = key.split("/")
    if len(parts) < 3 or parts[:2] != ["", "subscriptions"] or guid(parts[2]) != parts[2]:
        return ""
    pos = 3
    if parts[3:4] == ["resourcegroups"]:
        if len(parts) < 5:
            return ""
        pos = 5
    if len(parts) == pos or (len(parts) >= pos + 4 and parts[pos] == "providers"
                             and (len(parts) - pos) % 2 == 0):
        return key
    return ""


def subscription(key):
    return key.split("/")[2]


def safe_path(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Linked files and folders are not supported")
    return info


def number(value):
    return int(value) if value and value.isdecimal() and len(value) <= 12 else None


class Source:
    def __init__(self, root, cloud):
        self.root = Path(root)
        if not self.root.is_dir() or not re.fullmatch(r"[A-Za-z][A-Za-z0-9.-]{0,79}", cloud):
            raise ValueError("A run directory and cloud name are required")
        safe_path(self.root)
        self.hash = hashlib.sha256((VERSION + "/" + cloud.lower()).encode())
        self.total = 0
        self.summary = defaultdict(dict)
        for row in self.csv(self.root, "collection_summary") or []:
            name, query = row.get("tenant", "").casefold(), row.get("query", "").lower()
            if not name or not query or query in self.summary[name]:
                raise ValueError("Missing or duplicate tenant/query in collection summary")
            self.summary[name][query] = row

    def read(self, path):
        if not path.exists():
            return None
        info = safe_path(path)
        self.total += info.st_size
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE or self.total > 256 * 1024 * 1024:
            raise ValueError("Invalid export or offline import limit exceeded")
        data = path.read_bytes()
        self.hash.update(json.dumps([path.relative_to(self.root).as_posix(), len(data)]).encode())
        self.hash.update(hashlib.sha256(data).digest())
        return data.decode("utf-8-sig")

    def csv(self, folder, query):
        content = self.read(folder / (query + ".csv"))
        if content is None:
            return None
        if not content.strip():
            return []
        reader = csv.reader(io.StringIO(content, newline=""), strict=True)
        try:
            fields = [key.strip().lower() for key in next(reader)]
            required = REQUIRED_FIELDS.get(query, "id").split()
            if (not all(fields) or len(fields) != len(set(fields)) or len(fields) > 256
                    or "_ref" in fields or not set(required).issubset(fields)):
                raise ValueError(f"Invalid columns in {query}")
            rows = []
            for line in reader:
                if not line:
                    continue
                if len(line) != len(fields) or any("\x00" in v for v in line):
                    raise ValueError(f"Invalid CSV record in {query}")
                row = dict(zip(fields, (v.strip() for v in line)))
                row["_ref"] = f"{query}.csv#{reader.line_num}"
                rows.append(row)
            return rows
        except csv.Error as error:
            raise ValueError(f"Malformed CSV in {query}") from error

    def folders(self):
        aliases = set()
        for folder in sorted(self.root.iterdir()):
            if not folder.is_dir() or folder.name.casefold() == "combined":
                continue
            safe_path(folder)
            raw = self.read(folder / "tenant.json")
            if raw is None and not any((folder / (q + ".csv")).exists() for q in QUERIES):
                continue
            meta = json.loads(raw) if raw is not None else {}
            if not isinstance(meta, dict):
                raise ValueError("Invalid tenant metadata")
            alias = str(meta.get("name") or folder.name).strip().casefold()
            tenant = guid(meta.get("tenantId"))
            if raw is not None and not tenant:
                raise ValueError("Invalid tenant UUID")
            if not alias or alias in aliases:
                raise ValueError("Ambiguous tenant alias")
            aliases.add(alias)
            collected = utc(meta.get("collectedUtc"))
            key = tenant or "unidentified-" + hashlib.sha256(alias.encode()).hexdigest()[:24]
            yield (folder, key, collected, self.summary.get(alias, {}), str(meta.get("name") or folder.name),
                   meta.get("preflightStatus"))
        self.unmatched = [{"status": "failed" if "(sign-in)" in queries else "missing_folder",
                           "alias_digest": hashlib.sha256(alias.encode()).hexdigest()[:24]}
                          for alias, queries in sorted(self.summary.items()) if alias not in aliases]

    def tables(self, folder, summary):
        tables, coverage = {}, {}
        for name in [*QUERIES, *AUX]:
            start = perf_counter()
            record = summary.get(name, {})
            status = record.get("status", "").casefold()
            # Failed exports can contain stale or half-written records. Do not parse them.
            failed = "(sign-in)" in summary or status.startswith("fail")
            data = None if failed or status == "skipped" else self.csv(folder, name)
            expected = number(record.get("rows"))
            pages = number(record.get("pages"))
            complete = record.get("paginationcomplete", "").lower()
            reason = None
            if failed:
                state, reason = "failed", "collection_failed"
            elif status == "skipped":
                state = "skipped"
            elif data is None:
                state, reason = "unknown", "missing_export"
            elif name in AUX:
                state = "observed"
            elif not status:
                state, reason = "unknown", "missing_summary"
            elif status != "ok" or expected != len(data):
                state, reason = "partial", "status_or_row_mismatch"
            elif (complete and complete != "true") or (pages is not None and (pages == 0 or pages >= 500)):
                state, reason = "partial", "paging_incomplete"
            elif (complete == "true" and pages) or (not data and not record.get("pages")):
                state = "complete"
            else:
                # v7 never recorded the final page. A nonempty OK result is positive
                # evidence, but cannot establish that another row is absent.
                state, reason = "reported", "pagination_unverified"
            coverage[name] = dict(status=state, reason=reason, rows=None if data is None else len(data),
                                  expected=expected, pages=pages, required=record.get("required", "").lower() == "true",
                                  collection_ms=number(record.get("durationms")),
                                  import_ms=round(1000 * (perf_counter() - start), 3))
            tables[name] = [] if state in {"failed", "skipped", "partial"} else (data or [])
        return tables, coverage
