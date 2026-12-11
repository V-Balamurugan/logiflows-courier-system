# Virudhunagar Prototype Dataset Guide

## Provenance & Boundaries

- **District Boundary Source:** OpenStreetMap Nominatim (`admin_level=5`), Coordinate Reference System `EPSG:4326` (WGS84), Open Database License (`ODbL`).
- **Stored Boundary Geometries:**
  - `backend/data/district_boundaries/virudhunagar.geojson` (2,185-vertex verified Polygon).
  - `backend/data/district_boundaries/madurai.geojson` (2,000-vertex verified Polygon, inactive by default for §55 expansion verification).
- **Verified Prototype Locations (`backend/data/virudhunagar_localities.json`):**
  - `Virudhunagar` (`626001`), `Sivakasi` (`626123`), `Rajapalayam` (`626117`), `Srivilliputhur` (`626125`), `Sattur` (`626203`), `Aruppukkottai` (`626101`), `Kariapatti` (`626106`), `Tiruchuli` (`626129`), `Watrap` (`626132`), `Vembakottai` (`626128`), `Narikudi` (`626607`). All 11 pass deterministic ray-casting point-in-polygon verification against `virudhunagar.geojson`.

---

## Deterministic Prototype Seeding

Run the isolated prototype seeder in `development` / `staging` (automatically blocked in `ENVIRONMENT=production`):

```bash
cd backend
alembic upgrade head
python -m app.cli seed-region --profile virudhunagar_prototype
```

Supported flags:
- `--seed <int>` (default `1812026`): Reproducible RNG seed.
- `--parcels <int>` (default `150`): Shipment count distributed cleanly across valid lifecycle stages.
- `--customers <int>` (default `50`): Customer count distributed across the 11 localities.
- `--dry-run` / `--validate-only`: Verify geometry & plan without writing records.
- `--skip-ml`: Skip optional synthetic ML dataset generation/training.

### Seeded Resource Summary

| Resource | Count | Labeling |
|---|---|---|
| Demo Courier Organizations | 3 | `LogiFlows Express` (`LF-EXP`), `LogiFlows Rapid` (`LF-RPD`), `LogiFlows Connect` (`LF-CNT`) — all `is_demo=true` |
| Operational Facilities | 12 | 3 District Hubs in Virudhunagar + 9 Branches across Sivakasi, Sattur, Aruppukkottai, Rajapalayam, Srivilliputhur, Watrap, Kariapatti, Tiruchuli, Vembakottai |
| Employees | 60 (+1 Super Admin) | 20 per company (Admins, Branch Managers, Ops/Sorting, Agents, Linehaul Drivers, Finance, Dispatch Coord) |
| Vehicles | 36 | 12 per company (6 Motorcycles, 3 Vans, 2 LCV, 1 Medium Truck) |
| Customer Accounts | 50 | Distributed across Virudhunagar with EN/TA localization |
| Parcels | 150 | Distributed across BOOKED, PICKUP_SCHEDULED, PICKED_UP, SORTED, IN_TRANSIT, OUT_FOR_DELIVERY, DELIVERED (+ POD/Invoice/JournalEntry), ON_HOLD, CANCELLED |

For development convenience, seeded non-production accounts use `Logi@123`. Production rejects `seed-region`, `seed-demo`, and `reset-demo-passwords`.
