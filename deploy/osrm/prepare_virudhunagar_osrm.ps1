# LogiFlows — Prepare Self-Hosted Virudhunagar OSRM Road Graph Data (Windows PowerShell)
param(
    [string]$DataDir = "deploy/osrm/data",
    [string]$PbfUrl = "https://download.geofabrik.de/asia/india/southern-zone-latest.osm.pbf",
    [string]$PbfFile = "southern-zone-latest.osm.pbf",
    [string]$OutputPrefix = "virudhunagar-latest"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
$ResolvedData = (Resolve-Path $DataDir).Path
$PbfPath = Join-Path $ResolvedData $PbfFile

if (-not (Test-Path $PbfPath)) {
    Write-Host "[OSRM] Downloading OSM PBF extract from $PbfUrl -> $PbfPath ..." -ForegroundColor Cyan
    Invoke-WebRequest -Uri $PbfUrl -OutFile $PbfPath
}

$Profile = "/opt/car.lua"
Write-Host "[OSRM] Running osrm-extract (MLD) in container..." -ForegroundColor Cyan
docker run --rm -t -v "${ResolvedData}:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 osrm-extract -p $Profile "/data/$PbfFile"
if ($LASTEXITCODE -ne 0) { throw "osrm-extract failed." }

$BaseName = [System.IO.Path]::GetFileNameWithoutExtension([System.IO.Path]::GetFileNameWithoutExtension($PbfFile))
Write-Host "[OSRM] Running osrm-partition..." -ForegroundColor Cyan
docker run --rm -t -v "${ResolvedData}:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 osrm-partition "/data/${BaseName}.osrm"
if ($LASTEXITCODE -ne 0) { throw "osrm-partition failed." }

Write-Host "[OSRM] Running osrm-customize..." -ForegroundColor Cyan
docker run --rm -t -v "${ResolvedData}:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 osrm-customize "/data/${BaseName}.osrm"
if ($LASTEXITCODE -ne 0) { throw "osrm-customize failed." }

Get-ChildItem $ResolvedData -Filter "${BaseName}.osrm*" | ForEach-Object {
    $TargetName = $_.Name -replace "^$([regex]::Escape($BaseName))", $OutputPrefix
    if ($TargetName -ne $_.Name) {
        Copy-Item $_.FullName (Join-Path $ResolvedData $TargetName) -Force
    }
}
Write-Host "[OSRM] Ready: $ResolvedData/$OutputPrefix.osrm" -ForegroundColor Green
