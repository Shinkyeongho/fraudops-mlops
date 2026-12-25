"""Who may call a route. Each function returns a FastAPI dependency."""

import os
import secrets
from typing import Annotated

from fastapi import Header, HTTPException, Request


def require_key(variable):
    """Systems send X-API-Key. The expected key is read from the environment on every request."""
    def check(x_api_key: Annotated[str | None, Header()] = None):
        expected = os.getenv(variable)
        if not expected:
            raise HTTPException(503, "Integration key is not configured")
        if x_api_key is None or not secrets.compare_digest(x_api_key.encode(), expected.encode()):
            raise HTTPException(401, "Invalid integration key")
    return check


def require_admin(admin_sessions):
    """Administrators sign in. Without administrator sessions an integration key opens the read-only screens."""
    return admin_sessions.require_session if admin_sessions is not None else require_key("FRAUDOPS_ADMIN_KEY")


def require_named_admin(admin_sessions):
    """Only a signed-in administrator, because the change records who made it."""
    def check(request: Request):
        if admin_sessions is None:
            raise HTTPException(401, "Admin session required")
        return admin_sessions.require_session(request)
    return check


def customer_account(method, only=None, label=None):
    """The account of the customer. With `only`, the route answers 404 unless that method is selected."""
    def account(authorization: Annotated[str | None, Header()] = None):
        if only is not None and method.name != only:
            raise HTTPException(404, f"{label} authentication is disabled")
        return method.account(authorization)
    return account
