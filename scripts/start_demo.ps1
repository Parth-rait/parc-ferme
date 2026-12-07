# Start everything the portal demo links to, hidden in the background, then open the portal.
#
#   powershell -ExecutionPolicy Bypass -File scripts\start_demo.ps1            (opens the portal when ready)
#   powershell -ExecutionPolicy Bypass -File scripts\start_demo.ps1 -NoBrowser
#
#   API (Track A)   http://localhost:8000   uv run --extra track-a uvicorn parc.api.app:app   (PARC_LLM_MODEL=api: the Ask chat)
#   Pit Wall (ui)   http://localhost:5173   npm --prefix ui run dev
#   World (Parth)   http://localhost:3100   npm --prefix world run dev -- -p 3100   (needs `npm ci` in world/ once;
#                                           3100, not Next.js's default 3000, which is used for other work)
#   Halo Spark      http://127.0.0.1:4175   npm --prefix halo-spark run dev   (needs `npm ci` in halo-spark/ once)
#   Portal          http://localhost:5180   npm --prefix night-lap run dev -- --port 5180 --strictPort
#
# No windows: each server runs in a hidden PowerShell, its output in outputs\demo\<name>.log (gitignored).
# A server whose port is already listening is left alone, so running the script twice is harmless.
# Stop everything this script started with scripts\stop_demo.ps1.

param([switch]$NoBrowser)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $root "outputs\demo"
$pidFile = Join-Path $logDir "pids.json"
New-Item -ItemType Directory -Force $logDir | Out-Null

# servers started earlier by this script and still alive are kept in the record
$started = @{}
if (Test-Path $pidFile) {
    (Get-Content $pidFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object {
        if (Get-Process -Id $_.Value -ErrorAction SilentlyContinue) { $started[$_.Name] = [int]$_.Value }
    }
}

function Test-Listening([int]$port) {
    try { return [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Stop) } catch { return $false }
}

function Start-Server([string]$name, [int]$port, [string]$command) {
    if (Test-Listening $port) {
        Write-Host ("{0,-9} already running on :{1}" -f $name, $port)
        return
    }
    $log = Join-Path $logDir (($name -replace '\s', '-').ToLower() + ".log")
    $full = "Set-Location '$root'; $command *>> '$log'"
    $proc = Start-Process powershell -WindowStyle Hidden -PassThru -ArgumentList @("-NoProfile", "-Command", $full)
    $started[$name] = $proc.Id
    Write-Host ("{0,-9} starting on :{1}  (log: {2})" -f $name, $port, $log)
}

Start-Server "API" 8000 "`$env:PARC_LLM_MODEL = 'api'; uv run --extra track-a uvicorn parc.api.app:app --port 8000"
Start-Server "Pit Wall" 5173 "npm --prefix ui run dev"
if (Test-Path (Join-Path $root "world\node_modules")) {
    # Next.js can stop after its first start to print a notice ("retry the same command to continue"); if it exits,
    # run it once more. A running server never exits on its own, so the second line only runs in that case.
    Start-Server "World" 3100 "npm --prefix world run dev -- -p 3100 *>> '$logDir\world.log'; npm --prefix world run dev -- -p 3100"
} else {
    Write-Host "World     not started: run 'npm ci' in world\ once (it has no installed packages yet)"
}
if (Test-Path (Join-Path $root "halo-spark\node_modules")) {
    Start-Server "Halo Spark" 4175 "npm --prefix halo-spark run dev"
} else {
    Write-Host "Halo Spark not started: run 'npm ci' in halo-spark\ once (it has no installed packages yet)"
}
Start-Server "Portal" 5180 "npm --prefix night-lap run dev -- --port 5180 --strictPort"

$started | ConvertTo-Json | Set-Content -Encoding utf8 $pidFile

# wait for each port (the World's first compile is the slowest), then open the front door
$ports = @{ "API" = 8000; "Pit Wall" = 5173; "World" = 3100; "Halo Spark" = 4175; "Portal" = 5180 }
$deadline = (Get-Date).AddSeconds(90)
foreach ($name in "API", "Pit Wall", "World", "Halo Spark", "Portal") {
    if ($name -eq "World" -and -not (Test-Path (Join-Path $root "world\node_modules"))) { continue }
    if ($name -eq "Halo Spark" -and -not (Test-Path (Join-Path $root "halo-spark\node_modules"))) { continue }
    while (-not (Test-Listening $ports[$name]) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
    $state = if (Test-Listening $ports[$name]) { "up" } else { "NOT UP yet - see its log in outputs\demo" }
    Write-Host ("{0,-9} :{1}  {2}" -f $name, $ports[$name], $state)
}
if (-not $NoBrowser -and (Test-Listening 5180)) { Start-Process "http://localhost:5180/" }
