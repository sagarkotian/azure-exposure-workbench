function New-RunManifest([string]$Root) {
    [ordered]@{
        schemaVersion = 1
        runId = Split-Path -Leaf ((Resolve-Path -LiteralPath $Root).Path.TrimEnd('\', '/'))
        collection = $null
        build = $null
    }
}

function Write-RunManifest([string]$Root, $Manifest) {
    $path = Join-Path $Root 'run_manifest.json'
    $temporary = Join-Path $Root ('.run-manifest-' + [guid]::NewGuid().ToString('N'))
    $backup = $temporary + '.bak'
    try {
        [IO.File]::WriteAllText($temporary, (ConvertTo-Json -InputObject $Manifest -Depth 12), (New-Object Text.UTF8Encoding($false)))
        if ([IO.File]::Exists($path)) {
            [IO.File]::Replace($temporary, $path, $backup)
        } else {
            [IO.File]::Move($temporary, $path)
        }
    } finally {
        if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
        if ([IO.File]::Exists($backup)) { [IO.File]::Delete($backup) }
    }
}

function Read-RunManifest([string]$Root) {
    $path = Join-Path $Root 'run_manifest.json'
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) { return New-RunManifest $Root }
    $existing = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($existing.schemaVersion -ne 1) { throw 'Unsupported run manifest version.' }
    return [ordered]@{
        schemaVersion = $existing.schemaVersion
        runId = $existing.runId
        collection = $existing.collection
        build = $existing.build
    }
}

function ConvertTo-ManifestCount($Value) {
    $count = 0L
    if ([long]::TryParse([string]$Value, [ref]$count) -and $count -ge 0) { return $count }
    return $null
}

function Get-ManifestCoverage([string]$Root, $Summary, $RequestedTenants = @{}) {
    $directories = @{}
    foreach ($dir in Get-ChildItem -LiteralPath $Root -Directory) {
        $metaPath = Join-Path $dir.FullName 'tenant.json'
        $meta = if (Test-Path -LiteralPath $metaPath -PathType Leaf) {
            try { Get-Content -LiteralPath $metaPath -Raw -Encoding UTF8 | ConvertFrom-Json } catch { $null }
        }
        if ($meta.name) { $directories[[string]$meta.name] = $dir.FullName }
        elseif ((Test-Path -LiteralPath (Join-Path $dir.FullName 'publicips.csv')) -or
            (Test-Path -LiteralPath (Join-Path $dir.FullName 'subscriptions.csv'))) { $directories[$dir.Name] = $dir.FullName }
    }
    $names = @($RequestedTenants.Keys) + @($directories.Keys) + @($Summary | ForEach-Object { $_.Tenant })
    foreach ($name in @($names | Where-Object { $_ } | Sort-Object -Unique)) {
        $dir = $directories[$name]
        $timing = $RequestedTenants[$name]
        $graph = @(); $visible = @(); $visibleRecorded = $false; $graphRecorded = $false
        if ($dir) {
            $graphPath = Join-Path $dir 'subscriptions.csv'
            $visiblePath = Join-Path $dir 'accessible_subscriptions.csv'
            $graphRecorded = Test-Path -LiteralPath $graphPath -PathType Leaf
            $visibleRecorded = Test-Path -LiteralPath $visiblePath -PathType Leaf
            if ($graphRecorded) {
                $graph = @(Import-Csv -LiteralPath $graphPath -Encoding UTF8 | Where-Object subscriptionId | ForEach-Object { $_.subscriptionId } | Sort-Object -Unique)
            }
            if ($visibleRecorded) {
                $visible = @(Import-Csv -LiteralPath $visiblePath -Encoding UTF8 | Where-Object { $_.SubscriptionId -and (!$_.State -or $_.State -eq 'Enabled') } | ForEach-Object { $_.SubscriptionId } | Sort-Object -Unique)
            }
        }
        $missing = @($visible | Where-Object { $_ -notin $graph })
        $queries = @(foreach ($q in $Summary | Where-Object Tenant -eq $name) {
            $exported = $null
            if ($q.Query -match '^[A-Za-z0-9_]+$') {
                $exported = [bool]($dir -and (Test-Path -LiteralPath (Join-Path $dir ($q.Query + '.csv')) -PathType Leaf))
            }
            [pscustomobject][ordered]@{
                name = $q.Query
                status = $(if ($q.Status -ne 'OK') { 'Failed' } elseif ($exported -eq $false) { 'Missing export' } else { 'Succeeded' })
                required = [string]$q.Required -eq 'True'
                rows = ConvertTo-ManifestCount $q.Rows
                pages = ConvertTo-ManifestCount $q.Pages
                retries = ConvertTo-ManifestCount $q.Retries
                durationMs = ConvertTo-ManifestCount $q.DurationMs
                exportPresent = $exported
            }
        })
        $status = if (!$queries.Count) { if ($timing.status) { $timing.status } else { 'Not recorded' } }
        elseif (!($queries | Where-Object status -eq 'Succeeded')) { 'Failed' }
        elseif (($queries | Where-Object status -ne 'Succeeded') -or $missing.Count -or $timing.preflight.status -eq 'Partial') { 'Partial' }
        else { 'Completed' }
        [pscustomobject][ordered]@{
            name = $name
            tenantId = $timing.tenantId
            environment = $timing.environment
            status = $status
            startedUtc = $timing.startedUtc
            completedUtc = $timing.completedUtc
            durationMs = $timing.durationMs
            signInDurationMs = $timing.signInDurationMs
            preflight = $timing.preflight
            visibleSubscriptionsRecorded = $visibleRecorded
            graphSubscriptionsRecorded = $graphRecorded
            visibleEnabledSubscriptions = $visible
            graphSubscriptions = $graph
            missingVisibleSubscriptions = $missing
            queries = $queries
        }
    }
}

function Get-CollectionStatus($Coverage) {
    if (!$Coverage -or !($Coverage | Where-Object status -ne 'Not recorded')) { return 'Not recorded' }
    if (!($Coverage | Where-Object status -ne 'Failed')) { return 'Failed' }
    if ($Coverage | Where-Object status -ne 'Completed') { return 'Partial' }
    return 'Completed'
}
