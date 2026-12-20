<#
.SYNOPSIS
  LogiFlows Phase 20 Local Development Orchestration Script (Windows PowerShell)
.EXAMPLE
  .\scripts\local-dev.ps1 up
  .\scripts\local-dev.ps1 migrate
  .\scripts\local-dev.ps1 seed
  .\scripts\local-dev.ps1 native-backend
#>
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet("up", "down", "restart", "db-only", "migrate", "seed", "worker", "native-backend", "native-frontend", "backup-verify", "status")]
  [string]$Action,
  [switch]$WithFirebaseEmulator
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ComposeFile = Join-Path $RepoRoot "docker-compose.virudhunagar.yml"

switch ($Action) {
  "up" {
    if ($WithFirebaseEmulator) {
      docker compose -f $ComposeFile --profile firebase up -d --build
    } else {
      docker compose -f $ComposeFile up -d --build
    }
  }
  "down" {
    docker compose -f $ComposeFile --profile firebase down
  }
  "restart" {
    docker compose -f $ComposeFile --profile firebase down
    docker compose -f $ComposeFile up -d --build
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
  "backup-verify" {
    Push-Location (Join-Path $RepoRoot "backend")
    try {
      python scripts/verify_backup_restore.py
    } finally {
      Pop-Location
    }
  }
  "status" {
    docker compose -f $ComposeFile ps
  }
}
