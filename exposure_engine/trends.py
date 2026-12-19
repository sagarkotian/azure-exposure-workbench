"""Tenant-level historical counts. Incomplete evidence never justifies a reduction."""
import hashlib
import json

from .inputs import utc

ENTRY_INPUTS = """subscriptions publicips vm_nics lb_frontends lb_rules lb_nat_rules
lb_members lb_ip_members appgw_frontends appgw_listeners appgw_rules appgw_pathmaps
appgw_pools firewalls firewall_nat_rules appservices""".split()


def points(snapshot):
    result = []
    if not snapshot:
        return result
    for tenant, t in snapshot['tenants'].items():
        when = utc(t['collected'])
        if not t['identified'] or not when:
            continue
        entries = [e for e in t['entries'].values() if e['configuration']=='configured']
        scope = sorted(set(t['visible']))
        aligned = bool(scope) and scope==sorted(set(t['subscriptions']))
        complete = (aligned and not t['warnings']
                    and all(t['coverage'].get(q, {}).get('status')=='complete' for q in ENTRY_INPUTS)
                    and all(e['resource'].split('/')[2] in scope for e in entries))
        result.append(dict(tenant=tenant, snapshot=snapshot['snapshot'], at=when.isoformat(timespec='microseconds'),
                           scope=hashlib.sha256(json.dumps(scope).encode()).hexdigest(),
                           configured=len(entries), observed=sum(e['reachability']=='observed_reachable' for e in entries),
                           complete=complete))
    return result


def timeline(data, store):
    """Remember each collection once per tenant. Do not leak later points when reopening history."""
    now = {p['tenant']:p for p in data['trends'] if p['snapshot']==data['snapshot']}
    result = []
    with store.transaction(write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS exposure_history (
            cloud TEXT, demo INTEGER, tenant TEXT, stamp TEXT, point TEXT NOT NULL,
            PRIMARY KEY(cloud,demo,tenant,stamp)) WITHOUT ROWID""")
        for point in data['trends']:
            db.execute('INSERT OR IGNORE INTO exposure_history VALUES (?,?,?,?,?)',
                       (*store.scope,point['tenant'],point['at'],json.dumps(point)))
        for tid, current in now.items():
            key = (*store.scope,tid)
            rows = db.execute("""SELECT point FROM exposure_history WHERE cloud=? AND demo=? AND tenant=?
                                 AND stamp<? ORDER BY stamp DESC LIMIT 11""", (*key,current['at']))
            result.extend(json.loads(r[0]) for r in rows)
    return merge(list(now.values()), result)


def merge(current, earlier):
    points_by_tenant = {}
    for p in current:
        points_by_tenant[p['tenant']] = [p]
    for p in earlier or []:
        if not isinstance(p,dict) or not isinstance(p.get('tenant'),str):
            continue
        group = points_by_tenant.get(p['tenant'])
        stamp = utc(p.get('at'))
        if not group or not stamp or stamp>=utc(group[0]['at']):
            continue
        if (not all(type(p.get(k)) is int and p[k]>=0 for k in ('configured','observed'))
                or not isinstance(p.get('snapshot'),str) or not isinstance(p.get('scope'),str)
                or type(p.get('complete')) is not bool):
            continue
        if p['snapshot']==group[0]['snapshot'] or p['observed']>p['configured']:
            continue
        group.append(dict(tenant=p['tenant'],snapshot=p['snapshot'],scope=p['scope'],
                          at=stamp.isoformat(timespec='microseconds'),complete=p['complete'],
                          configured=p['configured'],observed=p['observed']))
    out = []
    for group in points_by_tenant.values():
        unique = {p['at']:p for p in group}
        out.extend(sorted(unique.values(),key=lambda p:p['at'])[-12:])
    return out
