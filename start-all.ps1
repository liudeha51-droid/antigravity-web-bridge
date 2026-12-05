$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

Write-Host "[1/3] Starting agy_openai_bridge.py (127.0.0.1:17882)..."
Start-Process -FilePath "python" -ArgumentList (Join-Path $root "agy_openai_bridge.py") -WorkingDirectory $root -WindowStyle Hidden

Write-Host "[2/3] Starting server.py (127.0.0.1:18960)..."
Start-Process -FilePath "python" -ArgumentList (Join-Path $root "server.py") -WorkingDirectory $root -WindowStyle Hidden

$tunnelCfg = Join-Path $root "tunnel-config.yml"
if (Test-Path $tunnelCfg) {
    Write-Host "[3/3] Starting cloudflared tunnel..."
    Start-Process -FilePath "cloudflared" -ArgumentList @("tunnel", "--config", $tunnelCfg, "run") -WorkingDirectory $root -WindowStyle Hidden
} else {
    Write-Host "[3/3] tunnel-config.yml not found; skipped cloudflared (copy tunnel-config.example.yml to configure)."
}

Write-Host "Done. Local UI: http://127.0.0.1:18960/"
