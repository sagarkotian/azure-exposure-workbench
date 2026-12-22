<#
.SYNOPSIS
  Signs in to each Azure tenant listed in tenants.json, runs the read-only Azure Resource Graph
  queries in .\queries, saves the results as CSV per tenant, then builds the interactive
  exposure map (HTML) with Build-ExposureMap.ps1.

.DESCRIPTION
  * Read-only: only Azure Resource Graph SELECT-style queries. Nothing in Azure is changed.
  * No secrets: interactive sign-in only, Az context autosave is disabled for this process, so
    tokens stay in memory and are gone when the session ends. Tokens and account names are
    never written to the log or the output.
  * Needs the Reader role (or Resource Graph read access) on the subscriptions to be covered.
    Only subscriptions the signed-in identity can read are returned.

.PARAMETER TenantsFile   JSON file listing tenants (copy tenants.example.json to tenants.json).
.PARAMETER OutputRoot    Where run folders are created (default .\output).
.PARAMETER RunDirectory  Exact new directory reserved by the Python launcher for this run.
.PARAMETER Only          Run only these tenant names from the file.
.PARAMETER All           Run every tenant in the file, including entries marked "enabled": false.
.PARAMETER DnsInventoryCsv  Optional CSV of your DNS inventory to merge into Public_FQDN_IP_List.csv.
.PARAMETER OverridesFile Optional CSV of manual corrections (owner, application, verified target). See overrides.csv.
.PARAMETER SettingsFile Optional JSON mapping local resource tags and network appliance load balancer IDs.
.PARAMETER ReachabilityEvidenceFile Optional CSV of authorized reachability observations to include in the map.
.PARAMETER KeyVaultEvidenceFile Optional CSV of approved Key Vault reference and successful audit metadata.
.PARAMETER PreviousRun   Earlier run folder to compare with (writes combined\Changes_Since_Last_Run.csv). Default: newest earlier run.
.PARAMETER IncludeEntra  Phase 3: resolve principal names, expand groups and list Entra directory roles via Microsoft Graph (read-only GET/getByIds). Needs Directory.Read.All and RoleManagement.Read.Directory style read access; failures are logged and skipped.
.PARAMETER RedactOwners  Replace owner names with [redacted] in the HTML and CSVs.
.PARAMETER UseDeviceCode Use device-code sign-in instead of the browser.
.PARAMETER ForceLogin    Always prompt for sign-in, even if a session already exists.
.PARAMETER SkipBuild     Collect CSVs only; do not build the HTML map.
.PARAMETER SignOut       Disconnect from each tenant when finished.
.PARAMETER BuildFrom     Skip collection and build the map from an existing run folder.

.EXAMPLE
  .\Collect-AzureExposure.ps1
.EXAMPLE
  .\Collect-AzureExposure.ps1 -All -DnsInventoryCsv C:\data\dns.csv
.EXAMPLE
  .\Collect-AzureExposure.ps1 -Only 'Example Tenant A' -UseDeviceCode
.EXAMPLE
  .\Collect-AzureExposure.ps1 -BuildFrom .\output\<run-folder>
#>
[CmdletBinding()]
param(
    [string]$TenantsFile,
    # Short default path on purpose: Windows PowerShell 5.1 fails on paths over 260 characters.
    [string]$OutputRoot = (Join-Path ([Environment]::GetFolderPath('UserProfile')) 'AzureExposureOutput'),
    [string]$RunDirectory,
    [string[]]$Only,
    [switch]$All,
    [string]$DnsInventoryCsv,
    [string]$OverridesFile,      # manual owner / target corrections (default: overrides.csv next to the scripts)
    [string]$SettingsFile,
    [string]$ReachabilityEvidenceFile,
    [string]$KeyVaultEvidenceFile,
    [string]$PreviousRun,        # run folder to diff against (default: newest earlier run in OutputRoot)
    [switch]$IncludeEntra,      # also read Entra ID names, group members and directory roles via Microsoft Graph (read-only, needs Graph read permissions)
    [switch]$RedactOwners,       # blank owner names in HTML and CSVs before sharing
    [switch]$UseDeviceCode,
    [switch]$ForceLogin,
    [switch]$SkipBuild,
    [switch]$SignOut,
    [string]$BuildFrom,
    [int]$PageSize = 1000
)

$ErrorActionPreference = 'Stop'
if (-not $TenantsFile) { $TenantsFile = Join-Path $PSScriptRoot 'tenants.json' }
. (Join-Path $PSScriptRoot 'Run-Manifest.ps1')
$script:LogFile = $null

# queries: name = file in .\queries and output CSV name; Required marks the ones the map cannot work without
$QueryManifest = @(
    @{ Name = 'subscriptions';         Required = $true }
    @{ Name = 'resourcegroups';        Required = $false }
    @{ Name = 'publicips';             Required = $true }
    @{ Name = 'vm_nics';               Required = $true }
    @{ Name = 'lb_frontends';          Required = $true }
    @{ Name = 'lb_rules';              Required = $true }
    @{ Name = 'lb_members';            Required = $true }
    @{ Name = 'lb_ip_members';         Required = $false }
    @{ Name = 'lb_nat_rules';          Required = $false }
    @{ Name = 'vmss_nics';             Required = $false }
    @{ Name = 'appgw_listeners';       Required = $true }
    @{ Name = 'appgw_rules';           Required = $true }
    @{ Name = 'appgw_pools';           Required = $true }
    @{ Name = 'appgw_frontends';       Required = $true }
    @{ Name = 'appgw_pathmaps';        Required = $false }
    @{ Name = 'firewalls';             Required = $false }
    @{ Name = 'firewall_nat_rules';    Required = $false }
    @{ Name = 'private_endpoints';     Required = $false }
    @{ Name = 'appservices';           Required = $false }
    @{ Name = 'nsg_internet_inbound';  Required = $false }
    @{ Name = 'role_assignments';      Required = $false }
    @{ Name = 'role_definitions';      Required = $false }
    @{ Name = 'identities';            Required = $false }
    @{ Name = 'managed_identities';    Required = $false }
    @{ Name = 'keyvaults';             Required = $false }
    @{ Name = 'storage_accounts';      Required = $false }
    @{ Name = 'iam_resources';         Required = $false }
)

function Write-Log([string]$Message, [string]$Level = 'INFO') {
    $line = '[{0}] {1,-5} {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $Message
    switch ($Level) { 'WARN' { Write-Host $line -ForegroundColor Yellow } 'ERROR' { Write-Host $line -ForegroundColor Red } default { Write-Host $line } }
    if ($script:LogFile) { Add-Content -LiteralPath $script:LogFile -Value $line -Encoding UTF8 }
}

function Get-SafeName([string]$Name) { ($Name -replace '[^A-Za-z0-9._-]+', '_').Trim('_') }

function Assert-Modules {
    foreach ($m in 'Az.Accounts', 'Az.ResourceGraph') {
        if (-not (Get-Module -ListAvailable -Name $m)) {
            throw "Module $m is not installed. Run: Install-Module Az.Accounts, Az.ResourceGraph -Scope CurrentUser"
        }
        Import-Module $m -ErrorAction Stop
    }
}

function Connect-Tenant($Tenant) {
    $environment = if ($Tenant.azureEnvironment) { [string]$Tenant.azureEnvironment } else { 'AzureCloud' }
    $existing = $null
    if (-not $ForceLogin) {
        $existing = Get-AzContext -ListAvailable -ErrorAction SilentlyContinue |
            Where-Object { $_.Tenant -and $_.Tenant.Id -eq $Tenant.tenantId -and $_.Environment.Name -eq $environment -and
                (-not $Tenant.accountId -or ($_.Account -and $_.Account.Id -eq $Tenant.accountId)) } | Select-Object -First 1
    }
    if ($existing) {
        [void](Set-AzContext -Context $existing -ErrorAction Stop)
        Write-Log "Reusing existing session for tenant '$($Tenant.name)'."
    } else {
        $p = @{ Tenant = $Tenant.tenantId; Environment = $environment; ErrorAction = 'Stop'; WarningAction = 'SilentlyContinue' }
        if ($UseDeviceCode -or $Tenant.auth -eq 'device') { $p.UseDeviceAuthentication = $true }
        if ($Tenant.accountId) { $p.AccountId = $Tenant.accountId }
        if ($Tenant.noSubscriptions) { $p.SkipContextPopulation = $true }
        Write-Log "Signing in to tenant '$($Tenant.name)' ($($Tenant.tenantId)). Complete the prompt that appears."
        [void](Connect-AzAccount @p)
    }
    $context = Get-AzContext -ErrorAction Stop
    if ($context.Tenant.Id -ne $Tenant.tenantId -or $context.Environment.Name -ne $environment -or
        ($Tenant.accountId -and $context.Account.Id -ne $Tenant.accountId)) {
        throw 'The active Azure context did not match the configured tenant, cloud or account.'
    }
}

function ConvertTo-FlatRow($Row) {
    $o = [ordered]@{}
    foreach ($p in $Row.PSObject.Properties) {
        $v = $p.Value
        if ($null -eq $v) { $o[$p.Name] = '' }
        elseif ($v -is [string] -or $v -is [ValueType]) { $o[$p.Name] = $v }
        else { $o[$p.Name] = ($v | ConvertTo-Json -Compress -Depth 8) }
    }
    [pscustomobject]$o
}

function Invoke-GraphQuery {
    param([string]$Query, [string[]]$Subscriptions, [hashtable]$Metrics = @{ pages = 0; retries = 0 })
    $cmd = Get-Command Search-AzGraph
    $tenantScope = $cmd.Parameters.ContainsKey('UseTenantScope')
    $all = New-Object System.Collections.ArrayList
    $skipToken = $null
    $skip = 0
    $page = 0
    do {
        $page++
        $args2 = @{ Query = $Query; First = $PageSize; ErrorAction = 'Stop' }
        if ($tenantScope -and !$Subscriptions.Count) { $args2.UseTenantScope = $true } else { $args2.Subscription = $Subscriptions }
        if ($skipToken) { $args2.SkipToken = $skipToken } elseif ($skip -gt 0) { $args2.Skip = $skip }
        $resp = $null
        for ($try = 1; $try -le 4; $try++) {
            try { $resp = Search-AzGraph @args2; break }
            catch {
                $msg = $_.Exception.Message
                if ($try -lt 4 -and ($msg -match '429|throttl|too many requests|temporar')) {
                    $Metrics.retries++
                    $wait = 10 * $try
                    Write-Log "  throttled, retrying in ${wait}s (attempt $try)" 'WARN'
                    Start-Sleep -Seconds $wait
                } else { throw }
            }
        }
        $Metrics.pages++
        $hasData = $resp -and $resp.PSObject.Properties['Data']
        $rows = @(if ($hasData) { $resp.Data } elseif ($null -ne $resp) { $resp })
        foreach ($r in $rows) { if ($null -ne $r) { [void]$all.Add((ConvertTo-FlatRow $r)) } }
        $skipToken = $null
        if ($resp -and $resp.PSObject.Properties['SkipToken']) { $skipToken = $resp.SkipToken }
        # Resource Graph only returns a skip token when the result has an id column (all queries here do).
        # If no token comes back but the page is full, fall back to -Skip so rows are never silently dropped.
        if ($skipToken) { $more = $true }
        elseif ($rows.Count -ge $PageSize) { $skip = $all.Count; $more = $true }
        else { $more = $false }
    } while ($more -and $page -lt 500)
    if ($more) { throw "Resource Graph pagination reached the $page-page limit before the result was complete." }
    return , $all.ToArray()
}

function Read-QueryText([string]$Name) {
    $p = Join-Path $PSScriptRoot ("queries\{0}.kql" -f $Name)
    if (-not (Test-Path -LiteralPath $p)) { throw "Query file not found: $p" }
    $t = (Get-Content -LiteralPath $p -Raw)
    # strip full-line // comments
    ($t -split "`r?`n" | Where-Object { $_.Trim() -notmatch '^//' }) -join "`n"
}

# ---------------------------------------------------------------- Entra ID (Microsoft Graph), optional phase 3. Read-only. Token is held in memory only and never logged.
function Get-GraphToken([string]$TenantId) {
    $tk = Get-AzAccessToken -TenantId $TenantId -ResourceUrl $script:GraphBase -ErrorAction Stop
    $t = $tk.Token
    if ($t -is [System.Security.SecureString]) {
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($t)
        try { $t = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    }
    return $t
}
function Invoke-Graph([string]$Uri, [string]$Method = 'GET', $Body = $null) {
    if (([uri]$Uri).GetLeftPart([UriPartial]::Authority) -ne $script:GraphBase) {
        throw 'Microsoft Graph returned a URL outside the configured Microsoft Graph endpoint.'
    }
    $h = @{ Authorization = ('Bearer ' + $script:GraphToken); 'Content-Type' = 'application/json' }
    for ($i = 1; $i -le 5; $i++) {
        try {
            if ($null -ne $Body) { return Invoke-RestMethod -Method $Method -Uri $Uri -Headers $h -MaximumRedirection 0 -Body ($Body | ConvertTo-Json -Depth 5 -Compress) }
            return Invoke-RestMethod -Method $Method -Uri $Uri -Headers $h -MaximumRedirection 0
        } catch {
            $code = 0; try { $code = [int]$_.Exception.Response.StatusCode } catch {}
            if (($code -eq 429 -or $code -ge 500) -and $i -lt 5) { Start-Sleep -Seconds (2 * $i); continue }
            throw
        }
    }
}
function Get-GraphAll([string]$Uri) {
    $out = New-Object System.Collections.ArrayList
    while ($Uri) { $r = Invoke-Graph $Uri; foreach ($x in @($r.value)) { [void]$out.Add($x) }; $Uri = $r.'@odata.nextLink' }
    return , $out.ToArray()
}
function Invoke-EntraCollection($Tenant, [string]$Dir) {
    $raPath = Join-Path $Dir 'role_assignments.csv'
    if (-not (Test-Path -LiteralPath $raPath) -or (Get-Item -LiteralPath $raPath).Length -lt 3) { Write-Log '  Entra: no role_assignments.csv, skipped.' 'WARN'; return }
    $env = (Get-AzContext).Environment
    $graphUrls = @{
        AzureCloud = 'https://graph.microsoft.com'
        AzureUSGovernment = 'https://graph.microsoft.us'
        AzureChinaCloud = 'https://microsoftgraph.chinacloudapi.cn'
    }
    $script:GraphBase = if ($env.MicrosoftGraphUrl) { ([string]$env.MicrosoftGraphUrl).TrimEnd('/') } else { $graphUrls[$env.Name] }
    if ($script:GraphBase -notin @($graphUrls.Values) -and $script:GraphBase -ne 'https://dod-graph.microsoft.us') {
        Write-Log '  Entra: Microsoft Graph endpoint for this environment is unavailable.' 'WARN'
        return
    }
    try { $script:GraphToken = Get-GraphToken $Tenant.tenantId } catch { Write-Log '  Entra: could not get a Graph token for this sign-in.' 'WARN'; return }
    try {
        $ids = @(Import-Csv -LiteralPath $raPath -Encoding UTF8 | ForEach-Object { $_.principalId } | Where-Object { $_ } | Sort-Object -Unique)
        $princ = New-Object System.Collections.ArrayList
        for ($i = 0; $i -lt $ids.Count; $i += 1000) {
            $batch = @($ids | Select-Object -Skip $i -First 1000)
            $r = Invoke-Graph ($script:GraphBase + '/v1.0/directoryObjects/getByIds') 'POST' @{ ids = $batch; types = @('user', 'group', 'servicePrincipal') }
            foreach ($o in @($r.value)) {
                $typ = ([string]$o.'@odata.type') -replace '^#microsoft\.graph\.', ''
                $nm = [string]$o.displayName; if ($typ -eq 'user' -and $o.userPrincipalName) { $nm = '{0} ({1})' -f $o.displayName, $o.userPrincipalName }
                [void]$princ.Add([pscustomobject]@{ principalId = [string]$o.id; displayName = $nm; type = $typ })
            }
        }
        $princ | Export-Csv -LiteralPath (Join-Path $Dir 'entra_principals.csv') -NoTypeInformation -Encoding UTF8
        Write-Log ("  {0,-22} {1,6} principals named" -f 'entra_principals', $princ.Count)
    } catch { Write-Log ('  Entra principals not resolved (permission or throttling): ' + (($_.Exception.Message -split "`r?`n")[0])) 'WARN'; return }
    try {
        $mem = New-Object System.Collections.ArrayList
        foreach ($g in @($princ | Where-Object { $_.type -eq 'group' } | Select-Object -First 100)) {
            $ms = @(Get-GraphAll ($script:GraphBase + ('/v1.0/groups/{0}/transitiveMembers?$select=id,displayName,userPrincipalName&$top=999' -f $g.principalId)) | Select-Object -First 300)
            foreach ($m in $ms) { [void]$mem.Add([pscustomobject]@{ groupId = $g.principalId; memberId = [string]$m.id; memberName = $(if ($m.userPrincipalName) { '{0} ({1})' -f $m.displayName, $m.userPrincipalName } else { [string]$m.displayName }) }) }
        }
        $mem | Export-Csv -LiteralPath (Join-Path $Dir 'entra_group_members.csv') -NoTypeInformation -Encoding UTF8
        Write-Log ("  {0,-22} {1,6} rows" -f 'entra_group_members', $mem.Count)
    } catch { Write-Log ('  Entra group members not read: ' + (($_.Exception.Message -split "`r?`n")[0])) 'WARN' }
    try {
        $defs = @{}; foreach ($d in (Get-GraphAll ($script:GraphBase + '/v1.0/roleManagement/directory/roleDefinitions?$select=id,displayName'))) { $defs[[string]$d.id] = [string]$d.displayName }
        $have = @{}; foreach ($p in $princ) { $have[$p.principalId] = $p.displayName }
        $rows = New-Object System.Collections.ArrayList
        foreach ($a in (Get-GraphAll ($script:GraphBase + '/v1.0/roleManagement/directory/roleAssignments?$top=999'))) {
            if ($have.ContainsKey([string]$a.principalId)) { [void]$rows.Add([pscustomobject]@{ principalId = [string]$a.principalId; principalName = $have[[string]$a.principalId]; roleName = $defs[[string]$a.roleDefinitionId]; directoryScopeId = [string]$a.directoryScopeId }) }
        }
        $rows | Export-Csv -LiteralPath (Join-Path $Dir 'entra_directory_roles.csv') -NoTypeInformation -Encoding UTF8
        Write-Log ("  {0,-22} {1,6} rows" -f 'entra_directory_roles', $rows.Count)
    } catch { Write-Log ('  Entra directory roles not read: ' + (($_.Exception.Message -split "`r?`n")[0])) 'WARN' }
}

function Get-BuildParams([string]$Root) {
    $bp = @{ DataRoot = $Root }
    if ($DnsInventoryCsv) { $bp.DnsInventoryCsv = $DnsInventoryCsv }
    if ($OverridesFile) { $bp.OverridesFile = $OverridesFile }
    if ($SettingsFile) { $bp.SettingsFile = $SettingsFile }
    if ($ReachabilityEvidenceFile) { $bp.ReachabilityEvidenceFile = $ReachabilityEvidenceFile }
    if ($KeyVaultEvidenceFile) { $bp.KeyVaultEvidenceFile = $KeyVaultEvidenceFile }
    if ($PreviousRun) { $bp.PreviousRun = $PreviousRun }
    if ($RedactOwners) { $bp.RedactOwners = $true }
    return $bp
}

function Invoke-TenantPreflight($Tenant, $Check) {
    $Check.authentication = 'Context matched'
    $Check.status = 'Blocked'
    $expected = @()
    if ($Tenant.PSObject.Properties['expectedSubscriptionIds']) {
        if ($Tenant.expectedSubscriptionIds -isnot [array]) { throw 'Expected an array of subscription IDs.' }
        foreach ($id in $Tenant.expectedSubscriptionIds) {
            if ($id -isnot [string] -or $id -notmatch '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' -or
                [guid]$id -eq [guid]::Empty -or $id -in $expected) { throw 'Invalid or duplicate expected subscription ID.' }
            $expected += $id
        }
    }
    $visible = @()
    try {
        $visible = @(Get-AzSubscription -TenantId $Tenant.tenantId -ErrorAction Stop |
            Where-Object { $_.Id -and $_.State -eq 'Enabled' } | ForEach-Object { $_.Id } | Sort-Object -Unique)
        $Check.visibleEnabled = $visible.Count
    } catch {
        $Check.visibleEnabled = $null
        Write-Log '  Preflight subscription listing failed. Visibility is unknown.' 'WARN'
    }
    $restricted = $Tenant.PSObject.Properties['subscriptionIds']
    if ($restricted) {
        $ids = $Tenant.subscriptionIds
        if ($ids -isnot [array] -or !$ids.Count -or $ids.Count -gt 1000) {
            throw 'Select between 1 and 1000 enabled subscriptions per tenant.'
        }
        foreach ($id in $ids) {
            if ($id -isnot [string] -or $id -notin $visible) {
                throw 'A selected subscription is unavailable. Refresh your selection.'
            }
        }
        $visible = @($ids | Sort-Object -Unique)
        $Check.visibleEnabled = $visible.Count
        $Check.selectedSubscriptions = $visible
    }
    $legacy = -not (Get-Command Search-AzGraph).Parameters.ContainsKey('UseTenantScope')
    if ($legacy -and !$visible.Count) { throw 'No fallback subscription scope. Check sign-in and update Az.ResourceGraph.' }
    $queryScope = @()
    if ($legacy -or $restricted) { $queryScope = $visible }
    $queries = [ordered]@{
        subscriptions = "ResourceContainers | where type =~ 'microsoft.resources/subscriptions' | project id, subscriptionId, state=tostring(properties.state) | order by id asc"
        inventory = 'Resources | project id | take 1'
        network = "Resources | where type startswith 'microsoft.network/' | project id | take 1"
        roleAssignments = "AuthorizationResources | where type =~ 'microsoft.authorization/roleassignments' | project id | take 1"
        roleDefinitions = "AuthorizationResources | where type =~ 'microsoft.authorization/roledefinitions' | project id | take 1"
    }
    $graph = @()
    $Check.probes = [ordered]@{}
    $failed = 0
    foreach ($key in $queries.Keys) {
        try {
            $rows = Invoke-GraphQuery -Query $queries[$key] -Subscriptions $queryScope
            if ($key -eq 'subscriptions') {
                $graph = @($rows | Where-Object { $_.subscriptionId -and $_.state -eq 'Enabled' } |
                    ForEach-Object { $_.subscriptionId } | Sort-Object -Unique)
                $Check.graphEnabled = $graph.Count
            }
            $Check.probes[$key] = if ($rows.Count) { 'Observed' } else { 'Inconclusive' }
        } catch {
            $Check.probes[$key] = 'Query failed'
            $failed++
        }
        Write-Log "  Preflight $key - $($Check.probes[$key])"
    }
    if ($failed -eq $queries.Count) { throw 'All Resource Graph checks failed. Check the session, Reader scope and service availability.' }
    $matched = @($visible | Where-Object { $_ -in $graph })
    $Check.matchedEnabled = $matched.Count
    $Check.expectedCount = $expected.Count
    $Check.unconfirmedExpected = @($expected | Where-Object { $_ -notin $matched })
    $Check.status = if ($failed -or !$matched.Count -or $matched.Count -ne $visible.Count -or
        $matched.Count -ne $graph.Count -or $Check.unconfirmedExpected.Count) { 'Partial' } else { 'Ready' }
    $baseline = if ($expected.Count) { "$($expected.Count - $Check.unconfirmedExpected.Count)/$($expected.Count) expected confirmed" }
                else { 'expected subscription coverage unknown' }
    Write-Log ("  Preflight {0}: {1} enabled subscriptions confirmed by both sources, {2}. Check Reader scope for gaps." -f
        $Check.status,$matched.Count,$baseline) $(if ($Check.status -eq 'Partial') { 'WARN' } else { 'INFO' })
    return $queryScope
}

function Invoke-TenantCollection($Tenant, [string]$RunDir, $Preflight, [string[]]$subs) {
    $collectionStartedUtc = [DateTime]::UtcNow.ToString('o')
    $dir = Join-Path $RunDir (Get-SafeName $Tenant.name)
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $result = @()
    foreach ($q in $QueryManifest) {
        $out = Join-Path $dir ($q.Name + '.csv')
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $metrics = @{ pages = 0; retries = 0 }
        try {
            $text = Read-QueryText $q.Name
            $rows = Invoke-GraphQuery -Query $text -Subscriptions $subs -Metrics $metrics
            if ($rows.Count -gt 0) { $rows | Export-Csv -LiteralPath $out -NoTypeInformation -Encoding UTF8 }
            else { Set-Content -LiteralPath $out -Value '' -Encoding UTF8 }
            Write-Log ("  {0,-22} {1,6} rows  {2:N1}s" -f $q.Name, $rows.Count, $sw.Elapsed.TotalSeconds)
            $result += [pscustomobject]@{ Tenant = $Tenant.name; Query = $q.Name; Rows = $rows.Count; Status = 'OK'; Required = $q.Required; DurationMs = $sw.ElapsedMilliseconds; Pages = $metrics.pages; Retries = $metrics.retries }
        } catch {
            $m = ($_.Exception.Message -split "`r?`n")[0]
            $lvl = if ($q.Required) { 'ERROR' } else { 'WARN' }
            Write-Log ("  {0,-22} FAILED: {1}" -f $q.Name, $m) $lvl
            $result += [pscustomobject]@{ Tenant = $Tenant.name; Query = $q.Name; Rows = 0; Status = 'FAILED: ' + $m; Required = $q.Required; DurationMs = $sw.ElapsedMilliseconds; Pages = $metrics.pages; Retries = $metrics.retries }
        }
    }
    # Subscriptions this sign-in can see, to reconcile against what Resource Graph returned (finds missing access)
    $sw = [Diagnostics.Stopwatch]::StartNew()
    try {
        $acc = @(Get-AzSubscription -TenantId $Tenant.tenantId -ErrorAction Stop | ForEach-Object { [pscustomobject]@{ SubscriptionId = $_.Id; Name = $_.Name; State = [string]$_.State } })
        if ($Tenant.PSObject.Properties['subscriptionIds']) {
            $acc = @($acc | Where-Object { $_.SubscriptionId -in $subs })
        }
        $accessiblePath = Join-Path $dir 'accessible_subscriptions.csv'
        if ($acc.Count) { $acc | Export-Csv -LiteralPath $accessiblePath -NoTypeInformation -Encoding UTF8 }
        else { 'SubscriptionId,Name,State' | Set-Content -LiteralPath $accessiblePath -Encoding UTF8 }
        $result += [pscustomobject]@{ Tenant = $Tenant.name; Query = 'accessible_subscriptions'; Rows = $acc.Count; Status = 'OK'; Required = $false; DurationMs = $sw.ElapsedMilliseconds; Pages = $null; Retries = $null }
        Write-Log ("  {0,-22} {1,6} subscriptions visible to this sign-in" -f 'accessible_subs', $acc.Count)
    } catch {
        $m = ($_.Exception.Message -split "`r?`n")[0]
        Write-Log ("  accessible subscriptions not listed: {0}" -f $m) 'WARN'
        $result += [pscustomobject]@{ Tenant = $Tenant.name; Query = 'accessible_subscriptions'; Rows = 0; Status = 'FAILED: ' + $m; Required = $false; DurationMs = $sw.ElapsedMilliseconds; Pages = $null; Retries = $null }
    }
    if ($IncludeEntra) {
        try { Invoke-EntraCollection $Tenant $dir }
        finally { $script:GraphToken = $null; $script:GraphBase = $null }
    }
    @{ name = $Tenant.name; tenantId = $Tenant.tenantId; preflightStatus = $Preflight.status; collectionStartedUtc = $collectionStartedUtc; collectedUtc = [DateTime]::UtcNow.ToString('o') } |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $dir 'tenant.json') -Encoding UTF8
    return $result
}

# ---------------------------------------------------------------- main
function Main {
    if ($BuildFrom) {
        $script:LogFile = Join-Path $BuildFrom 'build.log'
        Write-Log "Building map from existing run folder $BuildFrom"
        $bp = Get-BuildParams $BuildFrom
        &(Join-Path $PSScriptRoot 'Build-ExposureMap.ps1') @bp
        return
    }
    if (-not (Test-Path -LiteralPath $TenantsFile)) { throw "Tenants file not found: $TenantsFile" }
    $cfg = Get-Content -LiteralPath $TenantsFile -Raw -Encoding UTF8 | ConvertFrom-Json
    $tenants = @($cfg.tenants | Where-Object { $All -or $_.enabled -ne $false })
    if ($Only) { $tenants = @($tenants | Where-Object { $Only -contains $_.name }) }
    $tenants = @($tenants | Where-Object { $_.tenantId -match '^[0-9a-fA-F-]{36}$' -and $_.tenantId -ne '00000000-0000-0000-0000-000000000000' })
    if (-not $tenants.Count) { throw 'No enabled tenants with a valid tenantId GUID found. Edit tenants.json.' }

    $tenantFolders = @($tenants | ForEach-Object { Get-SafeName $_.name })
    if (@($tenantFolders | Where-Object { !$_ -or $_ -in @('.', '..') }).Count -or
        @($tenantFolders | Sort-Object -Unique).Count -ne $tenants.Count) {
        throw 'Tenant names must produce distinct, usable folder names. Change the tenant display aliases in the configuration.'
    }
    $runName = '{0}_{1}' -f [DateTime]::UtcNow.ToString('yyyy-MM-dd_HHmmssfff'), [guid]::NewGuid().ToString('N').Substring(0, 6)
    $runDir = if ($RunDirectory) { $RunDirectory } else { Join-Path $OutputRoot $runName }
    New-Item -ItemType Directory -Path $runDir | Out-Null
    $script:LogFile = Join-Path $runDir 'run.log'
    Write-Log "Run folder: $runDir"
    if (([IO.Path]::GetFullPath($runDir)).Length -gt 140) {
        Write-Log 'Output path is long; files may fail to save (260 character limit). Use -OutputRoot with a short path such as C:\AzExp.' 'WARN'
    }
    Write-Log "PHASE 1 of 3: collect. Tenants to process: $($tenants.Count) ($(($tenants | ForEach-Object { $_.name }) -join ', ')). Read-only Resource Graph queries only."

    $runManifest = New-RunManifest $runDir
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $requested = @{}
    foreach ($t in $tenants) {
        $requested[$t.name] = [ordered]@{
            tenantId = $t.tenantId; environment = $(if ($t.azureEnvironment) { $t.azureEnvironment } else { 'AzureCloud' })
            startedUtc = $null; completedUtc = $null; durationMs = $null; signInDurationMs = $null; status = 'Not started'
            preflight = [ordered]@{ status = 'Not started'; authentication = 'Not checked' }
        }
    }
    $summary = @()
    $collection = [ordered]@{
        source = 'AzureResourceGraph'; status = 'In progress'; startedUtc = [DateTime]::UtcNow.ToString('o')
        completedUtc = $null; durationMs = $null; entraRequested = [bool]$IncludeEntra
        tenants = @(Get-ManifestCoverage $runDir $summary $requested)
    }
    $runManifest.collection = $collection
    Write-RunManifest $runDir $runManifest
    try {
    Assert-Modules
    [void](Disable-AzContextAutosave -Scope Process)
    # The "Select a tenant and subscription" picker is not needed: queries run at tenant scope.
    # Turn the new login experience off for this process only, so sign-in never waits for a choice.
    try { [void](Update-AzConfig -LoginExperienceV2 Off -Scope Process -ErrorAction Stop) }
    catch { Write-Log 'Could not disable the sign-in subscription picker; press Enter at the prompt to accept the default.' 'WARN' }

    foreach ($t in $tenants) {
        Write-Log "=== Tenant: $($t.name) ==="
        $tenantTiming = $requested[$t.name]
        $tenantTiming.startedUtc = [DateTime]::UtcNow.ToString('o')
        $tenantClock = [Diagnostics.Stopwatch]::StartNew()
        $stage = '(sign-in)'
        $check = $tenantTiming.preflight
        $check.status = 'Blocked'
        $check.authentication = 'Failed'
        try {
            Connect-Tenant $t
            $tenantTiming.signInDurationMs = $tenantClock.ElapsedMilliseconds
            $stage = '(preflight)'
            $scope = @(Invoke-TenantPreflight $t $check)
            if ($t.PSObject.Properties['subscriptionIds'] -and !$scope.Count) { throw 'Empty subscription selection.' }
            $stage = '(collection)'
            $summary += Invoke-TenantCollection $t $runDir $check $scope
        } catch {
            $m = ($_.Exception.Message -split "`r?`n")[0]
            Write-Log "Tenant '$($t.name)' skipped: $m" 'ERROR'
            $summary += [pscustomobject]@{ Tenant = $t.name; Query = $stage; Rows = 0; Status = 'FAILED: ' + $m; Required = $true; DurationMs = $tenantClock.ElapsedMilliseconds; Pages = $null; Retries = $null }
        } finally {
            if ($SignOut) { try { [void](Disconnect-AzAccount -ErrorAction SilentlyContinue) } catch {} }
            $tenantTiming.completedUtc = [DateTime]::UtcNow.ToString('o')
            $tenantTiming.durationMs = $tenantClock.ElapsedMilliseconds
        }
    }

    $summary | Export-Csv -LiteralPath (Join-Path $runDir 'collection_summary.csv') -NoTypeInformation -Encoding UTF8
    } catch {
        $collection.status = 'Failed'
        throw
    } finally {
        $collection.tenants = @(Get-ManifestCoverage $runDir $summary $requested)
        if ($collection.status -ne 'Failed') { $collection.status = Get-CollectionStatus $collection.tenants }
        $collection.completedUtc = [DateTime]::UtcNow.ToString('o')
        $collection.durationMs = $clock.ElapsedMilliseconds
        Write-RunManifest $runDir $runManifest
    }
    $bad = @($summary | Where-Object { $_.Status -ne 'OK' -and $_.Required })
    Write-Log ("Collected {0} query results; required failures: {1}" -f $summary.Count, $bad.Count) $(if ($bad.Count) { 'WARN' } else { 'INFO' })

    if ($SkipBuild) { Write-Log 'SkipBuild set: map not built.'; return }
    Write-Log 'PHASE 2 of 3: analyse. PHASE 3 of 3: write HTML and combined CSVs.'
    $bp = Get-BuildParams $runDir
    &(Join-Path $PSScriptRoot 'Build-ExposureMap.ps1') @bp
    Write-Log "Done. Open: $(Join-Path $runDir 'Azure_Tenant_Exposure_Map.html')"
}

# Allow dot-sourcing (used by the self-test) without running the main flow
if ($MyInvocation.InvocationName -ne '.') { Main }



