# Build a PEM CA bundle that keeps certificate verification enabled on machines
# where antivirus or a corporate proxy inspects TLS (e.g. Kaspersky).
#
# It merges certifi's public roots with any local TLS-inspection roots found in
# the Windows certificate store. Run from the backend directory:
#
#   powershell -ExecutionPolicy Bypass -File .\make_ca_bundle.ps1
#
# Then add the printed LLM_CA_BUNDLE line to backend/.env and restart the API.

param(
    [string]$SubjectMatch = 'Kaspersky|Zscaler|Netskope|Fortinet|Sophos|ESET|Avast|AVG|Bitdefender|McAfee|Palo Alto|Cisco Umbrella'
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$certifi = Join-Path $root ".venv\Lib\site-packages\certifi\cacert.pem"
if (-not (Test-Path $certifi)) {
    throw "certifi bundle not found at $certifi. Create the backend venv first."
}

$certs = @(
    Get-ChildItem Cert:\LocalMachine\Root, Cert:\CurrentUser\Root -ErrorAction SilentlyContinue |
        Where-Object { $_.Subject -match $SubjectMatch -or $_.Issuer -match $SubjectMatch } |
        Sort-Object Thumbprint -Unique
)

$bundle = (Get-Content $certifi -Raw).TrimEnd()
foreach ($cert in $certs) {
    $b64 = [Convert]::ToBase64String($cert.RawData, 'InsertLineBreaks')
    $bundle += "`n-----BEGIN CERTIFICATE-----`n$b64`n-----END CERTIFICATE-----"
}
$bundle += "`n"

$outDir = Join-Path $root ".certs"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$outPath = Join-Path $outDir "ca-bundle.pem"
[System.IO.File]::WriteAllText($outPath, $bundle, (New-Object System.Text.UTF8Encoding($false)))

Write-Host "Wrote $outPath"
Write-Host "Exported $($certs.Count) inspection root certificate(s)."
Write-Host "Add this line to backend/.env, then restart the API:"
Write-Host ("LLM_CA_BUNDLE=" + $outPath.Replace('\', '/'))
