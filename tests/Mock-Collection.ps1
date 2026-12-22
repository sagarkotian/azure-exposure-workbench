# Synthetic providers for test_run.py. Never sign in or contact Azure.
param([string]$TenantsFile,[string]$RunDirectory,[switch]$SkipBuild,[string]$Only,
      [switch]$UseDeviceCode,[switch]$ForceLogin,[switch]$SignOut)
$ErrorActionPreference = 'Stop'
$source = Join-Path (Split-Path -Parent $PSScriptRoot) 'Collect-AzureExposure.ps1'
. $source @PSBoundParameters
function Assert-Modules {}
function Disable-AzContextAutosave { param($Scope) }
function Update-AzConfig { param($LoginExperienceV2, $Scope) }
function Connect-Tenant($Tenant) {
    $script:scenario = $Tenant.name
    if ($Tenant.name -eq 'Unavailable') { throw 'Synthetic sign-in failure' }
}
function Disconnect-AzAccount {}
$sub = '20000000-0000-4000-8000-000000000001'
function Get-AzSubscription {
    [CmdletBinding()]param($TenantId)
    if ($script:scenario -eq 'Restricted') {
        [pscustomobject]@{Id='20000000-0000-4000-8000-000000000002';Name='Excluded';State='Enabled'}
    }
    [pscustomobject]@{Id=$sub; Name='Example'; State='Enabled'}
}
function Search-AzGraph {
    [CmdletBinding()]param([string]$Query,[int]$First,[switch]$UseTenantScope,[string[]]$Subscription)
    if ($script:scenario -eq 'Restricted' -and ($UseTenantScope -or ($Subscription -join ',') -ne $sub)) {
        throw 'Subscription scope was widened'
    }
    $result = @()
    if ($script:scenario -eq 'Blocked') { throw 'Graph unavailable' }
    if ($script:scenario -eq 'Limited' -and $Query -match 'roleassignments.*take 1') { throw 'Probe failed' }
    if ($Query -match 'subName = name|project id, subscriptionId, state=') {
        $result = @([pscustomobject]@{id="/subscriptions/$sub";subscriptionId=$sub;state='Enabled';subName='Example'})
    } elseif ($Query -match 'ipVersion = tostring') {
        $id = "/subscriptions/$sub/resourcegroups/sample/providers/microsoft.network/publicipaddresses/example"
        $result = @([pscustomobject]@{id=$id;subscriptionId=$sub;pipId=$id;name='example';ip='192.0.2.11';ipConfigId=''})
    }
    [pscustomobject]@{Data=$result; SkipToken=$null}
}
Main
