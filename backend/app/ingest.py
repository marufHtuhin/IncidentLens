"""Ingestion pipeline: seed the KB (Chroma) and the demo incidents (SQLite).

Usage:
    python -m app.ingest            # build KB + seed 3 demo incidents
    python -m app.ingest --kb-only  # rebuild the Chroma KB only
"""

import argparse

from . import db
from .retrieval import build_kb
from .seed_data import DEMO_INCIDENTS


def seed_all(reset: bool = True, org_id: str | None = None) -> dict:
    """Seed the KB (shared across orgs) and the 3 demo incidents.

    When org_id is given, demo incidents are created in THAT org only
    (deduped by scenario_key within the org) and the DB is never reset —
    /seed must not wipe other orgs' data. reset=True (CLI/local use) drops
    and recreates every table.
    """
    if reset:
        db.reset_db()
    db.init_db()
    kb = build_kb()
    created = []
    existing = db.list_incidents(org_id=org_id) if org_id else db.list_incidents()
    for demo in DEMO_INCIDENTS:
        match = [
            i for i in existing
            if i.get("scenario_key") == demo["scenario_key"]
        ]
        if match:
            created.append(match[0]["id"])
            continue
        inc = db.create_incident(
            title=demo["title"], service=demo["service"],
            severity=demo["severity"], alert=demo["alert"],
            scenario_key=demo["scenario_key"], org_id=org_id,
        )
        created.append(inc["id"])
    return {"kb": kb, "incidents": created}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kb-only", action="store_true")
    args = parser.parse_args()
    if args.kb_only:
        print(build_kb())
    else:
        result = seed_all()
        print(f"KB: {result['kb']['documents']} docs, "
              f"{result['kb']['chunks']} chunks")
        print(f"Demo incidents: {result['incidents']}")
