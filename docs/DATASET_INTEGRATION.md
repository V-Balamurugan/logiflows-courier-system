# Tamil Nadu Dataset Integration (`Tamil_Nadu_Logistics_GPS_Demo.csv`)

## Overview
- **Source File:** `backend/data/Tamil_Nadu_Logistics_GPS_Demo.csv`
- **Record Count:** `2,238` unique registered companies
- **Geographic Span:** `29` Tamil Nadu cities, `343` unique PIN codes
- **Service Categories (`service_category_inferred`):** `Logistics` (`1,250`), `Shipping` (`523`), `Freight` (`314`), `Warehousing` (`114`), `Courier` (`37`)

## Import Pipeline & Dry-Run Validation
Implemented in `backend/app/services/tamil_nadu_company_service.py` (`import_tamil_nadu_companies(db, csv_path=None, dry_run=False)`):
1. Normalizes CIN, company name, registered address, city, and state strings.
2. Enforces `validate_tamil_nadu_point` (`point_in_tamil_nadu` GeoJSON boundary check) across every row.
3. Validates 6-digit Tamil Nadu PIN codes (`600001`–`643253`) and flags invalid entries (`32` invalid PINs flagged transparently on dataset dry-run without dropping master records).
4. Prevents duplicate CIN insertion via unique index on `logistics_companies.cin` and in-memory `seen_cins` guard.
5. Preserves manual operator GPS overrides (`verification_status == 'VERIFIED'` + `resolved_latitude`) on idempotent re-imports.

## Commands (Windows / Linux)
```powershell
# Dry-run validation (zero DB writes)
cd backend
.\venv\Scripts\python.exe -m app.cli import-tn-companies --dry-run

# Idempotent database import / refresh
.\venv\Scripts\python.exe -m app.cli import-tn-companies
```
On Ubuntu/macOS replace `.\venv\Scripts\python.exe` with `./venv/bin/python`.
