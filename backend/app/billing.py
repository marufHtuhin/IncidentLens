"""Plans & billing (Stripe TEST mode only).

Plans:
  free — 3 monitors, 10 investigations/month
  pro  — unlimited monitors, 100 investigations/month

Stripe is TEST MODE ONLY: live secret keys (sk_live_...) are refused, and
without STRIPE_SECRET_KEY the checkout endpoint returns 503 "Stripe not
configured" instead of crashing. Nothing here can charge real money.
"""

import logging

from fastapi import HTTPException

from . import config, db

log = logging.getLogger("incidentlens.billing")

PLANS = {
    "free": {
        "monitors": 3,
        "investigations_per_month": 10,
    },
    "pro": {
        "monitors": None,  # unlimited
        "investigations_per_month": 100,
    },
}


def get_plan(org_id: str) -> str:
    """Effective plan for an org: 'pro' only with an active subscription."""
    sub = db.get_subscription(org_id)
    if sub and sub["plan"] == "pro" and sub["status"] == "active":
        return "pro"
    return "free"


def billing_status(org_id: str) -> dict:
    plan = get_plan(org_id)
    limits = PLANS[plan]
    month = db.current_month()
    used = db.get_usage(org_id, month)
    return {
        "org_id": org_id,
        "plan": plan,
        "month": month,
        "usage": {
            "investigations_used": used,
            "investigations_limit": limits["investigations_per_month"],
            "monitors_used": db.count_monitors(org_id),
            "monitors_limit": limits["monitors"],  # null = unlimited
        },
        "limits": limits,
        "stripe_configured": bool(config.STRIPE_SECRET_KEY),
    }


def check_monitor_limit(org_id: str) -> None:
    """403 when the org is at its monitor limit."""
    plan = get_plan(org_id)
    limit = PLANS[plan]["monitors"]
    if limit is None:
        return
    if db.count_monitors(org_id) >= limit:
        raise HTTPException(
            403,
            f"monitor limit reached for the {plan} plan "
            f"({limit} monitors). Upgrade to Pro for unlimited monitors.",
        )


def check_investigation_quota(org_id: str) -> None:
    """402 when the org exhausted its monthly investigation quota."""
    plan = get_plan(org_id)
    limit = PLANS[plan]["investigations_per_month"]
    if db.get_usage(org_id) >= limit:
        raise HTTPException(
            402,
            f"monthly investigation quota reached for the {plan} plan "
            f"({limit}/month). Upgrade to Pro or wait until next month.",
        )


# --- Stripe (test mode) ------------------------------------------------------

def _stripe_client():
    """Return the stripe module configured, or raise a 503-style error.

    Refuses live keys outright — this codebase is test-mode only.
    """
    if not config.STRIPE_SECRET_KEY:
        raise HTTPException(503, "Stripe not configured")
    if config.STRIPE_SECRET_KEY.startswith("sk_live"):
        raise HTTPException(
            503, "Stripe live keys are not accepted — test mode only")
    import stripe
    stripe.api_key = config.STRIPE_SECRET_KEY
    return stripe


def create_checkout_session(org_id: str, success_url: str,
                            cancel_url: str) -> dict:
    """Create a Stripe Checkout Session (subscription, test mode)."""
    stripe = _stripe_client()
    if not config.STRIPE_PRICE_ID:
        raise HTTPException(503, "Stripe price not configured")
    session = stripe.checkout.Session.create(
        mode="subscription",
        line_items=[{"price": config.STRIPE_PRICE_ID, "quantity": 1}],
        success_url=success_url,
        cancel_url=cancel_url,
        client_reference_id=org_id,
        metadata={"org_id": org_id},
    )
    return {"checkout_url": session.url, "session_id": session.id}


def handle_webhook_event(event: dict) -> dict:
    """Apply a Stripe event to the Subscription table. Returns a summary.

    Handled: checkout.session.completed (org -> pro/active),
    customer.subscription.updated / deleted (status sync).
    Unknown event types are acknowledged and ignored.
    """
    event_type = event.get("type", "")
    data = event.get("data", {}).get("object", {})

    if event_type == "checkout.session.completed":
        org_id = (data.get("metadata") or {}).get("org_id") \
            or data.get("client_reference_id")
        if org_id:
            db.upsert_subscription(
                org_id, plan="pro", status="active",
                stripe_customer_id=data.get("customer"),
                stripe_subscription_id=data.get("subscription"),
            )
            log.info("checkout completed: org %s -> pro", org_id)
            return {"handled": True, "org_id": org_id, "plan": "pro"}
        log.warning("checkout.session.completed without org_id: %s", event.get("id"))
        return {"handled": False, "reason": "no org_id in event"}

    if event_type in ("customer.subscription.updated",
                      "customer.subscription.deleted"):
        sub_id = data.get("id")
        status = data.get("status", "canceled"
                          if event_type.endswith("deleted") else "active")
        updated = db.update_subscription_by_stripe_id(sub_id, status)
        if updated:
            log.info("subscription %s -> %s", sub_id, status)
            return {"handled": True, "subscription": sub_id, "status": status}
        log.warning("webhook for unknown subscription %s", sub_id)
        return {"handled": False, "reason": "unknown subscription"}

    return {"handled": False, "reason": f"ignored event type {event_type}"}
