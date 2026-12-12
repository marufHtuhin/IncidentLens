# IncidentLens v2 — migration & data notes

## v1 → v2 database migration

v1 stored incidents in a SQLite file (`data/incidents.db`) with two tables
(`incidents`, `audit_events`), created by raw sqlite3. v2 uses SQLAlchemy
models + Alembic. The initial migration (`alembic/versions/0001_v2_schema.py`)
is written to upgrade a v1 database **in place, keeping all rows**:

- `incidents` / `audit_events`: if the tables exist, the migration only
  `ADD COLUMN`s the new nullable columns (`incidents.org_id`,
  `incidents.user_id`, `incidents.monitor_id`, `audit_events.org_id`).
  Existing v1 rows keep working with `org_id = NULL`.
- All v2 tables (`users`, `organizations`, `memberships`, `invites`,
  `monitors`, `monitor_checks`, `subscriptions`, `usage_counters`) are
  created empty if missing.
- The migration is idempotent (every step checks for existence first),
  so re-running it is safe.

### Run it

```bash
cd backend
# SQLite (default): uses data/incidents.db
../.venv/bin/alembic upgrade head

# Postgres/TiDB:
DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/incidentlens \
  ../.venv/bin/alembic upgrade head
```

Verify: `alembic current` should print `0001 (head)`, and
`sqlite3 data/incidents.db ".schema incidents"` should show the
`org_id`, `user_id`, `monitor_id` columns.

### What is NOT migrated

v1 had no users/orgs, so there is nothing to map old incidents to: v1
rows stay org-less (`org_id = NULL`) and are therefore invisible to the
org-scoped v2 API (which filters by the caller's org). That is the
intended, safe behaviour — no incident is silently attributed to the
wrong org. To bring the 3 demo scenarios into v2, register a user and
call `POST /seed` (seeds them into your active org only).

### Fresh-init + seed path (if migration is impractical)

If the v1 file is corrupt or you just want a clean start:

```bash
cd backend
rm data/incidents.db            # data/ is gitignored; nothing committed
../.venv/bin/alembic upgrade head
../.venv/bin/python -m app.ingest   # rebuilds the Chroma KB
# then register via the API and POST /seed for the 3 demo incidents
```

`db.init_db()` (called on app startup) also creates any missing tables,
but it does **not** add columns to existing tables — run the Alembic
migration for that.

## Stripe (test mode only)

1. In the Stripe dashboard, switch to **test mode** and create a Product
   + recurring Price for the Pro plan; copy the Price ID (`price_...`).
2. Set `STRIPE_SECRET_KEY` (test key, `sk_test_...`) and
   `STRIPE_PRICE_ID` in `.env`. Live keys (`sk_live_...`) are refused
   by the backend with a 503.
3. Optional: create a test-mode webhook endpoint pointing at
   `POST /billing/webhook` and set `STRIPE_WEBHOOK_SECRET` (`whsec_...`).
   Without it the webhook accepts events **without** signature
   verification (logged as a warning) — local testing only.
4. `POST /billing/checkout` returns `{checkout_url, session_id}`; after a
   test payment the webhook flips the org to Pro. Test cards:
   `4242 4242 4242 4242` (success).

Stripe has **not** been live-verified with real keys — test mode only,
no real charges.

## KB org scoping — honest limitation

Seed runbooks/postmortems are shared (`org_id = "shared"` in Chroma
metadata) and retrieval filters with
`where={"org_id": {"$in": [active_org_id, "shared"]}}`, so an org only
ever sees shared docs + its own. There is currently **no API to add
org-owned KB docs** — the scoping is in place for when that lands, but
today every org effectively reads the same shared KB. That is by design
for the demo content, not a leak: no org's private data exists in the KB
yet.
