# Store the Groq API key in backend/.env without echoing it.
#
# Usage (from the backend directory):
#   powershell -ExecutionPolicy Bypass -File .\set_groq_key.ps1
#
# If GROQ_API_KEY is already set in the current shell it is reused; otherwise
# you are prompted with a masked input. Only the key length is printed.

$ErrorActionPreference = "Stop"
$envPath = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path $envPath)) {
    throw ".env not found next to this script."
}

$key = $env:GROQ_API_KEY
if (-not $key -or $key.Trim().Length -eq 0) {
    $secure = Read-Host -AsSecureString "Groq API key"
    $credential = [PSCredential]::new("x", $secure)
    $key = $credential.GetNetworkCredential().Password
}

$key = $key.Trim()
if ($key.Length -lt 20) {
    throw "That key looks too short ($($key.Length) characters). Nothing was written."
}

$lines = @(Get-Content $envPath | Where-Object { $_ -notmatch '^\s*GROQ_API_KEY\s*=' })
$lines += "GROQ_API_KEY=$key"

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines($envPath, [string[]]$lines, $utf8NoBom)

Write-Host "Saved GROQ_API_KEY to backend/.env (length=$($key.Length))."
Write-Host "Restart the backend so the cached settings reload."
