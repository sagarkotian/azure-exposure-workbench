# Azure Exposure Workbench

[![Live Demo](docs/live-demo.svg)](https://sagarkotian.github.io/azure-exposure-workbench/)

Azure Exposure Workbench connects public entry points, workloads, managed identities and Azure role assignments in one graph. Explore which resources could be affected if a workload were compromised, then preview how removing a relationship would change the modeled paths.

> [!IMPORTANT]
> **How to interpret the graph**
>
> The Workbench maps recorded configurations and possible connections. It does not scan for vulnerabilities, confirm exploitable attack paths or detect compromise. A public binding alone cannot prove internet reachability. A role assignment alone cannot prove effective access to data.
>
> Simulations leave Azure unchanged. Validate actual permissions, network controls and dependencies before acting. Missing paths can reflect incomplete collection or search limits.

![Overview dashboard showing the fictional tenant, public entry configurations, coverage and review priorities](docs/screenshots/dashboard.png)

## Try it without Azure

[Launch the synthetic demo](https://sagarkotian.github.io/azure-exposure-workbench/) in your browser. Open **Executive view** and select **Explore impact**. Select `kv-lab` to see **Path confidence**. The identity has a Contributor assignment, but the evidence does not establish whether it can read vault secrets.

Under **Compare a change**, remove the Contributor assignment. Four modeled paths disappear while the public binding to the VM remains. Select **Reset** to restore the original graph.

For offline use, open `demo/Azure_Tenant_Exposure_Map.html` from an extracted copy. The hosted and standalone demos use fictional data and browser storage. Use the local Workbench for Azure sign-in and SQLite reviews.

## Install and run locally

Install [Python 3.11 or newer](https://www.python.org/downloads/). No additional Python packages are required. Extract the [repository ZIP](https://github.com/sagarkotian/azure-exposure-workbench/archive/refs/heads/main.zip) and open a terminal in the folder containing `exposure_engine`, or clone with Git.

```sh
git clone https://github.com/sagarkotian/azure-exposure-workbench.git
cd azure-exposure-workbench
```

Start the local wizard.

```sh
python -m exposure_engine
```

Use `python3` or `py` if needed. Keep the terminal open. If the browser does not open, follow the private local URL printed there. Press **Ctrl+C** to stop.

Choose **Explore demo data**, **Open a saved collection** or **Connect to Azure**. The guided flow requires no JSON editing.

## Connect to Azure

Request Reader on your approved scope. Review the [permissions guide](AZURE_PERMISSIONS.md) before collecting.

1. **Readiness** checks PowerShell, Az.Accounts and Az.ResourceGraph. If modules are missing, run the displayed installation command in PowerShell and check again.
2. **Sign in** through Microsoft, use a device code in the terminal or reuse an available Azure session. You can enter a directory ID if automatic discovery misses a tenant. Microsoft may prompt again during checks or collection.
3. **Scope** lets you search discovered directories, add accounts and select enabled subscriptions. Use one cloud per run. Adding the same tenant again replaces its account.
4. **Preflight** compares the selection with subscription visibility and samples Resource Graph access. Resolve or deselect blocked tenants. Review partial results before continuing. Start collection to open the dashboard automatically.

Only selected subscriptions are passed to Resource Graph. Discovery lists accessible directories and subscriptions. You can remember selected IDs locally for the next discovery. The Workbench never asks for your Microsoft password.

Keep the session link, raw data, reports and SQLite files private. Reports contain embedded inventory even when filtered. The default collection folder is `~/AzureExposureOutput/`.

<details>
<summary>Screenshot tour of the dashboard, IAM map, blast radius and simulation</summary>

### 1. Read the dashboard

In **Overview** above, the example has three public IP records. Two have configured bindings and one is unattached. All three are untested. Open **Coverage** to see which inputs are missing from this deliberately partial dataset. A configured binding alone does not establish internet reachability.

### 2. Follow the IAM map

Open **Identity paths** and expand **2 assets under review in declared scope**. Follow `192.0.2.11` to the `reports` VM, its managed identity `mi-reporting`, and the subscription-level Contributor assignment. The vault and storage account fall within that scope. This evidence alone cannot establish whether the identity can read secrets or data.

![IAM map showing the reports VM, mi-reporting identity, Contributor assignment and two data stores in scope](docs/screenshots/iam-map.png)

### 3. Explore the blast radius

Close the identity panel and select **Executive view → Explore impact**. Select `kv-lab` to highlight its path. In the current configuration, solid lines show confirmed relationships, dashed lines show assumptions and dotted lines indicate missing evidence. **Needs validation** means the path relies on assumptions or has evidence gaps. Expand **Evidence and IDs** to inspect the sources.

During simulation, line styles show which paths change. The summary keeps the evidence for each route separate. To explore from the opposite direction, open **Identity paths** and select **Ways in** beside the vault.

![Selected Key Vault path with confirmed configuration, assumptions and missing evidence](docs/screenshots/blast-radius.png)

### 4. Compare a remediation

From **Executive view → Explore impact**, choose **Compare a change → Remove role assignment · Contributor**. The identity remains attached to the VM. Four scope paths disappear from this model, affecting `kv-lab`, `labreports`, `portal` and `worker`. The public binding remains. Select **Reset** to undo the preview.

![Remediation simulation showing the crossed Contributor relationship, two surviving connections and four interrupted resource paths](docs/screenshots/remediation.png)

**The simulation makes no changes in Azure.** A missing modeled path does not prove that access has been revoked. Review alternate grants, collection coverage and the selected hop limit before acting.

</details>

## Documentation

- [Command-line automation and configuration](docs/user-guide.md#run-an-azure-collection-from-the-command-line)
- [Saved collections and audit history](docs/user-guide.md#working-with-saved-collections)
- [Classify crown jewels](docs/user-guide.md#classify-assets)
- [Evidence and limitations](docs/user-guide.md#interpreting-the-evidence)
- [Testing](docs/user-guide.md#verification) and [demo deployment](docs/user-guide.md#updating-the-live-demo)
- [Security policy](SECURITY.md) and [MIT License](LICENSE)
