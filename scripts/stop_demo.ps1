# Stop the demo servers that scripts\start_demo.ps1 started (each with everything it launched).
#
#   powershell -ExecutionPolicy Bypass -File scripts\stop_demo.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\stop_demo.ps1 -Ports   (also stop whatever listens on the demo
#                                                                             ports 8000, 5173, 3100, 4175, 5180, e.g.
#                                                                             servers started by hand)
#
# Without -Ports it only stops what start_demo.ps1 recorded, so servers you started yourself keep running.
# It never touches port 3000.

param([switch]$Ports)

$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root "outputs\demo\pids.json"

function Stop-Tree([int]$id, [string]$label) {
    if (Get-Process -Id $id -ErrorAction SilentlyContinue) {
        & taskkill.exe /PID $id /T /F *> $null
        Write-Host ("stopped  {0} (pid {1})" -f $label, $id)
    }
}

if (Test-Path $pidFile) {
    (Get-Content $pidFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { Stop-Tree ([int]$_.Value) $_.Name }
    Remove-Item $pidFile
} else {
    Write-Host "no record of servers started by start_demo.ps1"
}

if ($Ports) {
    foreach ($port in 8000, 5173, 3100, 4175, 5180) {
        Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty OwningProcess -Unique |
            ForEach-Object { Stop-Tree $_ ":$port" }
    }
}
