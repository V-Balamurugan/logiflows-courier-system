<#
.SYNOPSIS
  LogiFlows Phase 21 Local Development & Infrastructure Script (Windows PowerShell)
.EXAMPLE
  .\scripts\local-dev.ps1 up
  .\scripts\local-dev.ps1 up -WithOsrm -WithFirebaseEmulator
  .\scripts\local-dev.ps1 health
  .\scripts\local-dev.ps1 migrate
  .\scripts\local-dev.ps1 seed
  .\scripts\local-dev.ps1 backup
  .\scripts\local-dev.ps1 test
#>
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet(
    "up",
    "down",
    "restart",
    "restart-backend",
    "db-only",
    "migrate",
    "seed",
    "worker",
    "native-backend",
    "native-frontend",
    "health",
    "backup",
    "restore",
    "backup-verify",
    "test",
    "status"
  )]
  [string]$Action,
  [switch]$WithFirebaseEmulator,
  [switch]$WithOsrm,
  [string]$BackupFile = "backend/artifacts/logiflows_local_backup.sql"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ComposeFile = Join-Path $RepoRoot "docker-compose.virudhunagar.yml"

function Get-ComposeProfileArgs {
  $profiles = @()
  if ($WithFirebaseEmulator) { $profiles += @("--profile", "firebase") }
  if ($WithOsrm) { $profiles += @("--profile", "osrm") }
  return $profiles
}

switch ($Action) {
  "up" {
    $profileArgs = Get-ComposeProfileArgs
    docker compose -f $ComposeFile @profileArgs up -d --build
  }
  "down" {
    docker compose -f $ComposeFile --profile firebase --profile osrm down
  }
  "restart" {
    docker compose -f $ComposeFile --profile firebase --profile osrm down
    $profileArgs = Get-ComposeProfileArgs
    docker compose -f $ComposeFile @profileArgs up -d --build
  }
  "restart-backend" {
    docker compose -f $ComposeFile restart backend worker
  }
  "db-only" {
    docker compose -f $ComposeFile up -d postgres-virudhunagar redis-virudhunagar
  }
  "migrate" {
    Push-Location (Join-Path $RepoRoot "backend")
    try {
      python -m alembic upgrade head
    } finally {
      Pop-Location
    }
  }
  "seed" {
    Push-Location (Join-Path $RepoRoot "backend")
    try {
      python -m app.cli seed-region --profile virudhunagar_prototype --skip-ml
    } finally {
      Pop-Location
    }
  }
  "worker" {
    Push-Location (Join-Path $RepoRoot "backend")
    try {
      python -m app.cli run-platform-worker --interval 2.0
    } finally {
      Pop-Location
    }
  }
  "native-backend" {
    Push-Location (Join-Path $RepoRoot "backend")
    try {
      $env:ENVIRONMENT = "development"
      $env:ENABLE_DOCS = "true"
      $env:EXPOSE_API_DOCS = "true"
      python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
    } finally {
      Pop-Location
    }
  }
  "native-frontend" {
    Push-Location (Join-Path $RepoRoot "frontend")
    try {
      if (-not $env:VITE_API_PROXY_TARGET) {
        $env:VITE_API_PROXY_TARGET = "http://127.0.0.1:8000"
      }
      npm run dev -- --host 127.0.0.1 --port 5173
    } finally {
      Pop-Location
    }
  }
  "health" {
    Push-Location (Join-Path $RepoRoot "backend")
    try {
      python scripts/verify_local_postgres.py
    } finally {
      Pop-Location
    }
  }
  "backup" {
    $ResolvedBackup = Join-Path $RepoRoot $BackupFile
    $BackupDir = Split-Path -Parent $ResolvedBackup
    New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
    Write-Host "[Backup] Dumping logiflows_local from logiflows-postgres -> $ResolvedBackup" -ForegroundColor Cyan
    docker compose -f $ComposeFile exec -T postgres-virudhunagar pg_dump -U logiflows_dev -d logiflows_local --no-owner --no-privileges | Set-Content -Path $ResolvedBackup -Encoding UTF8
  }
  "restore" {
    $ResolvedBackup = Join-Path $RepoRoot $BackupFile
    if (-not (Test-Path $ResolvedBackup)) {
      throw "Backup file not found: $ResolvedBackup"
    }
    Write-Host "[Restore] Restoring $ResolvedBackup into logiflows-postgres/logiflows_local" -ForegroundColor Yellow
    Get-Content -Raw -Path $ResolvedBackup | docker compose -f $ComposeFile exec -T postgres-virudhunagar psql -U logiflows_dev -d logiflows_local
  }
  "backup-verify" {
    Push-Location (Join-Path $RepoRoot "backend")
    try {
      python scripts/verify_backup_restore.py
    } finally {
      Pop-Location
    }
  }
  "test" {
    Push-Location (Join-Path $RepoRoot "backend")
    try {
      python -m pytest app/tests/test_phase21_local_infrastructure.py
    } finally {
      Pop-Location
    }
    Push-Location (Join-Path $RepoRoot "frontend")
    try {
      npx vitest run
    } finally {
      Pop-Location
    }
  }
  "status" {
    docker compose -f $ComposeFile ps
  }
}
