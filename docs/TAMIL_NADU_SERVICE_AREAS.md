# Tamil Nadu 38-District Service Area Coverage

## Official Coverage Dataset
All 38 official Tamil Nadu districts and HQ coordinates are loaded from `backend/data/tamil_nadu_boundary.json` and synchronized idempotently into `service_areas` via `ServiceAreaService.ensure_38_district_service_areas` (`GET /api/v1/branches/service-areas`).

## District Attributes & Fallback Rules
Each `ServiceArea` record stores:
- `district`, `city`, representative TN `pincode` (`600xxx`–`643xxx`)
- `primary_hub_id`: Closest active Regional Sorting Hub in the organization
- `fallback_hub_id`: Secondary Regional Hub used if primary capacity or weather restrictions occur
- `is_serviceable` & `unavailable_reason`: Managed live via `PATCH /api/v1/branches/service-areas/{service_area_id}`

## Pin Code Enforcement
`is_valid_tn_pincode` rejects `000000`, malformed strings, and non-Tamil Nadu postal prefixes outside `600`–`643`.
