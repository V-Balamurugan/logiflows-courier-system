# Demo Account Setup & Credentials Access

## Security Rules for Demo Provisioning
1. Demo seeding (`seed-demo`, `seed-demo-tn`, `seed-tn`, `cleanup-tn-demo`) is strictly blocked when `ENVIRONMENT=production`.
2. Every provisioned demo employee account gets an individual `@logiflow.example` address and a unique cryptographically random 16-character password generated via Python `secrets`.
3. Passwords are stored exclusively as bcrypt hashes inside `users.hashed_password`. Re-running seed commands never resets existing passwords.
4. Generated credentials are stored locally in `artifacts/private/demo_credentials.csv` (explicitly listed in `.gitignore`, never committed to Git, and never exposed via any public endpoint or dashboard).

---

## Provisioning Commands
```powershell
cd backend

# Standard profile: 29 orgs across all 29 TN cities, 8 hubs, 29 branches, individual accounts, 500 parcels
.\venv\Scripts\python.exe -m app.cli seed-tn --profile standard

# Small rapid profile (5 orgs)
.\venv\Scripts\python.exe -m app.cli seed-tn --profile small

# Clean removal of synthetic demo entities (preserves is_demo=False rows & 2,238 CSV rows)
.\venv\Scripts\python.exe -m app.cli cleanup-tn-demo
```

## Accessing Credentials Locally
Authorized developers inspect `artifacts/private/demo_credentials.csv` with columns:
`employee_id, employee_name, organization_name, organization_code, branch_name, hub_name, role, email, initial_password, login_path`.

## Unified Development Baseline Password (`Logi@123`)
In local/development environments (`ENVIRONMENT != production`), all seeded baseline persona accounts (`superadmin@logiflows.com`, `orgadmin@logiflows.com`, `manager.mumbai@logiflows.com`, `agent.rahul@logiflows.com`, `customer@example.com`), demo seed services, and quick-login presets use `Logi@123`. To synchronize existing local development accounts at any time:
```powershell
cd backend
.\venv\Scripts\python.exe -m app.cli reset-demo-passwords --password Logi@123
```
*(Blocked in `ENVIRONMENT=production` by fail-fast environment guards.)*
