"""v2 schema: multi-tenant SaaS tables + org columns on v1 tables.

Revision ID: 0001
Revises: (none — v1 had no migrations; v1 tables were created by
         db.init_db() with raw sqlite3)
Create Date: 2026-12-12

Upgrade path:
  * Fresh DB: creates every table (v1 + v2).
  * Existing v1 SQLite DB (incidents + audit_events, no org columns):
    keeps all rows and ALTERs the two tables to add the new nullable
    columns. New tables are created empty.
  Safe to re-run: every step checks for existence first.
"""

from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _table_exists(bind, name: str) -> bool:
    return name in sa.inspect(bind).get_table_names()


def _columns(bind, table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def _add_column_if_missing(bind, table: str, column: sa.Column) -> None:
    if column.name not in _columns(bind, table):
        op.add_column(table, column)


def upgrade() -> None:
    bind = op.get_bind()

    # --- New v2 tables ------------------------------------------------------
    if not _table_exists(bind, "users"):
        op.create_table(
            "users",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("name", sa.String(255), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("email"),
        )
        op.create_index("ix_users_email", "users", ["email"])

    if not _table_exists(bind, "organizations"):
        op.create_table(
            "organizations",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    if not _table_exists(bind, "memberships"):
        op.create_table(
            "memberships",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.String(32),
                      sa.ForeignKey("users.id"), nullable=False),
            sa.Column("org_id", sa.String(32),
                      sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("role", sa.String(20), nullable=False,
                      server_default="member"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "org_id",
                                name="uq_membership_user_org"),
        )

    if not _table_exists(bind, "invites"):
        op.create_table(
            "invites",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("org_id", sa.String(32),
                      sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("role", sa.String(20), nullable=False,
                      server_default="member"),
            sa.Column("token", sa.String(64), nullable=False),
            sa.Column("status", sa.String(20), nullable=False,
                      server_default="pending"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("token"),
        )

    if not _table_exists(bind, "monitors"):
        op.create_table(
            "monitors",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("org_id", sa.String(32),
                      sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("url", sa.String(2048), nullable=False),
            sa.Column("interval_seconds", sa.Integer, nullable=False,
                      server_default="60"),
            sa.Column("failure_threshold", sa.Integer, nullable=False,
                      server_default="2"),
            sa.Column("consecutive_failures", sa.Integer, nullable=False,
                      server_default="0"),
            sa.Column("last_status", sa.String(20)),
            sa.Column("last_latency_ms", sa.Float),
            sa.Column("last_checked_at", sa.DateTime(timezone=True)),
            sa.Column("is_active", sa.Boolean, nullable=False,
                      server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_monitors_org_id", "monitors", ["org_id"])

    if not _table_exists(bind, "monitor_checks"):
        op.create_table(
            "monitor_checks",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("monitor_id", sa.String(32),
                      sa.ForeignKey("monitors.id"), nullable=False),
            sa.Column("status_code", sa.Integer),
            sa.Column("latency_ms", sa.Float),
            sa.Column("ok", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("error", sa.Text),
            sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_monitor_checks_monitor_id", "monitor_checks",
                        ["monitor_id"])

    if not _table_exists(bind, "subscriptions"):
        op.create_table(
            "subscriptions",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("org_id", sa.String(32),
                      sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("plan", sa.String(20), nullable=False,
                      server_default="free"),
            sa.Column("stripe_customer_id", sa.String(255)),
            sa.Column("stripe_subscription_id", sa.String(255)),
            sa.Column("status", sa.String(32), nullable=False,
                      server_default="inactive"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("org_id"),
        )
        op.create_index("ix_subscriptions_org_id", "subscriptions", ["org_id"])

    if not _table_exists(bind, "usage_counters"):
        op.create_table(
            "usage_counters",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("org_id", sa.String(32),
                      sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("month", sa.String(7), nullable=False),
            sa.Column("investigations_used", sa.Integer, nullable=False,
                      server_default="0"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("org_id", "month", name="uq_usage_org_month"),
        )
        op.create_index("ix_usage_counters_org_id", "usage_counters",
                        ["org_id"])

    # --- v1 tables: create if missing, else add the new nullable columns --
    if not _table_exists(bind, "incidents"):
        op.create_table(
            "incidents",
            sa.Column("id", sa.String(16), primary_key=True),
            sa.Column("org_id", sa.String(32),
                      sa.ForeignKey("organizations.id")),
            sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id")),
            sa.Column("monitor_id", sa.String(32),
                      sa.ForeignKey("monitors.id")),
            sa.Column("title", sa.String(500), nullable=False),
            sa.Column("service", sa.String(255), nullable=False),
            sa.Column("severity", sa.String(20), nullable=False,
                      server_default="medium"),
            sa.Column("status", sa.String(20), nullable=False,
                      server_default="open"),
            sa.Column("alert", sa.Text, nullable=False),
            sa.Column("scenario_key", sa.String(64)),
            sa.Column("investigation_json", sa.Text),
            sa.Column("recommendation_json", sa.Text),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_incidents_org_id", "incidents", ["org_id"])
    else:
        _add_column_if_missing(bind, "incidents",
                               sa.Column("org_id", sa.String(32)))
        _add_column_if_missing(bind, "incidents",
                               sa.Column("user_id", sa.String(32)))
        _add_column_if_missing(bind, "incidents",
                               sa.Column("monitor_id", sa.String(32)))

    if not _table_exists(bind, "audit_events"):
        op.create_table(
            "audit_events",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("incident_id", sa.String(16),
                      sa.ForeignKey("incidents.id"), nullable=False),
            sa.Column("org_id", sa.String(32),
                      sa.ForeignKey("organizations.id")),
            sa.Column("actor", sa.String(20), nullable=False),
            sa.Column("action", sa.String(128), nullable=False),
            sa.Column("detail", sa.Text, nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_audit_events_incident_id", "audit_events",
                        ["incident_id"])
    else:
        _add_column_if_missing(bind, "audit_events",
                               sa.Column("org_id", sa.String(32)))


def downgrade() -> None:
    bind = op.get_bind()
    # Drop the v2-only tables.
    for table in ("usage_counters", "subscriptions", "monitor_checks",
                  "monitors", "invites", "memberships", "organizations",
                  "users"):
        if _table_exists(bind, table):
            op.drop_table(table)
    # Drop the org columns added to the v1 tables (batch mode for SQLite).
    if _table_exists(bind, "incidents"):
        with op.batch_alter_table("incidents") as batch:
            for col in ("org_id", "user_id", "monitor_id"):
                if col in _columns(bind, "incidents"):
                    batch.drop_column(col)
    if _table_exists(bind, "audit_events"):
        with op.batch_alter_table("audit_events") as batch:
            if "org_id" in _columns(bind, "audit_events"):
                batch.drop_column("org_id")
