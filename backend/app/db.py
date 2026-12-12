"""IncidentLens data layer: SQLAlchemy over PostgreSQL in production
(DATABASE_URL) or SQLite for local dev. No dialect-specific SQL.

The v1 function API is preserved (create_incident / get_incident /
list_incidents / update_incident / log_audit / get_audit / init_db /
reset_db) so graph.py, ingest.py and the v1 tests keep working; the new
org/user/monitor/billing helpers live alongside it.

Engine is built lazily from config.database_url() and re-created when the
URL changes (tests repoint DATA_DIR per test).
"""

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from . import config
from .models import (
    AuditEvent,
    Base,
    Incident,
    Invite,
    Membership,
    Monitor,
    MonitorCheck,
    Organization,
    Subscription,
    UsageCounter,
    User,
    new_id,
    utcnow,
)

_engine = None
_engine_url = None


def get_engine():
    global _engine, _engine_url
    url = config.database_url()
    if _engine is None or _engine_url != url:
        if _engine is not None:
            _engine.dispose()
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        if url.startswith("sqlite"):
            Path(url.split("sqlite:///")[-1]).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(url, connect_args=connect_args, future=True,
                                pool_pre_ping=True)
        _engine_url = url
    return _engine


@contextmanager
def session_scope():
    """Yield a session; commit on success, rollback on error."""
    session = sessionmaker(bind=get_engine(), autoflush=False,
                           expire_on_commit=False)()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """Create all tables if missing. Does NOT migrate an existing v1 DB —
    run `alembic upgrade head` for that (see backend/MIGRATION.md)."""
    Base.metadata.create_all(get_engine())


def reset_db() -> None:
    """Drop + recreate every table (used by /seed reset and tests)."""
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Serializers (API shape kept identical to v1, plus org/user/monitor ids)
# ---------------------------------------------------------------------------

def _incident_to_dict(inc: Incident) -> dict:
    return {
        "id": inc.id,
        "title": inc.title,
        "service": inc.service,
        "severity": inc.severity,
        "status": inc.status,
        "alert": inc.alert,
        "scenario_key": inc.scenario_key,
        "investigation": json.loads(inc.investigation_json)
        if inc.investigation_json else None,
        "recommendation": json.loads(inc.recommendation_json)
        if inc.recommendation_json else None,
        "created_at": inc.created_at.isoformat() if inc.created_at else None,
        "org_id": inc.org_id,
        "user_id": inc.user_id,
        "monitor_id": inc.monitor_id,
    }


def _monitor_to_dict(mon: Monitor) -> dict:
    return {
        "id": mon.id,
        "org_id": mon.org_id,
        "name": mon.name,
        "url": mon.url,
        "interval_seconds": mon.interval_seconds,
        "failure_threshold": mon.failure_threshold,
        "consecutive_failures": mon.consecutive_failures,
        "last_status": mon.last_status,
        "last_latency_ms": mon.last_latency_ms,
        "last_checked_at": mon.last_checked_at.isoformat()
        if mon.last_checked_at else None,
        "is_active": mon.is_active,
        "created_at": mon.created_at.isoformat() if mon.created_at else None,
    }


def _user_to_dict(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def _org_to_dict(org: Organization, role: str | None = None) -> dict:
    d = {
        "id": org.id,
        "name": org.name,
        "created_at": org.created_at.isoformat() if org.created_at else None,
    }
    if role is not None:
        d["role"] = role
    return d


# ---------------------------------------------------------------------------
# Incidents (v1 API, now org-aware)
# ---------------------------------------------------------------------------

def create_incident(title: str, service: str, severity: str, alert: str,
                    scenario_key: str | None = None,
                    org_id: str | None = None,
                    user_id: str | None = None,
                    monitor_id: str | None = None) -> dict:
    incident_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
    with session_scope() as s:
        s.add(Incident(
            id=incident_id, title=title, service=service, severity=severity,
            status="open", alert=alert, scenario_key=scenario_key,
            org_id=org_id, user_id=user_id, monitor_id=monitor_id,
            created_at=utcnow(),
        ))
    log_audit(incident_id, "human", "incident.created",
              f"Incident created for {service} ({severity})", org_id=org_id)
    return get_incident(incident_id)


def get_incident(incident_id: str, org_id: str | None = None) -> dict | None:
    with session_scope() as s:
        q = s.query(Incident).filter(Incident.id == incident_id)
        if org_id is not None:
            q = q.filter(Incident.org_id == org_id)
        inc = q.first()
        return _incident_to_dict(inc) if inc else None


def list_incidents(org_id: str | None = None) -> list[dict]:
    with session_scope() as s:
        q = s.query(Incident)
        if org_id is not None:
            q = q.filter(Incident.org_id == org_id)
        rows = q.order_by(Incident.created_at.desc()).all()
        return [_incident_to_dict(r) for r in rows]


def update_incident(incident_id: str, **fields) -> dict | None:
    allowed = {"status", "investigation_json", "recommendation_json"}
    with session_scope() as s:
        inc = s.query(Incident).filter(Incident.id == incident_id).first()
        if not inc:
            return None
        for k, v in fields.items():
            if k in allowed:
                setattr(inc, k, v)
    return get_incident(incident_id)


# ---------------------------------------------------------------------------
# Audit trail
# ---------------------------------------------------------------------------

def log_audit(incident_id: str, actor: str, action: str, detail: str = "",
              org_id: str | None = None) -> None:
    with session_scope() as s:
        s.add(AuditEvent(
            incident_id=incident_id, org_id=org_id, actor=actor,
            action=action, detail=detail, created_at=utcnow(),
        ))


def get_audit(incident_id: str) -> list[dict]:
    with session_scope() as s:
        rows = (s.query(AuditEvent)
                .filter(AuditEvent.incident_id == incident_id)
                .order_by(AuditEvent.id.asc()).all())
        return [{
            "actor": r.actor, "action": r.action, "detail": r.detail,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows]


# ---------------------------------------------------------------------------
# Users / orgs / memberships
# ---------------------------------------------------------------------------

def get_user_by_email(email: str) -> dict | None:
    with session_scope() as s:
        u = s.query(User).filter(User.email == email).first()
        return _user_to_dict(u) if u else None


def get_user(user_id: str) -> dict | None:
    with session_scope() as s:
        u = s.query(User).filter(User.id == user_id).first()
        return _user_to_dict(u) if u else None


def get_user_with_hash(email: str) -> dict | None:
    """Internal: returns the dict plus password_hash (for login verify)."""
    with session_scope() as s:
        u = s.query(User).filter(User.email == email).first()
        if not u:
            return None
        d = _user_to_dict(u)
        d["password_hash"] = u.password_hash
        return d


def create_user(email: str, password_hash: str, name: str) -> dict:
    with session_scope() as s:
        u = User(email=email, password_hash=password_hash, name=name,
                 created_at=utcnow())
        s.add(u)
        s.flush()
        return _user_to_dict(u)


def update_user_password(user_id: str, password_hash: str) -> None:
    with session_scope() as s:
        u = s.query(User).filter(User.id == user_id).first()
        if u:
            u.password_hash = password_hash


def create_org(name: str) -> dict:
    with session_scope() as s:
        org = Organization(name=name, created_at=utcnow())
        s.add(org)
        s.flush()
        return _org_to_dict(org)


def get_org(org_id: str) -> dict | None:
    with session_scope() as s:
        org = s.query(Organization).filter(Organization.id == org_id).first()
        return _org_to_dict(org) if org else None


def add_membership(user_id: str, org_id: str, role: str) -> None:
    with session_scope() as s:
        existing = (s.query(Membership)
                    .filter(Membership.user_id == user_id,
                            Membership.org_id == org_id).first())
        if not existing:
            s.add(Membership(user_id=user_id, org_id=org_id, role=role,
                             created_at=utcnow()))


def get_membership(user_id: str, org_id: str) -> dict | None:
    with session_scope() as s:
        m = (s.query(Membership)
             .filter(Membership.user_id == user_id,
                     Membership.org_id == org_id).first())
        return {"role": m.role} if m else None


def list_user_orgs(user_id: str) -> list[dict]:
    with session_scope() as s:
        rows = (s.query(Organization, Membership.role)
                .join(Membership, Membership.org_id == Organization.id)
                .filter(Membership.user_id == user_id)
                .order_by(Organization.created_at.asc()).all())
        return [_org_to_dict(org, role=role) for org, role in rows]


def list_org_members(org_id: str) -> list[dict]:
    with session_scope() as s:
        rows = (s.query(User, Membership.role)
                .join(Membership, Membership.user_id == User.id)
                .filter(Membership.org_id == org_id)
                .order_by(User.created_at.asc()).all())
        return [{
            "id": u.id, "email": u.email, "name": u.name, "role": role,
        } for u, role in rows]


def create_invite(org_id: str, email: str, role: str) -> dict:
    token = uuid.uuid4().hex + uuid.uuid4().hex
    with session_scope() as s:
        inv = Invite(org_id=org_id, email=email, role=role, token=token,
                     status="pending", created_at=utcnow())
        s.add(inv)
        s.flush()
        return {
            "id": inv.id, "org_id": inv.org_id, "email": inv.email,
            "role": inv.role, "token": inv.token, "status": inv.status,
            "created_at": inv.created_at.isoformat(),
        }


# ---------------------------------------------------------------------------
# Monitors
# ---------------------------------------------------------------------------

def create_monitor(org_id: str, name: str, url: str,
                   interval_seconds: int = 60,
                   failure_threshold: int = 2) -> dict:
    with session_scope() as s:
        mon = Monitor(org_id=org_id, name=name, url=url,
                      interval_seconds=interval_seconds,
                      failure_threshold=failure_threshold,
                      consecutive_failures=0, is_active=True,
                      created_at=utcnow())
        s.add(mon)
        s.flush()
        return _monitor_to_dict(mon)


def get_monitor(monitor_id: str, org_id: str | None = None) -> dict | None:
    with session_scope() as s:
        q = s.query(Monitor).filter(Monitor.id == monitor_id)
        if org_id is not None:
            q = q.filter(Monitor.org_id == org_id)
        mon = q.first()
        return _monitor_to_dict(mon) if mon else None


def list_monitors(org_id: str) -> list[dict]:
    with session_scope() as s:
        rows = (s.query(Monitor).filter(Monitor.org_id == org_id)
                .order_by(Monitor.created_at.desc()).all())
        return [_monitor_to_dict(r) for r in rows]


def count_monitors(org_id: str) -> int:
    with session_scope() as s:
        return s.query(Monitor).filter(Monitor.org_id == org_id).count()


def update_monitor(monitor_id: str, org_id: str, **fields) -> dict | None:
    allowed = {"name", "url", "interval_seconds", "failure_threshold",
               "is_active", "consecutive_failures", "last_status",
               "last_latency_ms", "last_checked_at"}
    with session_scope() as s:
        mon = (s.query(Monitor)
               .filter(Monitor.id == monitor_id,
                       Monitor.org_id == org_id).first())
        if not mon:
            return None
        for k, v in fields.items():
            if k in allowed:
                setattr(mon, k, v)
    return get_monitor(monitor_id, org_id)


def delete_monitor(monitor_id: str, org_id: str) -> bool:
    with session_scope() as s:
        mon = (s.query(Monitor)
               .filter(Monitor.id == monitor_id,
                       Monitor.org_id == org_id).first())
        if not mon:
            return False
        s.delete(mon)
        return True


def record_monitor_check(monitor_id: str, status_code: int | None,
                         latency_ms: float | None, ok: bool,
                         error: str | None = None) -> dict:
    with session_scope() as s:
        s.add(MonitorCheck(monitor_id=monitor_id, status_code=status_code,
                           latency_ms=latency_ms, ok=ok, error=error,
                           checked_at=utcnow()))
        mon = s.query(Monitor).filter(Monitor.id == monitor_id).first()
        if mon:
            mon.last_status = "up" if ok else ("down" if status_code else "error")
            mon.last_latency_ms = latency_ms
            mon.last_checked_at = utcnow()
            mon.consecutive_failures = 0 if ok else mon.consecutive_failures + 1
    return get_monitor(monitor_id)


def list_monitor_checks(monitor_id: str, limit: int = 20) -> list[dict]:
    with session_scope() as s:
        rows = (s.query(MonitorCheck)
                .filter(MonitorCheck.monitor_id == monitor_id)
                .order_by(MonitorCheck.id.desc()).limit(limit).all())
        return [{
            "id": r.id, "monitor_id": r.monitor_id,
            "status_code": r.status_code, "latency_ms": r.latency_ms,
            "ok": r.ok, "error": r.error,
            "checked_at": r.checked_at.isoformat() if r.checked_at else None,
        } for r in rows]


def list_active_monitors() -> list[dict]:
    with session_scope() as s:
        rows = (s.query(Monitor).filter(Monitor.is_active.is_(True)).all())
        return [_monitor_to_dict(r) for r in rows]


def get_open_incident_for_monitor(monitor_id: str) -> dict | None:
    with session_scope() as s:
        inc = (s.query(Incident)
               .filter(Incident.monitor_id == monitor_id,
                       Incident.status.in_(["open", "investigating",
                                            "investigated"]))
               .order_by(Incident.created_at.desc()).first())
        return _incident_to_dict(inc) if inc else None


# ---------------------------------------------------------------------------
# Subscriptions / usage
# ---------------------------------------------------------------------------

def get_subscription(org_id: str) -> dict | None:
    with session_scope() as s:
        sub = s.query(Subscription).filter(Subscription.org_id == org_id).first()
        if not sub:
            return None
        return {
            "id": sub.id, "org_id": sub.org_id, "plan": sub.plan,
            "stripe_customer_id": sub.stripe_customer_id,
            "stripe_subscription_id": sub.stripe_subscription_id,
            "status": sub.status,
        }


def upsert_subscription(org_id: str, plan: str, status: str,
                        stripe_customer_id: str | None = None,
                        stripe_subscription_id: str | None = None) -> dict:
    with session_scope() as s:
        sub = s.query(Subscription).filter(Subscription.org_id == org_id).first()
        if not sub:
            sub = Subscription(org_id=org_id, plan=plan, status=status,
                               stripe_customer_id=stripe_customer_id,
                               stripe_subscription_id=stripe_subscription_id,
                               created_at=utcnow(), updated_at=utcnow())
            s.add(sub)
        else:
            sub.plan = plan
            sub.status = status
            if stripe_customer_id:
                sub.stripe_customer_id = stripe_customer_id
            if stripe_subscription_id:
                sub.stripe_subscription_id = stripe_subscription_id
            sub.updated_at = utcnow()
        s.flush()
        return {
            "id": sub.id, "org_id": sub.org_id, "plan": sub.plan,
            "stripe_customer_id": sub.stripe_customer_id,
            "stripe_subscription_id": sub.stripe_subscription_id,
            "status": sub.status,
        }


def update_subscription_by_stripe_id(stripe_subscription_id: str,
                                     status: str) -> dict | None:
    with session_scope() as s:
        sub = (s.query(Subscription)
               .filter(Subscription.stripe_subscription_id
                       == stripe_subscription_id).first())
        if not sub:
            return None
        sub.status = status
        sub.updated_at = utcnow()
        s.flush()
        return {"org_id": sub.org_id, "plan": sub.plan, "status": sub.status}


def current_month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def get_usage(org_id: str, month: str | None = None) -> int:
    month = month or current_month()
    with session_scope() as s:
        row = (s.query(UsageCounter)
               .filter(UsageCounter.org_id == org_id,
                       UsageCounter.month == month).first())
        return row.investigations_used if row else 0


def increment_usage(org_id: str, month: str | None = None) -> int:
    month = month or current_month()
    with session_scope() as s:
        row = (s.query(UsageCounter)
               .filter(UsageCounter.org_id == org_id,
                       UsageCounter.month == month).first())
        if not row:
            row = UsageCounter(org_id=org_id, month=month,
                               investigations_used=0, updated_at=utcnow())
            s.add(row)
        row.investigations_used += 1
        row.updated_at = utcnow()
        s.flush()
        return row.investigations_used


def set_usage(org_id: str, month: str, investigations_used: int) -> None:
    """Test helper: set the counter directly."""
    with session_scope() as s:
        row = (s.query(UsageCounter)
               .filter(UsageCounter.org_id == org_id,
                       UsageCounter.month == month).first())
        if not row:
            row = UsageCounter(org_id=org_id, month=month,
                               investigations_used=investigations_used,
                               updated_at=utcnow())
            s.add(row)
        else:
            row.investigations_used = investigations_used
            row.updated_at = utcnow()
