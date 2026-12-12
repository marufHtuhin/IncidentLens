"""IncidentLens FastAPI backend (v3.0.0 — production SaaS).

Auth: JWT bearer token, active org in the token claim (see auth.py).
Every incident/monitor/KB query is filtered by the active org_id.

Endpoints:
  GET  /health                         (public) liveness
  GET  /ready                          (public) DB + Chroma reachable
  POST /auth/register  /auth/login     (rate-limited 5/min per IP)
  POST /auth/change-password
  GET  /auth/me
  GET  /orgs  POST /orgs
  POST /orgs/{id}/switch               new token scoped to that org
  GET  /orgs/{id}/members
  POST /orgs/{id}/invite               placeholder — NO email is sent
  GET  /billing
  POST /billing/checkout               Stripe TEST mode only
  POST /billing/webhook                Stripe webhook (signature verified
                                        only if STRIPE_WEBHOOK_SECRET set)
  GET  /monitors  POST /monitors  (Free plan: 3 max)
  GET  /monitors/{id}  PATCH /monitors/{id}  DELETE /monitors/{id}
  POST /monitors/{id}/check            manual check now
  POST /seed                           dev only: seeds 3 synthetic scenarios
                                        into caller's org (403 in production)
  GET  /incidents  POST /incidents
  GET  /incidents/{id}
  POST /incidents/{id}/investigate     counts toward the monthly quota
  POST /incidents/{id}/approve|reject  human approval gate

Safety contract: the agent NEVER applies a fix. /approve records the
human's approval of the PROPOSED action only — applying it is a separate,
manual step for the operator. /reject records the rejection with a reason.
"""

import json
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field

from . import auth, billing, checker, config, db
from .graph import run_investigation
from .ingest import seed_all
from .logging_config import RequestIdMiddleware, setup_logging
from .retrieval import get_collection

log = logging.getLogger("incidentlens.main")
setup_logging()

# Create tables on import too (idempotent): the lifespan does this as well,
# but import-time init keeps the app usable when lifespan is skipped
# (e.g. TestClient without a context manager) and on a fresh data dir
# before any migration has run. Existing v1 DBs still need
# `alembic upgrade head` to gain the new org columns.
db.init_db()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    config.validate_prod_config()  # fail closed in prod without SECRET_KEY
    if not config.SECRET_KEY:
        log.warning("SECRET_KEY not set — using dev-only placeholder; "
                    "set SECRET_KEY before any real deployment")
    db.init_db()
    if config.ENABLE_SCHEDULER:
        checker.start_scheduler()
    yield
    checker.stop_scheduler()


app = FastAPI(
    title="IncidentLens",
    description="Autonomous SRE incident investigation & root cause analysis "
                "(multi-tenant SaaS, human approval gate).",
    version="3.0.0",
    lifespan=lifespan,
)

# CORS: dev keeps the localhost-regex rule (any localhost/127.0.0.1 port:
# vite dev 5173, preview 4173, or any other local port). In production the
# allow-list comes from FRONTEND_ORIGINS (comma-separated); with no list
# set, no cross-origin requests are allowed (fail closed).
if config.ENVIRONMENT == "production":
    origins = [o.strip() for o in config.FRONTEND_ORIGINS.split(",") if o.strip()]
    if not origins:
        log.warning("ENVIRONMENT=production but FRONTEND_ORIGINS is empty — "
                    "no cross-origin requests will be allowed")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_methods=["*"],
        allow_headers=["*"],
    )
app.add_middleware(RequestIdMiddleware)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    name: str = Field(min_length=1)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8)


class CreateOrgRequest(BaseModel):
    name: str = Field(min_length=1)


class InviteRequest(BaseModel):
    email: EmailStr
    role: str = Field(default="member", pattern="^(owner|member)$")


class CreateMonitorRequest(BaseModel):
    name: str = Field(min_length=1)
    url: str = Field(min_length=8)
    interval_seconds: int = Field(default=60, ge=10)
    failure_threshold: int = Field(default=2, ge=1)


class UpdateMonitorRequest(BaseModel):
    name: str | None = None
    url: str | None = None
    interval_seconds: int | None = Field(default=None, ge=10)
    failure_threshold: int | None = Field(default=None, ge=1)
    is_active: bool | None = None


class CheckoutRequest(BaseModel):
    success_url: str = "http://localhost:5173/billing/success?session_id={CHECKOUT_SESSION_ID}"
    cancel_url: str = "http://localhost:5173/billing/cancel"


class CreateIncident(BaseModel):
    title: str = Field(min_length=3)
    service: str = Field(min_length=1)
    severity: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    alert: str = Field(min_length=3)
    scenario_key: str | None = None


class Decision(BaseModel):
    decided_by: str | None = None
    reason: str = ""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

OrgContext = dict  # {"user": ..., "org": ..., "role": ...}


def _token_response(user: dict, org: dict) -> dict:
    role = org.get("role")
    if role is None:
        membership = db.get_membership(user["id"], org["id"])
        role = membership["role"] if membership else None
    org_out = dict(org)
    if role is not None:
        org_out["role"] = role
    return {
        "access_token": auth.create_access_token(user["id"], org["id"]),
        "token_type": "bearer",
        "user": user,
        "org": org_out,
    }


def _require_owner(ctx: OrgContext) -> None:
    if ctx["role"] != "owner":
        raise HTTPException(403, "only org owners can do this")


# ---------------------------------------------------------------------------
# Health / readiness (public)
# ---------------------------------------------------------------------------

@app.get("/health")
def health():
    return {
        "status": "ok",
        "version": "3.0.0",
        "llm_mode": "openrouter" if config.OPENROUTER_API_KEY else "template",
        "kb_collection": config.KB_COLLECTION,
        "simulated_data": False,
    }


@app.get("/ready")
def ready():
    problems = []
    try:
        from sqlalchemy import text as _text
        with db.session_scope() as s:
            s.execute(_text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        problems.append(f"db: {exc}")
    try:
        get_collection().count()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"chroma: {exc}")
    if problems:
        raise HTTPException(503, {"status": "not ready", "problems": problems})
    return {"status": "ready", "db": "ok", "chroma": "ok"}


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

@app.post("/auth/register", status_code=201)
def register(payload: RegisterRequest, request: Request):
    auth.check_auth_rate_limit(request)
    if db.get_user_by_email(payload.email):
        raise HTTPException(400, "email already registered")
    user = db.create_user(payload.email, auth.hash_password(payload.password),
                          payload.name)
    org_name = f"{payload.name}'s workspace"
    org = db.create_org(org_name)
    db.add_membership(user["id"], org["id"], role="owner")
    log.info("registered user %s with personal org %s", user["id"], org["id"])
    return _token_response(user, org)


@app.post("/auth/login")
def login(payload: LoginRequest, request: Request):
    auth.check_auth_rate_limit(request)
    user = db.get_user_with_hash(payload.email)
    if not user or not auth.verify_password(payload.password,
                                            user["password_hash"]):
        raise HTTPException(401, "invalid email or password")
    user = {k: v for k, v in user.items() if k != "password_hash"}
    orgs = db.list_user_orgs(user["id"])
    if not orgs:
        raise HTTPException(401, "user has no organization")
    # Active org = earliest membership; switch later via /orgs/{id}/switch.
    return _token_response(user, orgs[0])


@app.post("/auth/change-password")
def change_password(payload: ChangePasswordRequest,
                    user: dict = Depends(auth.get_current_user)):
    stored = db.get_user_with_hash(user["email"])
    if not stored or not auth.verify_password(payload.current_password,
                                              stored["password_hash"]):
        raise HTTPException(401, "current password is incorrect")
    db.update_user_password(user["id"], auth.hash_password(payload.new_password))
    return {"status": "ok", "message": "password changed"}


@app.get("/auth/me")
def me(user: dict = Depends(auth.get_current_user)):
    orgs = db.list_user_orgs(user["id"])
    return {"user": user, "orgs": orgs}


# ---------------------------------------------------------------------------
# Organizations
# ---------------------------------------------------------------------------

@app.get("/orgs")
def list_orgs(user: dict = Depends(auth.get_current_user)):
    return db.list_user_orgs(user["id"])


@app.post("/orgs", status_code=201)
def create_org(payload: CreateOrgRequest,
               user: dict = Depends(auth.get_current_user)):
    org = db.create_org(payload.name)
    db.add_membership(user["id"], org["id"], role="owner")
    return {**org, "role": "owner"}


@app.post("/orgs/{org_id}/switch")
def switch_org(org_id: str, user: dict = Depends(auth.get_current_user)):
    membership = db.get_membership(user["id"], org_id)
    org = db.get_org(org_id)
    if not org or not membership:
        raise HTTPException(403, "not a member of that organization")
    return _token_response(user, org)


@app.get("/orgs/{org_id}/members")
def list_members(org_id: str, ctx: OrgContext = Depends(auth.get_org_context)):
    if ctx["org"]["id"] != org_id:
        raise HTTPException(403, "not a member of that organization")
    return db.list_org_members(org_id)


@app.post("/orgs/{org_id}/invite", status_code=201)
def invite(org_id: str, payload: InviteRequest,
           ctx: OrgContext = Depends(auth.get_org_context)):
    _require_owner(ctx)
    if ctx["org"]["id"] != org_id:
        raise HTTPException(403, "not a member of that organization")
    inv = db.create_invite(org_id, payload.email, payload.role)
    # PLACEHOLDER: no email is sent. Invite rows are recorded so an
    # operator can share the token manually until email delivery exists.
    log.info("invite recorded for %s to org %s (no email sent)",
             payload.email, org_id)
    return {
        **inv,
        "email_sent": False,
        "message": "Invite recorded. No email was sent — email delivery is "
                   "not configured; share the invite token manually.",
    }


# ---------------------------------------------------------------------------
# Billing
# ---------------------------------------------------------------------------

@app.get("/billing")
def get_billing(ctx: OrgContext = Depends(auth.get_org_context)):
    return billing.billing_status(ctx["org"]["id"])


@app.post("/billing/checkout")
def checkout(payload: CheckoutRequest,
             ctx: OrgContext = Depends(auth.get_org_context)):
    return billing.create_checkout_session(
        ctx["org"]["id"], payload.success_url, payload.cancel_url)


@app.post("/billing/webhook")
async def webhook(request: Request):
    raw = await request.body()
    if config.STRIPE_WEBHOOK_SECRET:
        import stripe
        sig = request.headers.get("stripe-signature", "")
        try:
            event = stripe.Webhook.construct_event(
                raw, sig, config.STRIPE_WEBHOOK_SECRET)
        except Exception as exc:  # bad signature / bad payload
            log.warning("stripe webhook signature verification failed: %s", exc)
            raise HTTPException(400, "invalid webhook signature") from exc
        event = dict(event)
    else:
        log.warning("stripe webhook accepted WITHOUT signature verification "
                    "(STRIPE_WEBHOOK_SECRET not set)")
        try:
            event = json.loads(raw.decode() or "{}")
        except json.JSONDecodeError as exc:
            raise HTTPException(400, "invalid JSON") from exc
    return billing.handle_webhook_event(event)


# ---------------------------------------------------------------------------
# Monitors
# ---------------------------------------------------------------------------

@app.get("/monitors")
def list_monitors(ctx: OrgContext = Depends(auth.get_org_context)):
    return db.list_monitors(ctx["org"]["id"])


@app.post("/monitors", status_code=201)
def create_monitor(payload: CreateMonitorRequest,
                   ctx: OrgContext = Depends(auth.get_org_context)):
    billing.check_monitor_limit(ctx["org"]["id"])
    return db.create_monitor(
        ctx["org"]["id"], payload.name, payload.url,
        interval_seconds=payload.interval_seconds,
        failure_threshold=payload.failure_threshold,
    )


@app.get("/monitors/{monitor_id}")
def get_monitor(monitor_id: str,
                ctx: OrgContext = Depends(auth.get_org_context)):
    mon = db.get_monitor(monitor_id, ctx["org"]["id"])
    if not mon:
        raise HTTPException(404, "monitor not found")
    mon["checks"] = db.list_monitor_checks(monitor_id)
    return mon


@app.patch("/monitors/{monitor_id}")
def update_monitor(monitor_id: str, payload: UpdateMonitorRequest,
                   ctx: OrgContext = Depends(auth.get_org_context)):
    fields = {k: v for k, v in payload.model_dump().items() if v is not None}
    mon = db.update_monitor(monitor_id, ctx["org"]["id"], **fields)
    if not mon:
        raise HTTPException(404, "monitor not found")
    return mon


@app.delete("/monitors/{monitor_id}", status_code=204)
def delete_monitor(monitor_id: str,
                   ctx: OrgContext = Depends(auth.get_org_context)):
    if not db.delete_monitor(monitor_id, ctx["org"]["id"]):
        raise HTTPException(404, "monitor not found")
    return None


@app.post("/monitors/{monitor_id}/check")
def check_monitor_now(monitor_id: str,
                      ctx: OrgContext = Depends(auth.get_org_context)):
    mon = db.get_monitor(monitor_id, ctx["org"]["id"])
    if not mon:
        raise HTTPException(404, "monitor not found")
    return checker.check_monitor(monitor_id)


# ---------------------------------------------------------------------------
# Seed (org-scoped)
# ---------------------------------------------------------------------------

@app.post("/seed")
def seed(ctx: OrgContext = Depends(auth.get_org_context)):
    # Seeded scenarios carry synthetic telemetry — development only.
    # Production workspaces get incidents from real monitors or manual entry.
    if config.ENVIRONMENT == "production":
        raise HTTPException(
            403, "Seeding is disabled in production. Add a monitor or "
                 "create an incident manually.")
    result = seed_all(reset=False, org_id=ctx["org"]["id"])
    result["org_id"] = ctx["org"]["id"]
    return result


# ---------------------------------------------------------------------------
# Incidents (org-scoped)
# ---------------------------------------------------------------------------

@app.get("/incidents")
def list_incidents(ctx: OrgContext = Depends(auth.get_org_context)):
    return db.list_incidents(org_id=ctx["org"]["id"])


@app.post("/incidents", status_code=201)
def create_incident(payload: CreateIncident,
                    ctx: OrgContext = Depends(auth.get_org_context)):
    return db.create_incident(
        title=payload.title, service=payload.service,
        severity=payload.severity, alert=payload.alert,
        scenario_key=payload.scenario_key,
        org_id=ctx["org"]["id"], user_id=ctx["user"]["id"],
    )


@app.get("/incidents/{incident_id}")
def get_incident(incident_id: str,
                 ctx: OrgContext = Depends(auth.get_org_context)):
    inc = db.get_incident(incident_id, org_id=ctx["org"]["id"])
    if not inc:
        raise HTTPException(404, "incident not found")
    inc["audit"] = db.get_audit(incident_id)
    return inc


@app.post("/incidents/{incident_id}/investigate")
def investigate(incident_id: str,
                ctx: OrgContext = Depends(auth.get_org_context)):
    inc = db.get_incident(incident_id, org_id=ctx["org"]["id"])
    if not inc:
        raise HTTPException(404, "incident not found")
    if inc["status"] == "investigating":
        raise HTTPException(409, "investigation already running")
    billing.check_investigation_quota(ctx["org"]["id"])
    result = run_investigation(inc)
    db.increment_usage(ctx["org"]["id"])
    result["audit"] = db.get_audit(incident_id)
    return result


def _decide(incident_id: str, decision: Decision, approve: bool,
            ctx: OrgContext):
    inc = db.get_incident(incident_id, org_id=ctx["org"]["id"])
    if not inc:
        raise HTTPException(404, "incident not found")
    if not inc.get("recommendation"):
        raise HTTPException(409, "no recommendation to decide on — investigate first")
    if inc["recommendation"].get("status") != "awaiting_approval":
        raise HTTPException(409,
                            f"recommendation already {inc['recommendation']['status']}")
    decided_by = decision.decided_by or ctx["user"]["name"] or ctx["user"]["email"]
    rec = dict(inc["recommendation"])
    if approve:
        rec["status"] = "approved"
        rec["approved_by"] = decided_by
        new_status = "approved"
        action = "recommendation.approved"
        detail = (f"{decided_by} APPROVED '{rec['type']}'. "
                  f"NOTE: approval only — the action itself is NOT applied "
                  f"by the agent and must be executed manually by the operator. "
                  f"Reason: {decision.reason}")
    else:
        rec["status"] = "rejected"
        rec["approved_by"] = decided_by
        new_status = "rejected"
        action = "recommendation.rejected"
        detail = (f"{decided_by} REJECTED '{rec['type']}'. "
                  f"Reason: {decision.reason}")
    db.update_incident(incident_id, status=new_status,
                       recommendation_json=_json(rec))
    db.log_audit(incident_id, "human", action, detail, org_id=ctx["org"]["id"])
    result = db.get_incident(incident_id, org_id=ctx["org"]["id"])
    result["audit"] = db.get_audit(incident_id)
    return result


@app.post("/incidents/{incident_id}/approve")
def approve(incident_id: str, decision: Decision | None = None,
            ctx: OrgContext = Depends(auth.get_org_context)):
    return _decide(incident_id, decision or Decision(), approve=True, ctx=ctx)


@app.post("/incidents/{incident_id}/reject")
def reject(incident_id: str, decision: Decision | None = None,
           ctx: OrgContext = Depends(auth.get_org_context)):
    return _decide(incident_id, decision or Decision(), approve=False, ctx=ctx)


def _json(obj) -> str:
    return json.dumps(obj)
