# The wizard exchanges local metadata only. Authentication stays in Az.Accounts.
param([string]$RequestFile, [string]$ResultFile)
. (Join-Path $PSScriptRoot 'Collect-AzureExposure.ps1')
$request = Get-Content -LiteralPath $RequestFile -Raw -Encoding UTF8 | ConvertFrom-Json
function Complete-Setup($result) {
    ConvertTo-Json -InputObject $result -Depth 10 | Set-Content -LiteralPath $ResultFile -Encoding UTF8
}
if ($request.action -eq 'requirements') {
    Complete-Setup @{
        shell = $PSVersionTable.PSVersion.ToString()
        accounts = [bool](Get-Module -ListAvailable Az.Accounts)
        graph = [bool](Get-Module -ListAvailable Az.ResourceGraph)
    }
    return
}
Assert-Modules
[void](Disable-AzContextAutosave -Scope Process)
try { [void](Update-AzConfig -LoginExperienceV2 Off -Scope Process -ErrorAction Stop) } catch {}
if ($request.action -eq 'discover') {
    $options = @{Environment=$request.cloud; ErrorAction='Stop'; Scope='Process'}
    if ($request.tenant) { $options.Tenant = $request.tenant }
    if ($request.auth -eq 'device') { $options.UseDeviceAuthentication = $true }
    if ($request.auth -ne 'session') { [void](Connect-AzAccount @options) }
    $ctx = Get-AzContext -ErrorAction Stop
    if (!$ctx.Account.Id -or $ctx.Environment.Name -ne $request.cloud -or
        ($request.tenant -and $ctx.Tenant.Id -ne $request.tenant)) { throw 'No matching Azure session.' }
    $dirs = if ($request.tenant) { [pscustomobject]@{Id=$request.tenant; Name=$request.tenant} }
            else { Get-AzTenant -DefaultProfile $ctx -ErrorAction Stop }
    $items = foreach ($dir in $dirs) {
        $id = if ($dir.Id) { $dir.Id } else { $dir.TenantId }
        $state = 'Available'
        $subscriptions = @()
        try {
            $subscriptions = @(Get-AzSubscription -TenantId $id -DefaultProfile $ctx -ErrorAction Stop |
                Where-Object { $_.State -eq 'Enabled' } | ForEach-Object {
                    [pscustomobject]@{ id=[string]$_.Id; name=$_.Name }
                })
            if (!$subscriptions.Count) { $state = 'No enabled subscriptions' }
        } catch { $state = 'Sign in to this directory separately' }
        [pscustomobject]@{id=[string]$id; name=$dir.Name; subscriptions=$subscriptions; state=$state}
    }
    Complete-Setup @{account=[string]$ctx.Account.Id; tenants=@($items)}
} elseif ($request.action -eq 'check') {
    $checks = foreach ($tenant in $request.tenants) {
        $check = [ordered]@{ tenantId=$tenant.tenantId; status='Blocked'; authentication='Failed' }
        try {
            Connect-Tenant $tenant
            $null = Invoke-TenantPreflight $tenant $check
        } catch {
            $check.status = 'Blocked'
            $check.reason = if ($check.authentication -eq 'Failed') { 'Check account and sign-in.' }
                            else { 'Refresh subscriptions and check Resource Graph access.' }
        }
        [pscustomobject]$check
    }
    Complete-Setup @{checks=@($checks)}
} else { throw 'Unknown setup request.' }
