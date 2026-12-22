# LogiFlows Smart Parcel System — Virudhunagar Demo Account Guide

**Default Non-Production Password Across Seeded Accounts:** `Logi@123`  
*(Enforced blocked in `ENVIRONMENT=production` by `init_db.py` and `VirudhunagarPrototypeSeeder.ensure_environment_safe()`.)*

---

## 1. Baseline Development Personas (`init_db.py`)

| Role | Email | Scope |
|---|---|---|
| `SUPER_ADMIN` | `superadmin@logiflows.com` | Global Platform & District Governance |
| `ORG_ADMIN` | `orgadmin@logiflows.com` | Baseline Organization Admin |
| `BRANCH_MANAGER` | `manager.mumbai@logiflows.com` | Baseline Branch Manager |
| `DELIVERY_AGENT` | `agent.rahul@logiflows.com` | Baseline Delivery Agent |
| `CUSTOMER` | `customer@example.com` | Baseline Customer |

---

## 2. Virudhunagar District Prototype Accounts (`seed-region --profile virudhunagar_prototype`)

Seeded deterministically across `3` demo courier organizations (`LF-EXP` LogiFlows Express, `LF-RPD` LogiFlows Rapid, `LF-CNT` LogiFlows Connect), `12` facilities (`3` district hubs + `9` taluk branches), `60` employees, `36` vehicles, and `50` customers across 11 Virudhunagar towns.

### Company 1 — LogiFlows Express (`LF-EXP`: Virudhunagar Hub, Sivakasi, Sattur, Aruppukkottai)

| Role | Email Pattern / Example | Facility Assignment |
|---|---|---|
| `ORG_ADMIN` | `lf-exp.org_admin@vnr-demo.logiflows.example` | Virudhunagar Hub (`EXP-VNR-HUB`) |
| `BRANCH_MANAGER` | `lf-exp.bm1@vnr-demo.logiflows.example` .. `bm3` | Virudhunagar Hub / Sivakasi (`EXP-SVK-BR01`) / Sattur (`EXP-STR-BR01`) / Aruppukkottai (`EXP-APK-BR01`) |
| `DELIVERY_AGENT` | `lf-exp.agent1@vnr-demo.logiflows.example` .. | Pickups, Linehaul Drivers & Last-Mile Agents |
| `CUSTOMER` | `vnr.customer01@customer-demo.logiflows.example` .. `vnr.customer50@customer-demo.logiflows.example` | Virudhunagar District Customers (with pre-seeded address book & parcels) |

### Company 2 & 3 — `LF-RPD` & `LF-CNT`

Follow identical deterministic prefixes (`lf-rpd.*@vnr-demo.logiflows.example` covering Rajapalayam/Srivilliputhur/Watrap and `lf-cnt.*@vnr-demo.logiflows.example` covering Kariapatti/Tiruchuli/Vembakottai), all using password `Logi@123` in local development/test.

---

## 3. Resetting Demo Passwords Locally

```bash
cd backend
python -m app.cli reset-demo-passwords --password Logi@123
```
*(Refuses execution when `ENVIRONMENT=production`.)*
