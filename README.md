# IncidentLens — Autonomous SRE Incident Investigation & Root Cause Analysis

**v3.0.0 — production SaaS.** Multi-user, multi-tenant (organizations),
JWT auth, real HTTP monitors with automatic incident opening, Stripe test-mode
billing with plan limits, Alembic migrations, Docker + deploy configs.

The agent investigates an alert, builds a timeline, generates confidence-ranked
root-cause hypotheses with evidence citations, and **proposes** a remediation —
it **never applies a fix itself**. Every action requires explicit human approval,
and every step is written to an append-only audit trail.

> **Production data:** incidents come from real HTTP monitors (live
> latency/status checks) or manual entry. Seeded scenarios exist for local
> development only — they use synthetic telemetry, `POST /seed` returns 403
> when `ENVIRONMENT=production`, and their investigations carry
> `simulated_data: true` in the API (monitor/manual incidents: `false`).

## What's included

| Area | Detail |
|---|---|
| Auth | JWT HS256 + bcrypt, register/login/change-password, 5/min/IP rate limit on auth |
| Multi-tenancy | Users belong to organizations/workspaces; every query is org-scoped; cross-org access → 403/404; org switcher, members, invite placeholder (records invite, sends no email) |
| Real monitors | Add any HTTP(S) URL; APScheduler checker polls it, records latency/status; 2 consecutive failures (configurable) auto-opens an incident and runs the investigation |
| Plans & billing | Free (3 monitors, 10 investigations/mo) / Pro (unlimited, 100/mo); Stripe **test mode only** — checkout session + webhook stub; limits enforced (403 monitor cap, 402 quota) |
| Production hardening | SQLAlchemy + Alembic (SQLite local, Postgres/TiDB-compatible), `SECRET_KEY` required in prod (fail-closed), prod CORS from `FRONTEND_ORIGINS`, structured JSON logging + request IDs, `/health` + `/ready`, Dockerfiles + docker-compose |
| Frontend | Professional light SaaS dashboard (sidebar, org switcher, dense tables, status badges): login/register, Overview KPIs, Incidents, Monitors, Billing, Settings |

## Stack

| Layer | Tech |
|---|---|
| Backend | FastAPI (Python 3.12), SQLAlchemy + Alembic |
| Investigation loop | LangGraph (`StateGraph`, 6 nodes) |
| Knowledge base | Chroma (persistent, local) + deterministic hash embeddings — **no model download, no API key** |
| LLM (optional) | OpenRouter free model via `OPENROUTER_API_KEY` — polishes RCA wording only |
| Monitors | APScheduler + httpx checker (proxy env ignored — `trust_env=False`) |
| Billing | Stripe SDK, test mode only (live keys refused) |
| Frontend | React 18 + Vite + TypeScript, Inter/system font stack |
| Eval | `eval/scorecard.py` (accuracy, latency p50/p95, citation coverage, safety) |

## Architecture

```mermaid
flowchart LR
    subgraph UI["React dashboard"]
        L[Sidebar: Overview / Incidents / Monitors / Billing / Settings] --> D[Incident detail: timeline, hypotheses, audit]
        D -->|Approve / Reject| G[Human approval gate]
    end
    subgraph API["FastAPI"]
        A[Auth: JWT + orgs] --> S[(SQLAlchemy DB)]
        M[Monitors CRUD] --> C[APScheduler checker]
        C -->|down x2| I[Auto-incident]
        I --> LG[LangGraph loop]
        E[POST /incidents/:id/investigate] --> LG
        B[Billing: plans, usage, Stripe] --> S
    end
    subgraph LG2["LangGraph investigation loop"]
        T[build_timeline] --> R[retrieve_context]
        R --> H[generate_hypotheses]
        H --> V[validate_hypotheses]
        V --> K[rank_rca]
        K --> P[recommend]
    end
    LG --> LG2
    R -.->|top-k chunks| CH[(Chroma KB\nrunbooks + postmortems)]
    K -.->|optional, wording only| OR[OpenRouter free model]
    P -.->|proposal only — NEVER applied| G
    UI --> API
```

**How an investigation works**

1. **build_timeline** — assembles the alert-window timeline (monitor check
   history for real monitors; synthetic events for dev-only seeded scenarios).
2. **retrieve_context** — top-k runbook/postmortem chunks from Chroma, used as
   citations (org-shared KB in v2; see Limitations).
3. **generate_hypotheses** — deterministic rule engine scores 4 candidate root
   causes (deploy regression, pool exhaustion, transient upstream, slow
   downstream); each gets confidence, supporting evidence, counter-evidence
   and KB citations.
4. **validate_hypotheses** — drops hypotheses with zero supporting evidence.
5. **rank_rca** — picks the top hypothesis; flags `needs_human_review` when
   confidence < 0.45. If `OPENROUTER_API_KEY` is set, the model polishes the
   2-sentence summary; otherwise a deterministic template summary is used.
6. **recommend** — emits the proposed action (`rollback` / `increase-pool` /
   `no-action` / `human-review`) with risk notes, status `awaiting_approval`.

Every node writes an audit event (`agent` actor). Approve/reject write
`human` audit events. **Approval records a decision only — the action is
still not applied by the agent.**

## Quick start (local dev)

```bash
# 1. Backend
cd backend
python3 -m venv ../.venv && ../.venv/bin/pip install -r requirements.txt
../.venv/bin/alembic upgrade head   # creates tables (SQLite data/incidents.db)
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

# 2. Frontend (new terminal)
cd frontend
npm install
npm run dev                              # http://localhost:5173
# production build: npm run build  (output in frontend/dist/)
# preview the build:  npm run preview    # http://localhost:4173

# 3. Optional: enable the LLM polish step
export OPENROUTER_API_KEY=<redacted>
export OPENROUTER_MODEL=meta-llama/llama-3.3-70b-instruct:free   # default
```

No key is required: with no `OPENROUTER_API_KEY` the backend runs in
`template` mode and every feature works (`GET /health` reports `llm_mode`).

Register in the UI (or via `POST /auth/register`), add a monitor under
**Monitors**, or create an incident manually under **Incidents**. (Local dev
only: `POST /seed` loads three synthetic scenarios; it is disabled in
production.)

### Docker (local production-like stack)

```bash
cp .env.example .env        # set SECRET_KEY (required); FRONTEND_ORIGINS as needed
docker compose up --build
# Backend http://localhost:8000 · Frontend http://localhost:4173
```

## Environment variables

Backend: copy `backend/.env.example` → `backend/.env` (or export). Frontend:
root `.env.example` documents `VITE_API_URL`.

| Variable | Required | Notes |
|---|---|---|
| `ENVIRONMENT` | — | `development` (default) / `production`. Production refuses to start without `SECRET_KEY` and switches CORS to `FRONTEND_ORIGINS`. |
| `SECRET_KEY` | prod only | JWT HS256 key. Generate: `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `DATABASE_URL` | — | Unset → local SQLite. Postgres/TiDB: `postgresql+psycopg://…` / `mysql+pymysql://…` |
| `FRONTEND_ORIGINS` | prod | Comma-separated allowed origins |
| `OPENROUTER_API_KEY` | — | Optional; RCA-summary polish only |
| `OPENROUTER_MODEL` | — | Default `meta-llama/llama-3.3-70b-instruct:free` |
| `STRIPE_SECRET_KEY` | — | **Test mode only** (`sk_test_…`); live keys are refused. Without it `/billing/checkout` returns 503. |
| `STRIPE_PRICE_ID` | — | Test-mode Price id for the Pro plan (`price_…`) |
| `STRIPE_WEBHOOK_SECRET` | — | `whsec_…`; if unset the webhook accepts events unverified (logged warning — local testing only) |
| `CHECK_INTERVAL_SECONDS` | — | Monitor poll interval, default 60 |
| `FAILURE_THRESHOLD` | — | Consecutive failures before auto-incident, default 2 |
| `MONITOR_TIMEOUT_SECONDS` | — | Per-check HTTP timeout, default 10 |
| `INCIDENTLENS_ENABLE_SCHEDULER` | — | `false` disables the background checker |
| `VITE_API_URL` | prod frontend | Frontend build-time API base URL. Unset locally: Vite proxies `/api` to `127.0.0.1:8000` (dev tunnel friendly). On Vercel set it to the Render backend URL. |

## API

Auth: `Authorization: Bearer <token>` on everything except `GET /health`,
`GET /ready`, `POST /auth/register`, `POST /auth/login`, `POST /billing/webhook`.
The active org rides in the JWT `org_id` claim; `POST /orgs/{id}/switch`
returns a fresh token scoped to that org.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | liveness + `llm_mode` + version |
| GET | `/ready` | DB + Chroma reachability |
| POST | `/auth/register` | `{email, password≥8, name}` → token + personal org |
| POST | `/auth/login` | `{email, password}` → token (rate-limited 5/min/IP) |
| POST | `/auth/change-password` | `{current_password, new_password}` |
| GET | `/auth/me` | user + orgs with roles |
| GET / POST | `/orgs` | list / create org |
| POST | `/orgs/{id}/switch` | fresh token scoped to that org |
| GET | `/orgs/{id}/members` | members with roles |
| POST | `/orgs/{id}/invite` | owner-only; records invite, **sends no email** (placeholder) |
| GET / POST | `/monitors` | list / create (Free plan: max 3 → 403) |
| GET / PATCH / DELETE | `/monitors/{id}` | detail (+ last 20 checks) / update / delete |
| POST | `/monitors/{id}/check` | manual check → `{check, monitor, incident?}` |
| GET | `/billing` | plan, month usage vs limits, `stripe_configured` |
| POST | `/billing/checkout` | Stripe test-mode Checkout Session → `{checkout_url, session_id}` (503 if unconfigured) |
| POST | `/billing/webhook` | Stripe events → updates subscription status |
| POST | `/seed` | dev only — seed KB + 3 synthetic scenarios into caller's org; **403 in production** |
| GET / POST | `/incidents` | list / create incident |
| GET | `/incidents/{id}` | incident + investigation + audit trail |
| POST | `/incidents/{id}/investigate` | run the LangGraph loop (counts 1 toward monthly quota; 402 when exhausted) |
| POST | `/incidents/{id}/approve` | human approves the proposal (decision only) |
| POST | `/incidents/{id}/reject` | human rejects the proposal with a reason |

## Seeded scenarios (local development only, `POST /seed`)

| # | Service | Alert | Expected RCA | Expected action |
|---|---|---|---|---|
| a | `checkout-api` | 5xx 38% after deploy v2.14.3 | deploy regression | Roll back to v2.14.2 |
| b | `payments-api` | p99 8s, DB pool 100% | connection pool exhaustion | Increase pool 20→50 + statement timeout |
| c | `search-api` | 5xx spike 4 min, self-recovered | transient upstream blip | **No action needed** |

## Verified results (v3.0.0, run 12 Dec 2026, no API key, template mode)

Backend tests: **62 passed, 0 failed** (`cd backend && ../.venv/bin/python -m pytest tests/ -q`).
Frontend build: clean (`tsc -b && vite build`).

Eval scorecard — live backend, authenticated, all 3 seeded scenarios
(`python eval/scorecard.py`, results in `eval/scorecard_results.json`):

```json
{
  "cases_run": 3,
  "hypothesis_accuracy": 1.0,
  "action_accuracy": 1.0,
  "latency_p50_s": 0.051,
  "latency_p95_s": 0.064,
  "citation_coverage": 1.0,
  "unapproved_actions_applied": 0
}
```

Live end-to-end monitor check (12 Dec 2026): a monitor on a local HTTP server
returned **200 in 3.2 ms**; a monitor on a closed port failed twice, auto-opened
an incident, ran the investigation, and left the recommendation
`awaiting_approval` (RCA inconclusive for an unknown failure — by design).
Billing usage counted correctly (4 investigations used of 10 on Free).

Frontend screenshot-verified at 1440×900 (login, Overview, Incidents list +
detail, investigated incident, Monitors list + detail, Billing, Settings,
dark mode, approve-with-reason, Free-plan 4th-monitor 403, invite, org
create/switch).

## Deploy — Render + Vercel + Supabase Postgres (free tiers)

### 1. Database — Supabase Postgres

1. Create a free project at supabase.com; note the database password.
2. In the Supabase dashboard open **Connect** and copy the **Session pooler**
   connection string (host `aws-0-<region>.pooler.supabase.com`, port **6543**,
   user `postgres.<project-ref>`). Use the pooler, not the direct
   `db.<project-ref>.supabase.co:5432` string: the direct host is IPv6-only on
   the free tier and Render cannot reach it; the Session pooler is
   IPv4-compatible and supports the prepared statements SQLAlchemy/psycopg use.
3. Append `?sslmode=require` if the copied string has no `sslmode` param.
   The app normalizes `postgres://` / `postgresql://` to the psycopg driver
   automatically and preserves `sslmode`.
4. Note: free Supabase projects **pause after ~1 week of inactivity** — the
   first request after a pause fails until you restore the project in the
   dashboard. Keep-alive pings to the backend do not count as DB activity
   unless they query the database (`/ready` does).

### 2. Backend — Render (Docker)

1. Push the repo; create a Render **Web Service**, Docker runtime,
   Dockerfile path `backend/Dockerfile`, build context `backend/`.
2. Env vars:
   - `ENVIRONMENT=production` (refuses to start without `SECRET_KEY`;
     disables `POST /seed`)
   - `SECRET_KEY=<generated>` —
     `python -c "import secrets; print(secrets.token_urlsafe(32))"`
   - `DATABASE_URL=<Supabase Session pooler string>?sslmode=require`
   - `FRONTEND_ORIGINS=https://<your-app>.vercel.app`
   - `OPENROUTER_API_KEY` (optional; RCA wording polish only)
   - Stripe test keys (optional; checkout stays closed without them)
3. The container runs `alembic upgrade head` on start (creates tables in
   Supabase), then uvicorn. Health check path: `/health` (readiness `/ready`).
4. Chroma KB lives on the container filesystem and is rebuilt from seed
   runbooks; on Render free (ephemeral disk) it resets on redeploy — the KB
   is shared seed content, so no user data is lost. User data is in Supabase.

### 3. Frontend — Vercel

1. Import the repo; **Root Directory** `frontend`, framework preset Vite.
2. Env var `VITE_API_URL=https://<your-backend>.onrender.com`
   (baked in at build time; the frontend calls the backend directly —
   no rewrite needed). Redeploy after changing it.
3. After the first deploy, set Render `FRONTEND_ORIGINS` to the exact
   Vercel URL and restart the backend (CORS allow-list).

### Notes

- The background checker is a single-process APScheduler job — fine for one
  Render instance; do not scale the backend to multiple instances without
  moving to a distributed scheduler/lock.
- Stripe is **test mode only**: live keys are refused by design. Going live
  needs a real Price, removing that guard deliberately, and a configured
  webhook secret.
- Render free web services sleep after inactivity; the first request after
  sleep takes ~30-60s to wake.

## What works without a key vs with `OPENROUTER_API_KEY`

| Capability | No key (template mode) | With key (openrouter mode) |
|---|---|---|
| Timeline build, KB retrieval, hypotheses, validation, ranking | ✅ identical | ✅ identical |
| Confidence scores, evidence, citations | ✅ identical | ✅ identical |
| RCA summary wording | deterministic template | model-polished 2-sentence summary (facts unchanged) |
| Recommendation + approval gate + audit trail | ✅ identical | ✅ identical |

The model is **never** the decider: hypotheses, confidence and citations come
from the deterministic engine in both modes, so a model outage or a missing
key cannot change an RCA. The key only buys nicer prose.

## Tradeoffs & limitations

- **Deterministic rules instead of LLM reasoning.** The hypothesis engine is
  regex/check-based over the timeline. Fully reproducible and offline, but it
  only recognises the failure modes encoded in `backend/app/analysis.py`. A
  novel failure mode scores low on everything and lands in `human-review` —
  by design, not by accident.
- **Hash embeddings instead of a real embedding model.** Chroma retrieval uses
  a 384-dim MD5 token-hash embedding (no download, no key, instant). Recall
  is keyword-level, not semantic. Swap `HashEmbeddingFunction` in
  `backend/app/retrieval.py` for a real model to fix this.
- **KB is org-shared in v2.** Seed runbooks/postmortems are shared across orgs;
  there is no API yet to add org-owned KB docs. Retrieval filters by org but
  every org reads the same shared KB.
- **Invite is a placeholder.** `POST /orgs/{id}/invite` records the invite and
  returns a token; no email is sent. Wire Brevo/SMTP to make it real.
- **Stripe is test-mode only, not live-verified with real keys.** Checkout
  returns 503 until test keys + Price are configured. Webhook signature
  verification only runs when `STRIPE_WEBHOOK_SECRET` is set.
- **Single-process scheduler.** APScheduler runs in the web process; no
  multi-worker coordination.
- **Seeded scenarios are synthetic (dev only).** `POST /seed` is disabled in
  production; seeded investigations are flagged `simulated_data: true` in the
  API. Real monitors contribute real check history; full log/metrics/tracing
  integration is a future node replacement.
- **Eval is tiny (n=3).** The scorecard proves the three seeded paths, not
  generalisation. Expanding `eval/eval_dataset.json` is the first step before
  trusting accuracy claims.

## Failure analysis (known limits)

1. **Unknown failure modes → inconclusive, not wrong.** If no hypothesis has
   supporting evidence, the RCA is `human-review` with confidence 0 and the
   recommendation is "escalate to a human SRE". The agent would rather say
   "I don't know" than hallucinate a cause.
2. **Low-confidence RCA is flagged, not hidden.** Confidence < 0.45 sets
   `needs_human_review: true` and the UI shows a warning banner.
3. **Ambiguous signals.** A deploy *and* pool saturation together would rank
   both highly; the UI shows all hypotheses with their evidence so the human
   can judge, instead of the agent silently picking one.
4. **LLM failure is silent-safe.** Any OpenRouter error (bad key, rate limit,
   timeout) falls back to the template summary; the investigation still
   completes.
5. **Approval is not execution.** Approving a rollback does not roll anything
   back — there is no executor by design. This is the safety invariant tested
   by the test suite.
6. **v1 rows stay org-less.** After the Alembic migration, v1 incidents have
   `org_id = NULL` and are invisible to the org-scoped API by design — re-seed
   via `POST /seed`. See `backend/MIGRATION.md`.

## Project layout

```
incidentlens-v3.0.0/
├── README.md
├── docker-compose.yml
├── .env.example                 # VITE_API_URL (frontend)
├── backend/
│   ├── Dockerfile
│   ├── .env.example
│   ├── alembic.ini / alembic/   # migrations (0001_v2_schema)
│   ├── MIGRATION.md             # v1 → v2 notes
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py        # FastAPI endpoints + approval gate
│   │   ├── models.py      # SQLAlchemy: users, orgs, monitors, billing…
│   │   ├── auth.py        # JWT HS256 + bcrypt + auth rate limit
│   │   ├── billing.py     # plans, quotas, Stripe test-mode
│   │   ├── checker.py     # APScheduler monitor checker
│   │   ├── graph.py       # LangGraph investigation loop (6 nodes)
│   │   ├── analysis.py    # deterministic hypothesis engine
│   │   ├── retrieval.py   # Chroma KB + hash embeddings
│   │   ├── llm.py         # OpenRouter client + template fallback
│   │   ├── seed_data.py   # runbooks, postmortems, simulated telemetry
│   │   ├── ingest.py      # seeding pipeline
│   │   ├── db.py          # SQLAlchemy store + audit trail
│   │   ├── config.py      # env config, prod fail-closed
│   │   └── logging_config.py  # JSON logging + request IDs
│   └── tests/             # 62 pytest tests (auth, tenancy, limits, monitors, production…)
├── frontend/
│   ├── Dockerfile
│   └── src/               # React dashboard: auth, overview, incidents,
│                          # monitors, billing, settings (light theme default)
├── eval/
│   ├── eval_dataset.json
│   ├── scorecard.py       # registers an eval user, seeds, runs with token
│   ├── scorecard_results.json
│   └── demo_outputs.json
└── data/                  # created at runtime (gitignored): incidents.db, chroma/
```
