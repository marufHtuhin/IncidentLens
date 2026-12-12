"""Alembic env: reads the DB URL from DATABASE_URL (or the default SQLite
path via app.config) and runs migrations against app.models metadata."""

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# backend/ on sys.path so `app.*` imports work when alembic runs from backend/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config  # noqa: E402
from app.models import Base  # noqa: E402

config_file = context.config.config_file_name
if config_file:
    fileConfig(config_file)

target_metadata = Base.metadata


def get_url() -> str:
    url = config.database_url()
    # SQLite needs its parent folder to exist (the data/ dir is gitignored
    # and not shipped in the zip, so create it here before connecting).
    if url.startswith("sqlite:///"):
        Path(url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)
    return url


def run_migrations_online() -> None:
    cfg = context.config.get_section(context.config.config_ini_section, {})
    cfg["sqlalchemy.url"] = get_url()
    connectable = engine_from_config(
        cfg, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection,
                          target_metadata=target_metadata,
                          compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


# Offline mode (generating SQL) is not used; keep the standard hook.
def run_migrations_offline() -> None:
    context.configure(url=get_url(), target_metadata=target_metadata,
                      literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
