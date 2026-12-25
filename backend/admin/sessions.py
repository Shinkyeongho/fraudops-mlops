"""Administrator login. The browser keeps a random token; the server keeps only its hash."""

from hashlib import pbkdf2_hmac, sha256
from secrets import compare_digest, token_bytes, token_urlsafe
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request

COOKIE_NAME = "fraudops_admin_session"
SESSION_SECONDS = 3600
LOGIN_WINDOW_SECONDS = 60
LOGIN_ATTEMPTS = 8
MAX_SESSIONS = 64


class MemoryAdminState:
    """Administrator state for the single-process team test API."""

    def __init__(self):
        self.lock = Lock()
        self.sessions: dict[bytes, float] = {}
        self.attempts: list[float] = []

    def record_attempt(self):
        with self.lock:
            now = monotonic()
            self.attempts = [attempt for attempt in self.attempts if now - attempt < LOGIN_WINDOW_SECONDS]
            if len(self.attempts) >= LOGIN_ATTEMPTS:
                return False
            self.attempts.append(now)
            return True

    def contains(self, digest):
        with self.lock:
            if self.sessions.get(digest, 0) > monotonic():
                return True
            self.sessions.pop(digest, None)
            return False

    def create(self, digest, prior):
        with self.lock:
            now = monotonic()
            self.sessions = {key: expires for key, expires in self.sessions.items() if expires > now}
            self.sessions.pop(prior, None)
            if len(self.sessions) >= MAX_SESSIONS:
                self.sessions.pop(next(iter(self.sessions)))
            self.sessions[digest] = now + SESSION_SECONDS

    def revoke(self, digest):
        with self.lock:
            self.sessions.pop(digest, None)


class AdminSessions:
    def __init__(self, username: str, password: str, *, origins: set[str], secure_cookie: bool, state=None):
        self.username = username
        self.salt = token_bytes(16)
        self.password_hash = self.hash_password(password)
        self.origins = frozenset(origins)
        self.secure_cookie = secure_cookie
        self.state = state if state is not None else MemoryAdminState()

    def hash_password(self, password: str) -> bytes:
        return pbkdf2_hmac("sha256", password.encode(), self.salt, 600_000)

    def verify_origin(self, request: Request) -> None:
        origin = request.headers.get("origin")
        if origin is not None and origin not in self.origins:
            raise HTTPException(403, "Untrusted request origin")
        if origin is None and request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "Untrusted request origin")

    def require_session(self, request: Request) -> dict[str, str]:
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            self.verify_origin(request)
        if not self.state.contains(cookie_digest(request)):
            raise HTTPException(401, "Admin session required")
        return {"username": self.username}

    def login(self, username: str, password: str, request: Request) -> str:
        """Check the password and return the token of a new session. It replaces the session of this browser."""
        self.verify_origin(request)
        if not self.state.record_attempt():
            raise HTTPException(429, "Too many login attempts", headers={"Retry-After": str(LOGIN_WINDOW_SECONDS)})
        # Check both, so that the time taken does not tell which one is wrong.
        valid_user = compare_digest(username.encode(), self.username.encode())
        valid_password = compare_digest(self.hash_password(password), self.password_hash)
        if not (valid_user and valid_password):
            raise HTTPException(401, "Invalid username or password")
        token = token_urlsafe(32)
        self.state.create(token_digest(token), cookie_digest(request))
        return token

    def logout(self, request: Request) -> None:
        self.verify_origin(request)
        self.state.revoke(cookie_digest(request))


def token_digest(token: str) -> bytes:
    return sha256(token.encode()).digest()


def cookie_digest(request: Request) -> bytes:
    return token_digest(request.cookies.get(COOKIE_NAME, ""))
