"""IncidentLens — Autonomous SRE Incident Investigation & Root Cause Analysis.

v3.0.0: production SaaS. Auth (JWT), organizations, monitors, plans &
Stripe billing (test mode), background uptime checker. PostgreSQL in
production (DATABASE_URL), SQLite for local development. The agent still
investigates and RECOMMENDS only: it never applies a fix itself. Every
action requires explicit human approval, and every step is written to an
audit trail.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
PROJECT_DIR = BASE_DIR.parent
DATA_DIR = Path(os.environ.get("INCIDENTLENS_DATA_DIR", PROJECT_DIR / "data"))
DB_PATH = DATA_DIR / "incidents.db"
CHROMA_DIR = DATA_DIR / "chroma"
KB_COLLECTION = "incidentlens-kb"

OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.environ.get(
    "OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"
)
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# Confidence below this means the RCA is flagged "needs human review".
LOW_CONFIDENCE_THRESHOLD = 0.45

# --- v2 settings ------------------------------------------------------------

ENVIRONMENT = os.environ.get("ENVIRONMENT", "development").strip().lower()

SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(
    os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "1440")
)  # 24h

# Comma-separated list of allowed origins in production, e.g.
# "https://app.incidentlens.dev,https://incidentlens.vercel.app".
# In dev the localhost-regex CORS rule applies instead (see main.py).
FRONTEND_ORIGINS = os.environ.get("FRONTEND_ORIGINS", "").strip()

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "").strip()
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()
# Stripe Price ID for the Pro plan (test mode). Created in the Stripe
# dashboard (test mode) — see backend/MIGRATION.md.
STRIPE_PRICE_ID = os.environ.get("STRIPE_PRICE_ID", "").strip()

# Background monitor checker.
CHECK_INTERVAL_SECONDS = int(os.environ.get("CHECK_INTERVAL_SECONDS", "60"))
FAILURE_THRESHOLD = int(os.environ.get("FAILURE_THRESHOLD", "2"))
MONITOR_TIMEOUT_SECONDS = float(os.environ.get("MONITOR_TIMEOUT_SECONDS", "10"))
# Set to "false" to disable the background checker (e.g. in tests).
ENABLE_SCHEDULER = os.environ.get("INCIDENTLENS_ENABLE_SCHEDULER", "true").lower() != "false"


def normalize_database_url(url: str) -> str:
    """Normalize hosted-Postgres URLs to the psycopg (v3) dialect.

    Neon/Supabase/Render hand out ``postgres://`` or ``postgresql://``
    URLs; SQLAlchemy needs an explicit driver. Query params such as
    ``?sslmode=require`` are preserved untouched (TLS for hosted PG).
    """
    url = url.strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def database_url() -> str:
    """SQLAlchemy URL. DATABASE_URL wins; otherwise a SQLite file under
    DATA_DIR (local dev default). Production: hosted PostgreSQL, e.g.
    ``postgresql://user:pass@host:5432/incidentlens?sslmode=require``
    (normalized to the psycopg driver)."""
    if DATABASE_URL:
        return normalize_database_url(DATABASE_URL)
    # Re-read DATA_DIR at call time: tests repoint it per test.
    data_dir = Path(os.environ.get("INCIDENTLENS_DATA_DIR", DATA_DIR))
    return f"sqlite:///{data_dir / 'incidents.db'}"


def validate_prod_config() -> None:
    """Fail closed in production: refuse to start without a SECRET_KEY."""
    if ENVIRONMENT == "production" and not SECRET_KEY:
        raise RuntimeError(
            "Refusing to start: ENVIRONMENT=production requires SECRET_KEY "
            "to be set (see backend/.env.example)."
        )


def effective_secret_key() -> str:
    """JWT signing key. In non-prod, falls back to a dev-only placeholder
    (with a loud warning at startup); production must set SECRET_KEY."""
    if SECRET_KEY:
        return SECRET_KEY
    return "dev-only-insecure-secret-change-me"
