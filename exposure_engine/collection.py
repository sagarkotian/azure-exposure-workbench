"""Run the bundled PowerShell collector in isolation and import only its fresh output."""
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import analyze
from .inputs import guid, safe_path

ROOT = Path(__file__).resolve().parents[1]


def configuration(path, only):
    if not path.is_file():
        raise ValueError(f'Missing {path}. Copy tenants.example.json to tenants.json and fill in your tenant IDs.')
    config = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(config,dict) or not isinstance(config.get('tenants'),list):
        raise ValueError('Expected a tenants array in the configuration.')
    if only is not None and (not only.strip() or only.startswith('-')):
        raise ValueError('Specify an enabled tenant alias with --only.')
    selected = {}
    aliases = set()
    clouds = set()
    for tenant in config['tenants']:
        if not isinstance(tenant,dict) or type(tenant.get('enabled',True)) is not bool:
            raise ValueError('Each tenant needs a valid configuration with a boolean enabled flag.')
        if not tenant.get('enabled',True):
            continue
        name = tenant.get('name')
        if not isinstance(name,str) or not name.strip() or name!=name.strip():
            raise ValueError('Provide a nonempty tenant name without outer spaces.')
        if only and name.casefold()!=only.casefold():
            continue
        tid = guid(tenant.get('tenantId'))
        if not tid or tid!=str(tenant.get('tenantId')).lower() or tid in selected:
            raise ValueError('Enabled tenants need unique nonzero tenant IDs in standard GUID format.')
        cloud = tenant.get('azureEnvironment') or 'AzureCloud'
        if not isinstance(cloud,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9.-]{0,79}',cloud):
            raise ValueError('Invalid tenant cloud environment.')
        alias = re.sub('[^A-Za-z0-9._-]+','_',name).strip('_').lower()
        if alias in ('','.','..','combined') or alias in aliases:
            raise ValueError('Choose distinct usable tenant aliases. The combined folder is reserved.')
        aliases.add(alias)
        expected = tenant.get('expectedSubscriptionIds', [])
        if (not isinstance(expected, list)
                or any(not isinstance(s, str) or not guid(s) or guid(s) != s.lower() for s in expected)
                or len(set(map(str.lower, expected))) != len(expected)):
            raise ValueError('expectedSubscriptionIds must contain unique nonzero subscription GUIDs.')
        if 'subscriptionIds' in tenant:
            ids = tenant['subscriptionIds']
            if (not isinstance(ids, list) or not 1 <= len(ids) <= 1000
                    or any(not isinstance(i, str) or not guid(i) or guid(i) != i.lower() for i in ids)
                    or len(set(map(str.lower, ids))) != len(ids)):
                raise ValueError('Select 1 to 1000 distinct subscription IDs per tenant.')
        selected[tid] = name
        clouds.add(cloud.lower())
    if not selected:
        raise ValueError('No enabled tenant selected. Check --only and tenants.json.')
    if len(clouds)>1:
        raise ValueError('Use a separate run for each Azure cloud. Select a tenant with --only or use --tenants.')
    return selected,clouds.pop()


def collection_manifest(raw):
    path = raw/'run_manifest.json'
    safe_path(raw)
    safe_path(path)
    manifest = json.loads(path.read_text(encoding='utf-8-sig'))
    collection = manifest.get('collection') if isinstance(manifest,dict) else None
    if (not isinstance(collection,dict) or not isinstance(collection.get('tenants'),list)
            or not collection['tenants'] or not all(isinstance(t,dict) for t in collection['tenants'])):
        raise ValueError(f'Invalid Azure collection manifest in {raw}.')
    return collection


def verify_scope(collection,cloud):
    if any(str(t.get('environment','')).lower()!=cloud for t in collection['tenants']):
        raise ValueError('The raw collection cloud does not match the configured Azure environment.')


def collect(args):
    path = args.tenants.expanduser().absolute()
    selected,cloud = configuration(path,args.only)
    script = ROOT/'Collect-AzureExposure.ps1'
    if not script.is_file() or not (ROOT/'Run-Manifest.ps1').is_file() or not (ROOT/'queries').is_dir():
        raise ValueError('Collector files missing. Extract the full Workbench package before running.')
    shell = shutil.which('pwsh') or shutil.which('powershell')
    if not shell:
        raise ValueError('Install PowerShell and the Az.Accounts and Az.ResourceGraph modules to collect Azure data.')
    previous = None
    if args.previous:
        verify_scope(collection_manifest(args.previous),cloud)
        previous = analyze(args.previous,cloud)
    run_id = datetime.now(timezone.utc).strftime('%Y-%m-%d_%H%M%S_')+uuid4().hex[:10]
    run = args.output_root.expanduser().absolute()/run_id
    run.mkdir(parents=True,mode=0o700)
    raw = run/'raw'
    cmd = [shell,'-NoProfile','-File',str(script),'-TenantsFile',str(path),
           '-RunDirectory',str(raw),'-SkipBuild']
    if args.only:
        cmd.extend(['-Only',args.only])
    for enabled,flag in [(args.device_code,'-UseDeviceCode'),(args.force_login,'-ForceLogin'),
                         (args.sign_out,'-SignOut')]:
        if enabled:
            cmd.append(flag)
    print(f'Collecting {len(selected)} tenant(s) in {cloud}. Run folder: {run}',flush=True)
    if subprocess.run(cmd).returncode:
        raise ValueError(f'Azure collection stopped. Check the PowerShell error above and {run}.')
    if not (raw/'collection_summary.csv').is_file() or not (raw/'run_manifest.json').is_file():
        raise ValueError(f'Collection did not produce a summary and manifest in {raw}.')
    collection = collection_manifest(raw)
    verify_scope(collection,cloud)
    recorded = {guid(t.get('tenantId')):t.get('name') for t in collection['tenants']}
    if selected!=recorded or len(recorded)!=len(collection['tenants']):
        raise ValueError('Collected tenants do not match the requested tenant configuration.')
    status = collection.get('status')
    if status not in ('Completed','Partial'):
        raise ValueError(f'No successful Azure collection. Review {raw / "run.log"}.')
    print(f'Processing {status.lower()} collection from {raw}',flush=True)
    current = analyze(raw,cloud)
    if not current['tenants'].keys()<=selected.keys() or any(
            tenant['name']!=selected[key] for key,tenant in current['tenants'].items()):
        raise ValueError('Unexpected tenant identity in the raw collection.')
    if not any(c['required'] and c['status'] in ('complete','reported')
               for tenant in current['tenants'].values() for c in tenant['coverage'].values()):
        raise ValueError(f'No usable required Azure query succeeded. Review {raw / "run.log"}.')
    if status=='Partial' or current['unmatched']:
        print('WARNING: Partial Azure coverage. Review failed sign-ins and queries in Coverage before drawing conclusions.')
    return run/'report',current,previous
