# Security Policy — LogiFlows Global Limited

## Core Security Architecture
- **Authentication & Authorization Split:** Firebase Authentication (`logflows-73798`) verifies external ID tokens (`check_revoked=True`); FastAPI + PostgreSQL remain authoritative for 5-role RBAC (`SUPER_ADMIN`, `ORG_ADMIN`, `BRANCH_MANAGER`, `DELIVERY_AGENT`, `CUSTOMER`), organization/branch isolation, and regional serviceability.
- **No Unverified Auto-Linking:** `FIREBASE_ALLOW_AUTO_LINK_ON_VERIFIED_EMAIL` defaults to `false`; explicit authenticated linking (`POST /api/v1/auth/firebase/link`) is required cleanly.
- **Fail-Closed Hosting Configs:** [`backend/app/core/config.py`](backend/app/core/config.py) blocks SQLite, weak `<32`-char `SECRET_KEY`, `*` CORS wildcards, demo login shortcuts, simulated GPS, and disabled SSL in `ENVIRONMENT=production`.
- **Realtime Database & Spark Storage Rules:** [`firebase/database.rules.json`](firebase/database.rules.json) enforces deny-by-default isolation per session/organization; `FIREBASE_STORAGE_ENABLED` remains `false`.
- **Chain of Custody & Payments:** Keyed `HMAC-SHA256` 6-digit receiver OTPs, QR signature replay guards, audit logging (`AuditLog`), and non-leaky global exception responses.

## Secret Handling Rules
Never commit `.env`, `.env.*.local`, `*firebase-adminsdk*.json`, `*service-account*.json`, `*.pem`, `*.key`, or database passwords. Run `python backend/scripts/secret_scan.py` before every push.

## Reporting Security Issues
Report suspected vulnerabilities or leaked credentials privately to the repository maintainers (`V-Balamurugan`) for immediate credential rotation and containment—do not open public GitHub issues containing exploit details or live tokens.
