"""Auth: JWT (HS256) + bcrypt passwords + per-IP login rate limiting.

Token claims: {"sub": user_id, "org_id": active_org_id, "exp": ...}.
The active org travels in the JWT claim — POST /orgs/{id}/switch issues a
new token scoped to that org. Every protected endpoint resolves the org
from the token and verifies the user is still a member.
"""

import logging
import time
from collections import defaultdict

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from . import config, db

log = logging.getLogger("incidentlens.auth")

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
_bearer = HTTPBearer(auto_error=False)

# --- Passwords ---------------------------------------------------------------

def hash_password(password: str) -> str:
    return _pwd.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _pwd.verify(password, password_hash)
    except Exception:
        return False


# --- Tokens ------------------------------------------------------------------

def create_access_token(user_id: str, org_id: str) -> str:
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "org_id": org_id,
        "iat": now,
        "exp": now + timedelta(minutes=config.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, config.effective_secret_key(),
                      algorithm=config.JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, config.effective_secret_key(),
                          algorithms=[config.JWT_ALGORITHM])
    except JWTError as exc:
        raise HTTPException(401, "invalid or expired token") from exc


# --- Rate limiting (in-memory, per IP) ---------------------------------------
# 5 login/register attempts per minute per IP. Simple and testable; swap for
# slowapi/Redis if the app ever runs multi-process.

LOGIN_LIMIT = 5
LOGIN_WINDOW_SECONDS = 60

_attempts: dict[str, list[float]] = defaultdict(list)


def _client_ip(request: Request) -> str:
    if request.client:
        return request.client.host
    return "unknown"


def check_auth_rate_limit(request: Request) -> None:
    ip = _client_ip(request)
    now = time.monotonic()
    window_start = now - LOGIN_WINDOW_SECONDS
    recent = [t for t in _attempts[ip] if t > window_start]
    if len(recent) >= LOGIN_LIMIT:
        raise HTTPException(
            429, "too many login attempts — try again in a minute")
    recent.append(now)
    _attempts[ip] = recent


def reset_rate_limits() -> None:
    """Test helper: clear all recorded attempts."""
    _attempts.clear()


# --- Dependencies ------------------------------------------------------------

async def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    """Resolve the JWT bearer token to a user dict. 401 without a token."""
    if creds is None or not creds.credentials:
        raise HTTPException(401, "missing bearer token — log in first")
    payload = decode_token(creds.credentials)
    user = db.get_user(payload.get("sub", ""))
    if not user:
        raise HTTPException(401, "user not found")
    request.state.user_id = user["id"]
    request.state.token_org_id = payload.get("org_id")
    return user


async def get_org_context(
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict:
    """Resolve (user, active org) from the token's org_id claim and verify
    the user is still a member of that org. 403 if not."""
    org_id = getattr(request.state, "token_org_id", None)
    if not org_id:
        raise HTTPException(401, "token has no active org — switch orgs first")
    org = db.get_org(org_id)
    membership = db.get_membership(user["id"], org_id)
    if not org or not membership:
        raise HTTPException(403, "not a member of the active organization")
    return {"user": user, "org": org, "role": membership["role"]}
