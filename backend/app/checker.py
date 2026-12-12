"""Background uptime checker (APScheduler).

Every CHECK_INTERVAL_SECONDS each active monitor is HTTP-GET'd (httpx,
timeout MONITOR_TIMEOUT_SECONDS). Latency/status go to MonitorCheck.
On ``failure_threshold`` consecutive failures an incident is opened
automatically (status open, scenario_key null, monitor_id set) and the
investigation loop runs on it — but NOTHING is auto-approved: the
recommendation still waits for a human.

The checker is deliberately mockable: check_monitor() takes an optional
httpx.Client, and the module-level _client_factory can be monkeypatched
in tests to return a MockTransport client. No real network in tests.
"""

import logging
import time

import httpx

from . import config, db
from .graph import run_investigation

log = logging.getLogger("incidentlens.checker")


def make_http_client() -> httpx.Client:
    # trust_env=False: sandbox/CI proxy env vars (e.g. no_proxy entries like
    # "[::1]") can make httpx raise InvalidURL before any request is made.
    # Monitors are checked directly; no proxy is wanted here.
    return httpx.Client(timeout=config.MONITOR_TIMEOUT_SECONDS,
                        follow_redirects=True, trust_env=False)


# Tests monkeypatch this to inject a MockTransport client.
_client_factory = make_http_client


def check_monitor(monitor_id: str,
                  client: httpx.Client | None = None) -> dict:
    """Check one monitor once. Returns the check record + monitor state.

    Opens an incident + runs the investigation when the failure threshold
    is reached (once per outage — an already-open monitor incident blocks
    duplicates). Auto-investigations bypass the manual quota check (the
    monitor is the product's core value) but still increment usage so the
    org sees them in /billing.
    """
    monitor = db.get_monitor(monitor_id)
    if not monitor:
        raise ValueError(f"monitor {monitor_id} not found")
    own_client = client is None
    client = client or _client_factory()
    status_code, latency_ms, ok, error = None, None, False, None
    try:
        start = time.monotonic()
        resp = client.get(monitor["url"])
        latency_ms = round((time.monotonic() - start) * 1000, 1)
        status_code = resp.status_code
        ok = 200 <= resp.status_code < 400
        if not ok:
            error = f"HTTP {resp.status_code}"
    except Exception as exc:  # timeout, DNS, connection refused, ...
        latency_ms = round((time.monotonic() - start) * 1000, 1)
        error = f"{type(exc).__name__}: {exc}"
    finally:
        if own_client:
            client.close()

    state = db.record_monitor_check(monitor_id, status_code, latency_ms,
                                    ok, error)
    check = db.list_monitor_checks(monitor_id, limit=1)[0]
    log.info("monitor %s (%s): %s latency=%sms failures=%d",
             monitor["name"], monitor["url"],
             "UP" if ok else "DOWN", latency_ms,
             state["consecutive_failures"])

    incident = None
    if (not ok
            and state["consecutive_failures"] >= monitor["failure_threshold"]):
        if not db.get_open_incident_for_monitor(monitor_id):
            incident = _open_incident_for_monitor(monitor, state, error)
    return {"check": check, "monitor": state, "incident": incident}


def _open_incident_for_monitor(monitor: dict, state: dict,
                               error: str | None) -> dict:
    """Open an incident for a down monitor and investigate it."""
    alert = (f"ALERT: {monitor['name']} ({monitor['url']}) is down: "
             f"{error or 'no response'} "
             f"({state['consecutive_failures']} consecutive failed checks).")
    inc = db.create_incident(
        title=f"{monitor['name']} is down",
        service=monitor["name"],
        severity="high",
        alert=alert,
        org_id=monitor["org_id"],
        monitor_id=monitor["id"],
    )
    log.warning("auto-incident %s opened for monitor %s",
                inc["id"], monitor["id"])
    db.increment_usage(monitor["org_id"])
    try:
        inc = run_investigation(inc)
    except Exception:
        log.exception("auto-investigation failed for %s", inc["id"])
    return inc


def run_monitor_checks(client: httpx.Client | None = None) -> list[dict]:
    """One pass over all active monitors (the scheduler job body)."""
    results = []
    for monitor in db.list_active_monitors():
        try:
            results.append(check_monitor(monitor["id"], client=client))
        except Exception:
            log.exception("check failed for monitor %s", monitor["id"])
    return results


# --- Scheduler ----------------------------------------------------------------

_scheduler = None


def start_scheduler() -> None:
    """Start the APScheduler interval job (called from lifespan)."""
    global _scheduler
    if _scheduler is not None:
        return
    from apscheduler.schedulers.background import BackgroundScheduler
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(run_monitor_checks, "interval",
                       seconds=config.CHECK_INTERVAL_SECONDS,
                       id="monitor-checks", replace_existing=True)
    _scheduler.start()
    log.info("monitor checker started: every %ss",
             config.CHECK_INTERVAL_SECONDS)


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
