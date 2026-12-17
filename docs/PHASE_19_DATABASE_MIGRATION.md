# Phase 19 — Neon PostgreSQL Migration & Pooling Guide

## 1. Schema & Alembic Lineage

- **Base Head:** `5e6f7a8b9c0d` (`phase18_2_parcel_district_index`)
- **Phase 19 Head:** `6a7b8c9d0e1f` (`backend/alembic/versions/6a7b8c9d0e1f_phase19_hybrid_cloud_firebase.py`)
- All historical revisions remain unmodified and ordered. Schema creation never runs automatically at Cloud Run request startup; Alembic (`alembic upgrade head`) is the sole migration authority.
- **Additive Changes in `6a7b8c9d0e1f`:**
  1. Adds `FCM` to PostgreSQL native `notificationprovider` enum cleanly inside an Alembic `autocommit_block`.
  2. Extends `users` with nullable `firebase_uid` (unique index), `firebase_email_verified`, `auth_provider`, `firebase_linked_at`.
  3. Creates `fcm_device_tokens` and `firebase_tracking_sessions` with selective indexes (`ix_fcm_user_active`, `ix_fb_track_route_status`, `ix_fb_track_org_status`).

## 2. Cloud Run + Neon Connection Management (`backend/app/database/session.py`)

- **TLS Enforcement:** Automatically supplies `sslmode=require` for `.neon.tech` URIs and fails closed on startup if `ENVIRONMENT=production` attempts `sslmode=disable`.
- **Pool Sizing:**
  - When `DATABASE_URL` targets a Neon PgBouncer `-pooler.` hostname (default recommended) or `DB_POOL_MODE=serverless_nullpool`, SQLAlchemy automatically uses `NullPool` so scaling Cloud Run containers do not accumulate idle client pools against Neon limits.
  - When using direct connections (`DB_POOL_MODE=cloud_run_small`), `pool_size` is capped at `<= 5`, `max_overflow <= 5`, and `pool_recycle = 300s` with `pool_pre_ping=True`.

## 3. Running Migrations Against Neon (Windows / Ubuntu)

```bash
export DATABASE_URL="postgresql+psycopg://<USER>:<PASSWORD>@<HOST>.aws.neon.tech/neondb?sslmode=require"
cd backend
alembic upgrade head
alembic check
```
*(Live Neon account execution requires project-owner Neon credentials and is verified locally against isolated SQLite + PostgreSQL offline DDL; live PG16 CI runs verify all migrations end-to-end.)*
