# Azure permissions and collection coverage

The [fictional demo](https://sagarkotian.github.io/azure-exposure-workbench/) and local report viewer need no Azure account. Only live collection uses Azure credentials.

## What to request

Ask your Azure administrator for **Azure RBAC Reader** on each subscription approved for review, or on the lowest management group covering all of them. Repeat this for each tenant. Use a dedicated account and time-limited access where available. Activate eligible assignments before running the collector.

Reader is the recommended built-in role for the standard collection. An equivalent custom role may work. You do not need Contributor, Owner, Global Administrator, permission to assign roles, or access to secret values or blob contents.

| Capability | What the standard collector can inspect |
| --- | --- |
| Resource inventory | Visible subscriptions, groups, tags and resource configuration |
| Networking | Public IP bindings, network interfaces, listeners, rules and other supported network metadata |
| Identity and access management | Managed identity attachments, Azure role assignments and definitions visible at the granted scopes |
| Key Vault and storage | Resource configuration and declared role scope. No secret or object reads |

Resource group grants can produce a narrow view. Subscription-level access alone may miss assignments at parent management groups. Check inherited access separately. Azure Resource Graph filters results by access, so a successful response can still omit resources.

## Guided setup

Run `python -m exposure_engine` and choose **Connect to Azure**. Discovery reads tenant and enabled subscription metadata from your Azure session. Select 1 to 1,000 subscriptions per tenant. The wizard passes explicit IDs to Resource Graph for preflight and collection, then limits the visibility export to that selection. These checks concern selected scope only. They cannot detect other subscriptions hidden from both sources. Inherited assignments and linked resource references may include parent or related IDs.

If a selected subscription is no longer enabled or visible at preflight, that tenant is blocked. The wizard requires resolving or deselecting blocked tenants. The collector repeats the checks and skips any tenant that becomes blocked. Optional setup preferences in `setup.sqlite3` beside the reviews database store tenant and subscription IDs by cloud, separate from Azure authentication. A later saved selection replaces that cloud's previous choices. Always review restored selections.

## Configure the expected scope

For command-line automation, copy `tenants.example.json` to `tenants.json`. Replace the example IDs below with approved directory and subscription IDs. Supply the expected list from an independent inventory if possible. Never put tokens or passwords in this file.

```json
{
  "tenants": [
    {
      "name": "Example",
      "tenantId": "10000000-0000-4000-8000-000000000001",
      "enabled": true,
      "azureEnvironment": "AzureCloud",
      "expectedSubscriptionIds": ["20000000-0000-4000-8000-000000000001"]
    }
  ]
}
```

To restrict queries in CLI mode, add a separate `subscriptionIds` array with the approved subscription GUIDs. Without it the CLI retains its default visible scope.

**The expected list checks coverage only.** It does not filter the collection. The collector can read other visible subscriptions in that tenant. Use an appropriately scoped sign-in to limit visibility. An omitted or empty list leaves total subscription coverage unknown. Use unique nonzero GUIDs within each list.

## What happens before collection

Run `python -m exposure_engine run` after [installing the Azure modules](docs/user-guide.md#one-time-setup). Use `--only "Example"` for one tenant. For each selected tenant, the collector checks the active directory, Azure cloud and requested account, then compares enabled subscriptions from Azure PowerShell and Resource Graph. It checks inventory, networking, role assignments and role definitions with separate read-only queries returning at most one sample each.

| Result | Meaning and action |
| --- | --- |
| Ready | Both subscription sets match and are nonempty, all expected IDs are present, and the probes ran. Review final coverage before relying on results. |
| Partial | A probe failed, subscription visibility differed or could not be confirmed, or an expected ID was missing. Collection continues with a warning. Check account, scope, subscription state and service availability. |
| Blocked | Sign-in or context verification failed, all Resource Graph probes failed, or an older module lacked a usable subscription scope. The collector skips this tenant and tries the next one. |

**Observed** means a probe returned a record. **Inconclusive** means a successful query returned no records. **Query failed** may reflect access, throttling or service issues. None of these checks proves a specific role assignment or complete access to every resource. A tenant can be Ready with inconclusive samples.

Review the terminal and the private run folder. See `raw/run_manifest.json` under `collection.tenants[].preflight` for per-tenant results, including `unconfirmedExpected`. A null visible count means listing failed. Keep these IDs private. Check the Workbench coverage warning and final query results separately. A failed tenant is not an empty tenant.

## Outside the standard checks

The default Python launcher does not request Microsoft Graph directory enrichment. The optional PowerShell `-IncludeEntra` path is separate and requires a review of directory permissions and consent. The preflight does not test Entra group membership, Defender findings, effective authorization, network reachability or data-plane access. No external endpoint is probed.

Microsoft references: [Reader role](https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/general#reader) and [Resource Graph permissions](https://learn.microsoft.com/en-us/azure/governance/resource-graph/overview#permissions-in-azure-resource-graph).
