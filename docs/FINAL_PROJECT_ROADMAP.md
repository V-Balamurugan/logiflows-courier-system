# LogiFlows Global Limited — Remaining Development Phases (Phases 16 – 22)

With **Phase 15.99 (`release/v1.0.0-rc.1`)** delivering manual-first courier operations, centralized multi-company isolation, credential remediation, production Docker/Nginx HTTPS infrastructure, durable workers, Redis-capable SSE, automated secret scanning, and CI/CD pipelines, the platform is structured for controlled progression across Phases 16–22:

| Phase | Milestone | Key Deliverables & Prerequisites |
| :--- | :--- | :--- |
| **Phase 16** | Live Staging Trial & Manual Workflow Sign-Off | Provision Ubuntu 24.04 VPS + domain DNS + Let's Encrypt TLS; execute `restore_postgres.sh` drill and full 12-stage manual courier walkthrough on mobile + desktop over HTTPS. |
| **Phase 17** | Production Notification Channels & Object Storage POD | Configure verified SMTP / MSG91 / Twilio credentials; move POD signature/photo binary payloads to S3-compatible private bucket storage with signed URLs. |
| **Phase 18** | Dedicated Self-Hosted OSRM & Geocoding Scaling | Deploy self-hosted Tamil Nadu OpenStreetMap OSRM container / licensed routing quota to remove any public routing dependency. |
| **Phase 19** | Controlled Auto-Dispatch Rollout (Per-Company) | Enable `DispatchPolicy.auto_dispatch_enabled` selectively per verified courier company after manual SLAs pass staging benchmarks. |
| **Phase 20** | Partner Settlement, GST Reconciliation & Webhooks | Harden inter-company ledger settlement approvals, signed webhook retries (`HMAC-SHA256`), and billing audit exports. |
| **Phase 21** | Native / Background-Capable Courier Companion (Optional) | Wrap Delivery Agent workspace or add background geolocation SDK if continuous screen-off tracking is required beyond mobile browser foreground sessions. |
| **Phase 22** | Regional Pilot Launch & Operations Handover | Production cutover from verified RC tag, live Prometheus/Grafana alerting verification, off-site encrypted backup audit, and courier partner onboarding. |
