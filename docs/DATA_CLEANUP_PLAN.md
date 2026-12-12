# LogiFlows Global Limited — Safe Data Cleanup & Archival Plan (Phase 18.2)

**Policy Reference:** Phase 18.2 §6, §47 (Category C/D Non-Destructive Safety Rule)  
**Guarantee:** **Zero records, tables, historical migrations, or source datasets were deleted in Phase 18.2.** All operations affecting persisted records, non-Virudhunagar datasets, or schema artifacts follow a mandatory **Verify → Backup → Dry-Run → Owner Approval → Archive/Clean → Post-Verify** pipeline.

---

## 1. Repository Dataset & Database Asset Inventory

| Asset / Scope | Location / Count Observed | Role in Virudhunagar Prototype | Cleanup Classification | Status |
|---|---|---|---|---|
| `virudhunagar_localities.json` | `backend/data/virudhunagar_localities.json` (`2,698` bytes, 11 locations) | **Active Runtime Master** — Official Virudhunagar towns & postal codes | Keep (Authoritative) | Retained & Verified |
| `virudhunagar.geojson` | `backend/data/district_boundaries/virudhunagar.geojson` (`146,635` bytes, `2,185` vertices) | **Active Spatial Boundary** — Point-in-polygon serviceability enforcement | Keep (Authoritative) | Retained & Verified |
| `madurai.geojson` | `backend/data/district_boundaries/madurai.geojson` (`135,133` bytes, `2,000` vertices) | **Reference Expansion Fixture** — Proves District Expansion without code changes | Keep (Inactive Reference) | Retained & Verified |
| `tamil_nadu_boundary.json` | `backend/data/tamil_nadu_boundary.json` (`18,387` bytes) | **State Envelope** — Out-of-state safeguard & parent hierarchy geometry | Keep (Reference) | Retained & Verified |
| `Tamil_Nadu_Logistics_GPS_Demo.csv` | `backend/data/Tamil_Nadu_Logistics_GPS_Demo.csv` (`889,020` bytes) | **Legacy Statewide Directory Dataset** — Imported only if running full-TN CLI importer | Category D Candidate (**ARCHIVE**, not delete) | **AWAITING_APPROVAL** |
| Operational Prototype Database Seed | `seed-region --profile virudhunagar_prototype` (`3` orgs, `12` facilities, `60` employees, `36` vehicles, `50` customers, `150` parcels, `4` zones) | **Active Demonstration Dataset** — Scoped exclusively to Virudhunagar district | Keep & Verify Idempotency | Retained & Verified |
| Historical Non-Virudhunagar Seed Records (when legacy TN seed was previously run on a shared dev DB) | `organizations` (`TN-DIR-*`), `geo_districts` (37 inactive TN districts) | `geo_districts` remains inactive reference data; any legacy `TN-DIR-*` non-Virudhunagar operational fixtures in a shared dev DB | Category D Candidate (**ISOLATE / ARCHIVE**) | **AWAITING_APPROVAL** |

---

## 2. Proposed Category D Actions Requiring Owner Approval

### DATA-001 — Archive Legacy Statewide CSV Dataset (`Tamil_Nadu_Logistics_GPS_Demo.csv`)
- **Target:** `backend/data/Tamil_Nadu_Logistics_GPS_Demo.csv` (`889,020` bytes)
- **Reason:** Active prototype relies on `virudhunagar_localities.json` and database-backed `organizations`/`branches`/`geo_districts`. Archiving the 889 KB statewide CSV out of `backend/data/` into `archive/datasets/` shrinks container builds while keeping the raw asset intact for future district rollouts.
- **Dependencies:** `backend/app/cli.py` `import-tn-companies` default CSV path & legacy tests that pass sample rows.
- **Dry-Run & Rollback:** Copy with SHA-256 checksum verification (`certutil -hashfile` / `sha256sum`) into `archive/datasets/`; update CLI default fallback path only after explicit owner sign-off.
- **Owner Approval Status:** `AWAITING_APPROVAL`.

### DATA-002 — Isolate Shared Dev Databases Containing Pre-Phase-18.1 Statewide Operational Fixtures
- **Target:** Any persistent local PostgreSQL/SQLite DB previously seeded with full-Tamil-Nadu `TN-DIR-*` demo records or cross-district test parcels.
- **Safety Protocol (Never Run Destructively):**
  1. Take full PostgreSQL custom dump: `pg_dump --format=custom --file=backups/pre_cleanup_$(date +%Y%m%d_%H%M%S).dump "$DATABASE_URL"`.
  2. Run read-only audit counts (`SELECT COUNT(*) FROM parcels`, `SELECT status, COUNT(*) FROM parcels GROUP BY status`, `SELECT district, COUNT(*) FROM branches GROUP BY district`).
  3. Archive non-Virudhunagar rows to JSON/CSV audit export in `backups/` rather than hard `DELETE` until verified.
  4. Never drop `geo_districts`, `geo_states`, or historical `alembic/versions/*.py` migrations — inactive districts remain architectural reference records for future district-by-district expansion.
- **Owner Approval Status:** `AWAITING_APPROVAL` (Clean `virudhunagar_prototype` fresh DB profiles work immediately without touching historical DBs).

---

## 3. Non-Destructive Cleanup Guarantees Enforced in Phase 18.2

- **Production Database Protection:** All seed, reset, and password-convenience CLI scripts (`seed-demo`, `seed-region`, `reset-demo-passwords`) check `settings.is_production` / `settings.demo_features_active` and **fail closed with non-zero exit** if `ENVIRONMENT=production`.
- **Alembic History Preservation:** All migration revisions up to `4d5e6f7a8b9c` remain unmodified; any new Phase 18.2 performance indexes or schema refinements append cleanly as forward migrations.
- **Verification Script Gate:** Phase 18.2 includes an automated backup/restore & clean-seed verification test (`scripts/verify_backup_restore.py` / pytest) confirming zero lost custody events, ledger entries, or parcels across restore cycles.
