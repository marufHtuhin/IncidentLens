"""SQLAlchemy models for IncidentLens v2.

Portable across SQLite (local dev) and Postgres/TiDB (production): no
SQLite-only SQL, no server-side defaults that differ per dialect.
All ids are application-generated strings (UUID hex) except
autoincrement integer PKs on history/audit tables.

Tables carried over from v1 (same names/columns, plus the new nullable
org columns): incidents, audit_events.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(String(32), primary_key=True, default=new_id)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    name = Column(String(255), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    memberships = relationship("Membership", back_populates="user",
                               cascade="all, delete-orphan")


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(String(32), primary_key=True, default=new_id)
    name = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    memberships = relationship("Membership", back_populates="organization",
                               cascade="all, delete-orphan")


class Membership(Base):
    """user <-> org with a role. One row per (user, org)."""

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "org_id",
                                       name="uq_membership_user_org"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(32), ForeignKey("users.id"), nullable=False)
    org_id = Column(String(32), ForeignKey("organizations.id"), nullable=False)
    role = Column(String(20), nullable=False, default="member")  # owner | member
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    user = relationship("User", back_populates="memberships")
    organization = relationship("Organization", back_populates="memberships")


class Invite(Base):
    """Org invite placeholder. No email is sent (see main.py): the row is
    recorded and the invite token is returned so an operator can share it
    manually until email delivery is wired up."""

    __tablename__ = "invites"

    id = Column(String(32), primary_key=True, default=new_id)
    org_id = Column(String(32), ForeignKey("organizations.id"), nullable=False)
    email = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="member")
    token = Column(String(64), nullable=False, unique=True)
    status = Column(String(20), nullable=False, default="pending")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Monitor(Base):
    __tablename__ = "monitors"

    id = Column(String(32), primary_key=True, default=new_id)
    org_id = Column(String(32), ForeignKey("organizations.id"), nullable=False,
                    index=True)
    name = Column(String(255), nullable=False)
    url = Column(String(2048), nullable=False)
    interval_seconds = Column(Integer, nullable=False, default=60)
    failure_threshold = Column(Integer, nullable=False, default=2)
    consecutive_failures = Column(Integer, nullable=False, default=0)
    last_status = Column(String(20))  # 'up' | 'down' | 'error' | None
    last_latency_ms = Column(Float)
    last_checked_at = Column(DateTime(timezone=True))
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    checks = relationship("MonitorCheck", back_populates="monitor",
                          cascade="all, delete-orphan")


class MonitorCheck(Base):
    """One row per HTTP check: latency/status history."""

    __tablename__ = "monitor_checks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    monitor_id = Column(String(32), ForeignKey("monitors.id"), nullable=False,
                        index=True)
    status_code = Column(Integer)
    latency_ms = Column(Float)
    ok = Column(Boolean, nullable=False, default=False)
    error = Column(Text)
    checked_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    monitor = relationship("Monitor", back_populates="checks")


class Incident(Base):
    __tablename__ = "incidents"

    # v1 id format kept: "INC-<8 hex>" so old links keep working.
    id = Column(String(16), primary_key=True)
    org_id = Column(String(32), ForeignKey("organizations.id"), index=True)
    user_id = Column(String(32), ForeignKey("users.id"))
    monitor_id = Column(String(32), ForeignKey("monitors.id"))
    title = Column(String(500), nullable=False)
    service = Column(String(255), nullable=False)
    severity = Column(String(20), nullable=False, default="medium")
    status = Column(String(20), nullable=False, default="open")
    alert = Column(Text, nullable=False)
    scenario_key = Column(String(64))
    investigation_json = Column(Text)
    recommendation_json = Column(Text)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    incident_id = Column(String(16), ForeignKey("incidents.id"), nullable=False,
                         index=True)
    org_id = Column(String(32), ForeignKey("organizations.id"))
    actor = Column(String(20), nullable=False)  # 'agent' | 'human'
    action = Column(String(128), nullable=False)  # e.g. 'investigation.started'
    detail = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(String(32), primary_key=True, default=new_id)
    org_id = Column(String(32), ForeignKey("organizations.id"), nullable=False,
                    unique=True, index=True)
    plan = Column(String(20), nullable=False, default="free")  # free | pro
    stripe_customer_id = Column(String(255))
    stripe_subscription_id = Column(String(255))
    status = Column(String(32), nullable=False, default="inactive")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow,
                        onupdate=utcnow)


class UsageCounter(Base):
    """Investigations used per org per calendar month (YYYY-MM)."""

    __tablename__ = "usage_counters"
    __table_args__ = (UniqueConstraint("org_id", "month",
                                       name="uq_usage_org_month"),)

    id = Column(String(32), primary_key=True, default=new_id)
    org_id = Column(String(32), ForeignKey("organizations.id"), nullable=False,
                    index=True)
    month = Column(String(7), nullable=False)  # 'YYYY-MM'
    investigations_used = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow,
                        onupdate=utcnow)
