# Azure Exposure Workbench

[![Live Demo](docs/live-demo.svg)](https://sagarkotian.github.io/azure-exposure-workbench/)

Explore fictional Azure resources in your browser. No installation, download or Azure sign-in required.

Trace a public Azure entry point to its workload, managed identity and role assignments. See which resources fall within that scope, then simulate removing a relationship to find out which modeled paths would remain.

[Try the demo](#try-the-demo-without-azure) · [Install locally](#install-and-run-locally) · [Screenshot tour](#screenshot-tour) · [Collect from Azure](#run-an-azure-collection) · [Security policy](SECURITY.md) · [MIT License](LICENSE)

![Overview dashboard showing the fictional tenant, public entry configurations, coverage and review priorities](docs/screenshots/dashboard.png)

## Try the demo without Azure

[Open the live demo](https://sagarkotian.github.io/azure-exposure-workbench/) and choose **Executive view** then **Explore impact**. Under **Compare a change**, choose **Remove role assignment** to see which paths remain. Changes stay in your browser. Use only fictional data on the public site.

**Prefer an offline copy?** Download the [repository ZIP](https://github.com/sagarkotian/azure-exposure-workbench/archive/refs/heads/main.zip), extract it, and open one of these files in a browser.

| File | Where you start |
| --- | --- |
| `demo/Azure_Tenant_Exposure_Map.html` | The dashboard with fictional resources and a previous collection |
| `demo/Interactive_Impact_Graph.html` | A simulated role removal. Select **Reset** to see the original connections. |

Open the extracted files locally. GitHub's file preview shows the HTML source. The standalone demo uses browser storage for classifications. Choose the Python Workbench below for SQLite persistence, ownership and review history.

## Install and run locally

Install [Python 3.11 or newer](https://www.python.org/downloads/). The demo uses the Python standard library and needs no Azure modules. If you extracted the ZIP, open a terminal in the folder containing `exposure_engine`. Otherwise, clone the project with Git.

```sh
git clone https://github.com/sagarkotian/azure-exposure-workbench.git
cd azure-exposure-workbench
```

Check your Python version and start the demo with fictional data.

```sh
python --version
python -m exposure_engine workbench
```

If your system uses `python3` or the Windows `py` launcher, substitute that command for `python` throughout. The browser opens a local session. If it does not open, use the private URL printed in the terminal. Keep the terminal running and press **Ctrl+C** to stop. Anyone with access to the live local session can read the report and edit reviews under your account.

## Screenshot tour

### 1. Read the dashboard

In **Overview** above, the example has three public IP records. Two have configured bindings and one is unattached. All three are untested. Open **Coverage** to see which inputs are missing from this deliberately partial dataset. A configured binding alone does not establish internet reachability.

### 2. Follow the IAM map

Open **Identity paths** and expand **2 assets under review in declared scope**. Follow `192.0.2.11` to the `reports` VM, its managed identity `mi-reporting`, and the subscription-level Contributor assignment. The vault and storage account fall within that scope. This evidence alone cannot establish whether the identity can read secrets or data.

![IAM map showing the reports VM, mi-reporting identity, Contributor assignment and two data stores in scope](docs/screenshots/iam-map.png)

### 3. Explore the blast radius

Close the identity panel and select **Executive view → Explore impact**. Select the `kv-lab` node to highlight its connections, then expand **Evidence and IDs**. To explore from the opposite direction, open **Identity paths** and select **Ways in** beside the vault.

![Blast radius graph connecting the public entry, VM, identity and role scope to four downstream resources](docs/screenshots/blast-radius.png)

### 4. Compare a remediation

From **Executive view → Explore impact**, choose **Compare a change → Remove role assignment · Contributor**. The VM still uses its identity. Four scope paths disappear from this model, affecting `kv-lab`, `labreports`, `portal` and `worker`. The public binding remains. Select **Reset** to undo the preview.

![Remediation simulation showing the crossed Contributor relationship, two surviving connections and four interrupted resource paths](docs/screenshots/remediation.png)

**The simulation makes no changes in Azure.** A missing modeled path does not prove that access has been revoked. Review alternate grants, collection coverage and the selected hop limit before acting.

## Run an Azure collection

Review [Azure permissions and preflight checks](AZURE_PERMISSIONS.md) before signing in. Request Reader at the approved scope in each tenant. Optionally configure `expectedSubscriptionIds` to detect missing subscriptions. This list does not restrict collection.

### One-time setup

Use Python 3.11 or later and PowerShell. The launcher uses `pwsh` when available and falls back to Windows PowerShell. Install the required modules in that shell. Create your local configuration only if it does not already exist.

```powershell
Install-Module -Name Az.Accounts, Az.ResourceGraph -Scope CurrentUser
if (-not (Test-Path -LiteralPath ./tenants.json)) {
    Copy-Item -LiteralPath ./tenants.example.json -Destination ./tenants.json
}
```

Edit `tenants.json` with a distinct name and directory GUID for each enabled tenant. Set `accountId` only if a tenant requires a specific sign-in. Do not put passwords or tokens in this file. The collector uses the subscriptions and resources visible to your sign-in. Keep the configuration, raw exports, logs, reports and databases private.

### Collect and open the Workbench

From the folder containing `exposure_engine`, run the following command.

```powershell
python -m exposure_engine run
```

Sign in when prompted. The launcher runs the bundled read-only PowerShell collector, analyzes that run in Python, and opens the local SQLite Workbench in your browser. Keep the terminal open while using it. Press Ctrl+C to stop. No Python packages or Azure CLI installation are required.

### Run options

| Option | Behaviour |
| --- | --- |
| `--tenants ./private/tenants.json` | Use another configuration file. |
| `--only "Example Tenant A"` | Collect one enabled tenant. Keep each run within one Azure cloud. |
| `--device-code`, `--force-login`, `--sign-out` | Use device sign-in, request fresh authentication, or disconnect after each tenant. |
| `--output-root ./private` | Choose where new timestamped folders are created. |
| `--previous ./private/earlier/raw` | Compare with an explicit earlier collection containing a matching cloud manifest. |
| `--no-open` | Start the local Workbench and print the session URL without opening a browser. |
| `--no-workbench` | Generate files and exit. Use this for noninteractive processing of existing exports. Live runs can still prompt for sign-in. |

The default location is `~/AzureExposureOutput/<run>/`. Each run keeps collection files in `raw/` and analysis in `report/`. To reopen it without collecting again, use `python -m exposure_engine workbench "<path-to-report-folder>"`. Classifications and audit history carry forward through the review database independently of `--previous`.

Partial results open with a coverage warning. Review the raw collection summary and Coverage panel for failed tenants or queries. A failed collector, missing manifest, or total lack of usable required queries stops the workflow. Retry with the same command after resolving the issue. A fresh folder is reserved each time. If analysis alone fails, preserve the raw folder for `import`.

## Working with saved collections

### Use a real collection

Open an existing Python output directory, or generate a report from a v7 raw collection and start the Workbench in one step.

```powershell
python -m exposure_engine workbench ./output/comparison
python -m exposure_engine import ./raw/current --previous ./raw/previous --out ./output/new
```

The first command needs the original `run_manifest.json`, `evidence.json` and `changes.json` together. Use trusted local output directories. Omit `--previous` for a single collection. A self-contained HTML file opened directly still uses browser storage and has no connection to SQLite.

### Move earlier decisions once

In the original browser profile, open your earlier standalone report. Under **Asset inventory**, choose the desired tenant scope and **Export decisions**. In the Python Workbench for the same resources, choose **Import decisions** and confirm the count. Repeat for any missing assets using a report that contains them. Imports keep the supplied review date and reason. The log records who imported them and when. Browser storage has no authenticated reviewer history to recover.

### Ownership and audit

In **Asset inventory**, select resources, enter an owner or team and choose **Set owner**. You can also set an owner while classifying. A blank owner during classification preserves the current assignment. To remove an owner, select **Set owner** with a blank field and confirm. The manual owner is separate from the Azure owner tag and from the reviewer. Clearing a classification keeps the owner.

**History** shows one asset. **Review history** shows changes for assets in the current inventory and selected tenant scope. Expand a revision to see its batch, snapshot and decision date. Each edit records the prior and resulting state, reason, UTC time and local process account. Undo adds a compensating event. Bulk saves are atomic. If another session has edited an asset, reload and review before retrying. Refresh to see other sessions' changes.

The Workbench binds only to 127.0.0.1. It uses a separate, per-user database across all reports. On Windows, the default is `%LOCALAPPDATA%\AzureExposureWorkbench\classifications.sqlite3`. Other systems use `$XDG_DATA_HOME/AzureExposureWorkbench` or `~/.local/share/AzureExposureWorkbench`. The built-in demo uses `demo.sqlite3`. You can specify a private local path with `--db` and reuse the same path for later collections. Keep it outside the source tree, report folders and shared drives. Stop all Workbench sessions before copying the database for a full backup. JSON exports contain current decisions only.

Treat the database as sensitive plaintext. Restrict access using the local account and disk permissions. The log blocks updates and deletes through normal SQLite operations. A person controlling the database file can alter it. The account label comes from the Python process, with no independent sign-in or identity verification. This version is designed for a single local operator.

## Portable reports

Analyze a local copy of v7 raw exports with Python 3.11 or later. The offline engine reads CSVs and tenant metadata, writes a separate evidence snapshot and makes no network requests. It has no package dependencies. The engine builds a new self-contained HTML report and CSV exports directly from the snapshot. The original collector and archived v7 report stay separate. Each invocation creates a new output directory and a version 2 SQLite store. Preserve previous databases and rebuild from raw exports for the new format.

### Generate a fresh synthetic report

Run these commands in the directory that contains `exposure_engine` and `tests`. Repeating the demo preserves existing reports and chooses the next available folder such as `demo-run-2` or `demo-run-3`. The terminal prints the full path to the new HTML report. Imports still require a fresh output directory.

```powershell
python -B -m exposure_engine demo --out ./demo-run --no-workbench
```

Open **demo/Azure_Tenant_Exposure_Map.html** from the extracted ZIP or **demo-run/Azure_Tenant_Exposure_Map.html** after running the command. It works offline in a browser. No server, sign-in or browser extensions are needed.

1. Select **All external assets → Flow diagram**. The fictional reports and portal VMs have public IP configurations. The unused address has no Internet link. All three addresses are untested.
2. Select **192.0.2.11** to inspect the exact attachment and declared role. Open **Blast radius** for reports. The example links reports to mi-reporting and a Contributor-like assignment in the subscription containing a vault and storage account. These are scope candidates only.
3. Open **Identity paths → kv-lab → Ways in** to trace the same evidence in reverse. Switch on network hypotheses only for what-if review.
4. Select **Changes** to see portal change from 192.0.2.42 to 192.0.2.12 on the same address resource.
5. Review **Coverage**. The small demo supplies ten completed queries and one observed subscription list. The remaining 19 inputs are unknown by design.

## Executive view and remediation comparisons

Open **Executive view** for a summary of the selected tenants across all list filters. Configured entries are public addresses or listeners with recorded configuration. An address and a listener can count separately. Only matching observations count as observed reachable. Zero observed successes can mean that no checks ran. Only assets explicitly marked as crown jewels count, including direct assets and those in declared role scopes. The top three checks prioritize entries with more linked crown jewels, then use the existing risk score.

1. Choose **Explore impact** on the example path. In the demo this starts with 192.0.2.11. Hover or tab to preview a resource’s connections. Click or press Enter to pin the highlight and see the path details below the graph. Open **Evidence and IDs** to distinguish similar names.
2. Under **Compare a change**, select **Remove role assignment · Contributor**. The current path to reports remains. The scope paths to kv-lab, labreports, portal and worker disappear in this model. A cross marks the proposed removal. **Reset** restores the original comparison. **Export comparison** includes the before and after paths and their evidence.
3. Try **Ways in** starting with kv-lab to reverse the question. Changing the direction, hop limit, optional Reader roles or network hypotheses resets the proposed change.

The graph combines both scenarios. A cross marks the simulated cut. Solid mint connections remain, dashed rose branches are interrupted, and lavender lines indicate alternate routes. Amber means the search could not establish the result. A shared connection can remain even if a downstream branch disappears. Select the percentage between the zoom buttons to fit the width. On larger graphs use the destination selector to step through groups of 12. The summary and CSV include the full bounded result across groups.

The comparison skips a single binding, identity attachment or role assignment on a displayed path. It repeats the same bounded search without changing Azure, stored evidence or classifications. A remaining alternate route appears alongside the original. The model reports one shortest explanation per destination. Counts exclude the starting point and do not enumerate every possible route. Results are limited to the selected hops and recorded evidence. Network hypotheses and scope membership are terminal. Neither confirms authorization or compromise. Search truncation makes missing destinations indeterminate. Validate both intended dependencies and actual permissions before making any operational change.

**Configured entries over time** in Executive view and Changes uses up to 12 dated collections per tenant. The SQLite Workbench stores summary counts, coverage, timestamps, tenant identifiers, scope hashes and snapshot IDs in the local review database as collections are opened. Cloud and demo histories are separate. Opening an older collection hides later dates. A standalone report includes its own collection and an explicit earlier baseline when available. Use `--previous` for per-rule changes. Missing tenant IDs or times are skipped. Striped bars show incomplete counts and a question mark indicates an incomplete zero. Changes are withheld for incomplete coverage or different subscription sets.

## Classify assets

Open **Asset inventory** in the sidebar to review the public and private resources captured by the collector. Check **Coverage** if an asset is missing. Subscriptions and resource groups serve as filters.

1. In the synthetic demo, search for `rg-data` to find a vault and a storage account. Filter by subscription, resource group, type or review status as needed.
2. Check individual rows, select the visible page with the header checkbox, or select all matches across pages. Changing filters clears the selection. A selection spanning tenants requires confirmation.
3. Enter an optional reason and choose **Mark crown jewel** or **Not a crown jewel**. **Clear decision** restores the initial candidate or unreviewed state. **Undo last change** reverses the most recent batch in the current session.
4. Open **Ways in** where available to review recorded relationships. The exposure list and blast radius distinguish directly linked assets from assets in a declared role scope. Marking business importance does not establish effective access, verify reachability or change the configuration score.

The report suggests candidates based on resource type, classification tags or broad identity roles. Only an explicit decision confirms a crown jewel. A resource without a tenant ID is read-only.

### Standalone HTML compatibility

Classify an asset once, then open the next report in the same regular Chrome profile. Decisions, reasons and review dates appear automatically, even without `--previous`. This also applies when reopening earlier reports built with this version. The evidence in each report stays frozen. Classification reflects your latest review.

To try it with the ZIP, open **demo/Earlier_Collection.html**, mark **pip-portal** in **Asset inventory**, and open **demo/Azure_Tenant_Exposure_Map.html**. The address changes from 192.0.2.42 to 192.0.2.12 and the decision stays with the resource.

- Decisions match on cloud, tenant ID and full Azure resource ID. Demo and private reports are separate. An IP address change does not break a match. Review assets that were deleted and recreated under the same ID.
- An asset missing from a collection keeps its stored decision. **Clear decision** removes the choice across collections. Only assets present in the open report are shown or exported.
- On first use, the report looks for decisions saved by earlier inventory builds in the same browser storage. It keeps the most recent recorded decision per asset. Older builds kept no history of clears, so review any conflicting prior choices once. Use the updated build for future reviews.
- The inventory shows a warning if browser storage cannot be read or written. Keep a backup before clearing browser data. Private sessions, other profiles, and browsers that isolate local files may not carry decisions over. Use a trusted profile for sensitive reports. Other local HTML files may share its storage.

**Export decisions** and **Import decisions** are available for backup and transfer. Export covers the active tenant selection regardless of inventory filters. Import previews the matching count and skips unknown resources. Use the same cloud and report mode for transfers.

**Export inventory (CSV)** includes the filtered rows and their current decisions. The original HTML, generated CSVs, evidence database and Azure resources remain unchanged. Decision files and CSVs contain resource identifiers and may contain sensitive notes. Store them privately.

### Reading the diagram

Each relationship counts as one hop. Search returns a shortest explanation per node within one to five hops. Scope membership and network neighbors are endpoints for review. No further workload authority is inferred through them. A missing path within these bounds does not demonstrate safety. Only explicit observed bindings start the public-entry graph. Private IP or name matches never grant identity links.

The browser stops traversal at 2,000 nodes or 10,000 inspected edges. It initially shows 12 end paths, expandable up to 250, with a CSV for the bounded result. The flow diagram shows the first 250 matching entries. Filter the list for a smaller view. Tenant filters limit presentation. Anyone with the file can read the complete embedded inventory, including other tenants.

Priority uses the available v7 configuration factors. Expand the drawer to see points and evidence. Possible crown jewels remain candidates for review. Role names and wildcards flag broad assignments. A displayed assignment is not proof of effective access. Network hypotheses are disabled by default. Connected peerings between recorded VNets in the same tenant may be included for review. Cross-tenant peerings stay in the inventory export only.

## Import a raw run

```powershell
python -B -m exposure_engine import ./raw/current --previous ./raw/previous --out ./output/comparison --no-workbench
```

Omit `--previous` for a single run. Use `--cloud` to set the cloud namespace for both inputs, defaulting to AzureCloud. Compare only exports from the same cloud. Provide the run directory, with `collection_summary.csv` at its root and one subfolder per tenant. Each subfolder should contain the original `tenant.json`, `subscriptions.csv`, `accessible_subscriptions.csv` and raw query CSVs. The importer ignores combined reports, configuration files and free-text failure messages. It does not select earlier runs automatically. Each input file has a 64 MiB limit and each raw run has a 256 MiB total limit. Use ordinary local files without symlinks or reparse points.

Use an access-controlled local output directory outside the raw runs. The output includes topology, identifiers and network observations in plaintext. Keep it out of source control, public issue reports and shared folders. A directory containing an incomplete write should be set aside and the command rerun with a fresh destination. SQLite transactions protect each snapshot. The application refuses to overwrite an existing output directory.

| Output | Meaning |
| --- | --- |
| Azure_Tenant_Exposure_Map.html | Portable interactive report with embedded data and offline navigation |
| combined/ | Eleven v7 CSV layouts plus Changes_Since_Last_Run.csv when a previous snapshot is supplied |
| `run_manifest.json` | Snapshot ID, cloud, import times, input coverage, available page and collection timings, warnings, unmatched tenant summaries and change counts |
| `evidence.json` | Current tenant-scoped assets, public IP and rule entries, attachments, declared assignments and source references. A reference such as `identities.csv#2` identifies the record's ending line. |
| `changes.json` | Added, modified, removed or unknown configuration entries with previous and current details. A removal means the entry left the inventory in scope. It does not prove the underlying resource was deleted. |
| `evidence.sqlite3` | Snapshot manifests and indexed records for the selected raw runs. Data is append-only through the importer. The same digest in one store is idempotent. |

## Interpreting the evidence

- **Scope** uses cloud, tenant UUID and full ARM resource ID. Principal IDs are scoped to the directory. Missing tenant metadata allows isolated inspection only. Duplicate directory IDs or aliases, malformed references and invalid CSV headers stop the import. Failed, skipped and partial exports cannot supply stale positive facts.
- **Coverage** requires matching row counts and query status. A nonempty legacy OK query lacks proof of its last page. It is labeled `reported`. It supports positive observations but cannot establish a missing entry. A successful empty export can establish absence when tenant, time, scope and relevant query coverage agree. A trusted exporter can supply `Pages` and `PaginationComplete` in the summary. Only positive page counts below the v7 guard of 500 and explicit completion are accepted as full nonempty paging evidence. Do not fabricate completion for legacy files.
- **Comparison** uses public IP IDs, Load Balancer rule and inbound NAT IDs, Application Gateway listeners, routing and path rules, firewall policy NAT rules and web site IDs. Named child IDs are reconstructed from their parent only when v7 omitted the child ID. Changes in ordering, assignment details and reachability do not change a listener's configuration. Rule or resource renames can appear as separate entries. Bare policy and path rules are retained with unknown exposure. Configuration coverage does not evaluate effective NSGs, network routes or complete URL routing.
- **Identity** uses exact VM and identity references. A principal list with no items means no supported attachment was resolved. Check coverage and warnings before interpreting it. All distinct assignments are retained independently of their display priority. The v7 role definition query returns only the first permission block and lacks exclusions. The engine records declared actions, data actions, conditions and scope. Effective authorization, group expansion, denies and actual activity remain unassessed. A declared data action alone never proves a successful read.
- **Reachability** defaults to `untested`. Optionally place a `reachability.csv` inside the corresponding tenant folder using the columns below. Use a public IP's full ID for both ResourceId and Frontend for address observations, or the load balancer ID and the full rule ID for a TCP/UDP listener. Match the exact address, protocol and port. The origin describes the observer. Results outside that origin and tuple remain unverified. Separate failures and successes produce `mixed`. Observations older than 24 hours at collection time are stale. Future or unmatched records generate warnings. No probing is performed.

```csv
ResourceId,PublicIP,Frontend,Protocol,Port,Origin,Result,ObservedAt
```

Use `Reachable` or `Not reachable` as the result and a timestamp with timezone. Only the supported address and load balancer transport observations are joined. v7 does not supply a resolved numeric Application Gateway frontend port.

## Updating the live demo

Every push to `main` runs the [Pages workflow](https://github.com/sagarkotian/azure-exposure-workbench/actions/workflows/pages.yml). It runs the Python tests and graph checks, builds a fresh fictional report, verifies its embedded dataset and publishes only the standalone page and license. No Azure credentials are required. A failed build skips deployment.

To rebuild without a code change, choose **Actions → Deploy synthetic Workbench demo → Run workflow** and select `main`. The downloadable examples in `demo/` are separate snapshots.

## Verification

Run the Python tests from the repository root.

```sh
python -B -m unittest discover -s tests -p "test_*.py" -v
```

Run `python -B tests/browser_impact.py "path/to/chrome"` for alternate paths, reverse comparisons, exports, evidence states, history and reset behavior. Run `python -B tests/browser_dashboard.py "path/to/chrome"` for mobile and desktop layout checks.

Run `python -B tests/browser_sqlite.py "path/to/chrome"` to verify SQLite across two server sessions, collections and fresh profiles. For standalone inventory checks, run `python -B tests/browser_inventory.py "path/to/chrome"` and `python -B tests/browser_persistence.py "path/to/chrome"`. All use fictional resources in disposable profiles.

Run `python -B tests/verify_graph_js.py` with Node.js installed, or `python -B tests/browser_m2.py` followed by the path to a local Chromium executable. The latter uses disposable browser profiles and synthetic input only.

The v7 column sequence is preserved. Some files append exact IDs and provenance. Internal keys and tenant UUIDs prevent same-name joins. The legacy Exposed count represents configured entries, with reachability reported independently. Fields without supporting evidence stay unassessed or blank. Duplicate hostname/address pairs from the same entry are consolidated. The new viewer uses raw Azure references and declared names. Optional legacy DNS enrichment, manual override files, group enrichment, and effective authorization evaluations are outside this adapter. The original PowerShell collector remains necessary for live collection. Live tenant validation, vulnerability correlation and applying changes in Azure remain outside this release.
