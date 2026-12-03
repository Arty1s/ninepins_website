import hashlib
import hmac
import time
from typing import Any

from fastapi import HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from backend.app.config import get_settings
from backend.app.storage import read_club_data

ADMIN_SESSION_COOKIE = "kkhc_admin_session"
USER_SESSION_COOKIE = "kkhc_user_session"

# Local-dev only credentials. Active only when DEMO_LOGIN_ENABLED=true.
DEMO_MEMBER_PASSWORDS = {"clen123", "michaela123"}
DEMO_MEMBER_EMAILS = {"clen@kkhlohovec.sk", "michaela@kkhlohovec.sk"}

SESSION_MAX_AGE_SECONDS = 60 * 60 * 8

# Login brute-force protection: max attempts per (IP, e-mail) in a window.
LOGIN_ATTEMPT_LIMIT = 10
LOGIN_ATTEMPT_WINDOW_SECONDS = 600
_login_attempts: dict[str, list[float]] = {}


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().session_secret, salt="kkhc-fastapi-session")


def create_session(email: str, role: str, name: str | None = None) -> str:
    payload: dict[str, Any] = {"email": email.lower(), "role": role}
    if name:
        payload["name"] = name
    return _serializer().dumps(payload)


def read_session_token(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    try:
        payload = _serializer().loads(token, max_age=SESSION_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    return payload if isinstance(payload, dict) else None


def read_request_session(request: Request) -> dict[str, Any] | None:
    admin = read_session_token(request.cookies.get(ADMIN_SESSION_COOKIE))
    user = read_session_token(request.cookies.get(USER_SESSION_COOKIE))
    if admin or user:
        return admin or user
    # Frontend (Next.js) session, e.g. after Google login. Verified with the
    # shared USER_SESSION_SECRET; always treated as member, never as admin.
    return read_frontend_session_token(request.cookies.get(USER_SESSION_COOKIE))


def read_frontend_session_token(token: str | None) -> dict[str, Any] | None:
    """Verify a Next.js user session (base64url(payload).base64url(HMAC)).

    Lets Google-logged-in members act on their own data (e.g. cancel their
    own tournament registration) without sharing the admin session secret.
    Returns None when USER_SESSION_SECRET is not configured.
    """
    import base64
    import json

    secret = get_settings().user_session_secret
    if not token or not secret:
        return None
    try:
        payload_b64, signature = token.split(".")
        expected = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
        provided = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        if not hmac.compare_digest(provided, expected):
            return None
        payload = json.loads(base64.urlsafe_b64decode(payload_b64 + "=" * (-len(payload_b64) % 4)))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("role") not in ("member", "admin"):
        return None
    if not payload.get("email") or float(payload.get("exp") or 0) < time.time() * 1000:
        return None
    return {
        "email": str(payload["email"]).lower(),
        "role": "member",
        "name": payload.get("name"),
        "provider": "frontend",
    }


def require_admin(request: Request) -> dict[str, Any]:
    session = read_session_token(request.cookies.get(ADMIN_SESSION_COOKIE))
    if not session or session.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    return session


def set_session_cookie(response: Response, email: str, role: str, name: str | None = None) -> None:
    settings = get_settings()
    cookie_name = ADMIN_SESSION_COOKIE if role == "admin" else USER_SESSION_COOKIE
    response.set_cookie(
        key=cookie_name,
        value=create_session(email, role, name),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=60 * 60 * 8,
        path="/",
    )


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(ADMIN_SESSION_COOKIE, path="/")
    response.delete_cookie(USER_SESSION_COOKIE, path="/")


def authenticate(email: str, password: str) -> dict[str, str] | None:
    settings = get_settings()
    normalized = email.strip().lower()

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        settings.admin_password_salt.encode("utf-8"),
        100_000,
        dklen=32,
    ).hex()
    if normalized == settings.admin_email.lower() and hmac.compare_digest(password_hash, settings.admin_password_hash):
        return {"email": settings.admin_email.lower(), "role": "admin", "name": "Admin"}

    if settings.demo_login_enabled and normalized in DEMO_MEMBER_EMAILS and password in DEMO_MEMBER_PASSWORDS:
        member_email = "michaela@kkhlohovec.sk" if normalized == "clen@kkhlohovec.sk" else normalized
        member = next((item for item in read_club_data().members if item.email.lower() == member_email), None)
        return {"email": member_email, "role": "member", "name": member.name if member else "Michaela Vavrová"}

    return None


def _login_attempt_key(client_ip: str, email: str) -> str:
    return f"{client_ip}|{email.strip().lower()}"


def is_login_blocked(client_ip: str, email: str) -> bool:
    now = time.monotonic()
    attempts = [ts for ts in _login_attempts.get(_login_attempt_key(client_ip, email), []) if now - ts < LOGIN_ATTEMPT_WINDOW_SECONDS]
    _login_attempts[_login_attempt_key(client_ip, email)] = attempts
    return len(attempts) >= LOGIN_ATTEMPT_LIMIT


def record_login_attempt(client_ip: str, email: str, success: bool) -> None:
    key = _login_attempt_key(client_ip, email)
    if success:
        _login_attempts.pop(key, None)
        return
    _login_attempts.setdefault(key, []).append(time.monotonic())
