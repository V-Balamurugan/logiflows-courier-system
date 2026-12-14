"""Deterministic repository secret and insecure production configuration scanner for CI."""
from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]

SKIP_DIRS = {
    ".git",
    "node_modules",
    "venv",
    ".venv",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    "playwright-report",
    "test-results",
    "artifacts",
}

FORBIDDEN_GLOBAL_PATTERNS = [
    (re.compile(r"AdminPassword2026!"), "Hardcoded legacy n8n password"),
    (re.compile(r"SuperAdmin@LogiFlows2026!"), "Hardcoded legacy superadmin password"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "Private key material"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key ID"),
    (re.compile(r"xkeysib-[A-Za-z0-9\-]{20,}"), "Brevo API key"),
    (re.compile(r"ghp_[A-Za-z0-9]{30,}"), "GitHub PAT token"),
    (re.compile(r'"type"\s*:\s*"service_account"'), "Firebase / GCP service account JSON"),
    (re.compile(r"npg_[A-Za-z0-9]{10,}"), "Live Neon PostgreSQL password token"),
]

# Strictly forbidden fallback patterns inside production Compose or production/staging env templates
PROD_TEMPLATE_FILES = {
    "docker-compose.prod.yml",
    "docker-compose.staging.yml",
    "deploy/oracle/docker-compose.oracle.yml",
    "render.yaml",
    ".env.production.example",
    ".env.staging.example",
    ".env.hybrid-cloud.example",
    "backend/.env.example",
    "backend/.env.render.example",
}

PROD_FORBIDDEN_PATTERNS = [
    (re.compile(r"logiflows_pass"), "Insecure default DB password in production config"),
    (re.compile(r"Logi@123"), "Development shared password inside staging/production config"),
    (re.compile(r"dev-only-insecure"), "Development JWT fallback inside production config"),
]


def scan_repository() -> list[str]:
    findings: list[str] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        rel = path.relative_to(ROOT).as_posix()
        # Skip gitignored local secret env files; still scan all *.example templates and committed files
        if path.name in {".env", ".env1", ".env.local", ".env.development.local", ".env.test.local", ".env.production.local"}:
            continue
        # Allow self-references inside secret scanner & audit documentation mentioning remediated literals
        if rel in {"backend/scripts/secret_scan.py", "backend/app/cli.py", "backend/app/database/init_db.py"}:
            continue
        if rel.startswith("docs/"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue

        for rx, desc in FORBIDDEN_GLOBAL_PATTERNS:
            if rx.search(text):
                findings.append(f"{rel}: {desc}")

        if rel in PROD_TEMPLATE_FILES:
            for rx, desc in PROD_FORBIDDEN_PATTERNS:
                if rx.search(text):
                    findings.append(f"{rel}: {desc}")

    return findings


def main() -> int:
    findings = scan_repository()
    if findings:
        print("SECRET / INSECURE CONFIG SCANNER FAILED:", file=sys.stderr)
        for item in findings:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print("Secret & production config scan passed: 0 findings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
