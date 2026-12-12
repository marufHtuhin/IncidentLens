"""LangGraph investigation loop.

Nodes:  build_timeline -> retrieve_context -> generate_hypotheses
         -> validate_hypotheses -> rank_rca -> recommend  -> END

Every node appends to the audit trail. The loop only ever RECOMMENDS:
no node applies a fix, and the recommendation stays in
``awaiting_approval`` until a human calls /approve or /reject.
"""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import analysis, config, db
from .llm import LLMClient, template_summary
from .retrieval import retrieve
from .seed_data import SCENARIOS


class InvestigationState(TypedDict, total=False):
    incident_id: str
    org_id: str | None
    service: str
    alert: str
    scenario_key: str | None
    timeline: list[dict]
    citations: list[dict]
    hypotheses: list[dict]
    rca: dict | None
    recommendation: dict | None
    llm_mode: str
    audit: list[str]


def _audit(state: InvestigationState, action: str, detail: str) -> None:
    db.log_audit(state["incident_id"], "agent", action, detail)
    state.setdefault("audit", []).append(action)


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

def build_timeline(state: InvestigationState) -> InvestigationState:
    """Assemble the incident timeline from available telemetry.

    In a real deployment this node would query the logging/metrics/tracing
    APIs for the alert window. Seeded scenarios (dev only) load their
    synthetic events; monitor/manual incidents use real check history.
    """
    scenario = SCENARIOS.get(state.get("scenario_key") or "")
    events = sorted(scenario["events"], key=lambda e: e["t"]) if scenario else [
        {"t": 0, "type": "alert", "source": "alertmanager",
         "message": state["alert"]}
    ]
    state["timeline"] = events
    _audit(state, "timeline.built",
           f"Timeline built: {len(events)} events for {state['service']}")
    return state


def retrieve_context(state: InvestigationState) -> InvestigationState:
    """Retrieve relevant runbooks/postmortems from the Chroma KB.

    Scoped to the incident's org (shared seed docs + that org's docs).
    """
    query = f"{state['service']} {state['alert']}"
    citations = retrieve(query, n_results=4, org_id=state.get("org_id"))
    state["citations"] = citations
    _audit(state, "kb.retrieved",
           f"Retrieved {len(citations)} KB chunks: "
           + ", ".join(c["doc_id"] for c in citations))
    return state


def generate_hypotheses(state: InvestigationState) -> InvestigationState:
    """Generate candidate root causes from timeline + KB context."""
    state["hypotheses"] = analysis.generate_hypotheses(
        state["timeline"], state["citations"]
    )
    top = state["hypotheses"][0] if state["hypotheses"] else None
    _audit(state, "hypotheses.generated",
           f"{len(state['hypotheses'])} hypotheses; top: "
           f"{top['id']} @ {top['confidence']:.0%}" if top else "none")
    return state


def validate_hypotheses(state: InvestigationState) -> InvestigationState:
    """Re-check each hypothesis: validation queries against timeline facts.

    The deterministic engine already scores explicit checks; this node
    records the validation outcome per hypothesis and drops any hypothesis
    with zero supporting evidence so the operator only sees grounded ones.
    """
    validated = []
    for h in state["hypotheses"]:
        h["validated"] = len(h["checks_passed"]) > 0
        h["evidence_count"] = len(h["evidence"])
        if h["validated"]:
            validated.append(h)
    total = len(state["hypotheses"])
    state["hypotheses"] = validated
    _audit(state, "hypotheses.validated",
           f"{len(validated)}/{total} hypotheses retained after validation")
    return state


def rank_rca(state: InvestigationState) -> InvestigationState:
    """Pick the top hypothesis as the RCA, with a low-confidence flag."""
    top = state["hypotheses"][0] if state["hypotheses"] else None
    if top is None:
        state["rca"] = {
            "hypothesis_id": None,
            "title": "Inconclusive — no hypothesis had supporting evidence",
            "confidence": 0.0,
            "needs_human_review": True,
            "summary": "The agent could not ground any hypothesis in the "
                       "available timeline. Human investigation required.",
            "citations": [],
        }
    else:
        llm = LLMClient()
        state["llm_mode"] = llm.mode
        summary = template_summary(top["id"], top, state["service"])
        polished = llm.polish(
            f"Write a 2-sentence SRE root-cause summary for this finding, "
            f"keeping every fact: {summary}",
            system="You are a senior SRE writing a root-cause summary. "
                   "Do not invent facts, numbers or timestamps.",
        )
        state["rca"] = {
            "hypothesis_id": top["id"],
            "title": top["title"],
            "confidence": top["confidence"],
            "needs_human_review": top["confidence"] < config.LOW_CONFIDENCE_THRESHOLD,
            "summary": polished or summary,
            "citations": top["citations"],
            "evidence": top["evidence"],
        }
    _audit(state, "rca.ranked",
           f"RCA: {state['rca']['hypothesis_id']} @ "
           f"{state['rca']['confidence']:.0%} "
           f"(human review: {state['rca']['needs_human_review']})")
    return state


def recommend(state: InvestigationState) -> InvestigationState:
    """Produce the recommended action — a PROPOSAL, never executed."""
    top = state["hypotheses"][0] if state["hypotheses"] else None
    if top is None:
        state["recommendation"] = {
            "type": "human-review",
            "title": "Escalate to a human SRE",
            "detail": "No grounded hypothesis. A human should investigate manually.",
            "risk": "Unknown — no automated action is safe to propose.",
            "status": "awaiting_approval",
            "approved_by": None,
        }
    else:
        action = dict(top["action"])
        action["status"] = "awaiting_approval"
        action["approved_by"] = None
        state["recommendation"] = action
    _audit(state, "recommendation.proposed",
           f"Proposed '{state['recommendation']['type']}' — "
           f"awaiting human approval (NOT applied)")
    return state


# ---------------------------------------------------------------------------
# Graph assembly + runner
# ---------------------------------------------------------------------------

def build_graph():
    graph = StateGraph(InvestigationState)
    graph.add_node("build_timeline", build_timeline)
    graph.add_node("retrieve_context", retrieve_context)
    graph.add_node("generate_hypotheses", generate_hypotheses)
    graph.add_node("validate_hypotheses", validate_hypotheses)
    graph.add_node("rank_rca", rank_rca)
    graph.add_node("recommend", recommend)
    graph.add_edge(START, "build_timeline")
    graph.add_edge("build_timeline", "retrieve_context")
    graph.add_edge("retrieve_context", "generate_hypotheses")
    graph.add_edge("generate_hypotheses", "validate_hypotheses")
    graph.add_edge("validate_hypotheses", "rank_rca")
    graph.add_edge("rank_rca", "recommend")
    graph.add_edge("recommend", END)
    return graph.compile()


def run_investigation(incident: dict) -> dict:
    """Run the full loop for an incident and persist the result."""
    db.init_db()
    db.log_audit(incident["id"], "agent", "investigation.started",
                 f"Investigating {incident['service']}: {incident['title']}")
    db.update_incident(incident["id"], status="investigating")
    initial: InvestigationState = {
        "incident_id": incident["id"],
        "org_id": incident.get("org_id"),
        "service": incident["service"],
        "alert": incident["alert"],
        "scenario_key": incident.get("scenario_key"),
        "llm_mode": "template" if not config.OPENROUTER_API_KEY else "openrouter",
        "audit": [],
    }
    result = build_graph().invoke(initial)
    investigation = {
        "timeline": result["timeline"],
        "hypotheses": result["hypotheses"],
        "rca": result["rca"],
        "citations": result["citations"],
        "llm_mode": result.get("llm_mode", "template"),
        # True only for seeded scenarios (synthetic telemetry, dev only);
        # monitor/manual incidents are real.
        "simulated_data": bool(incident.get("scenario_key")),
    }
    db.update_incident(
        incident["id"],
        status="investigated",
        investigation_json=_json(investigation),
        recommendation_json=_json(result["recommendation"]),
    )
    db.log_audit(incident["id"], "agent", "investigation.completed",
                 f"RCA {result['rca']['hypothesis_id']} @ "
                 f"{result['rca']['confidence']:.0%}; recommendation awaiting approval")
    return db.get_incident(incident["id"])


def _json(obj) -> str:
    import json
    return json.dumps(obj)
