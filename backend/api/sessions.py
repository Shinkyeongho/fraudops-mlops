from typing import Annotated

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, SecretStr

from backend.admin.sessions import COOKIE_NAME, SESSION_SECONDS


class AdminLogin(BaseModel):
    username: Annotated[str, Field(max_length=64)]
    password: Annotated[SecretStr, Field(max_length=128)]


def session_routes(admin_sessions):
    router = APIRouter(prefix="/admin")
    cookie = {"httponly": True, "secure": admin_sessions.secure_cookie, "samesite": "strict"}

    @router.post("/login")
    def login(credentials: AdminLogin, request: Request, response: Response):
        token = admin_sessions.login(credentials.username, credentials.password.get_secret_value(), request)
        response.set_cookie(COOKIE_NAME, token, max_age=SESSION_SECONDS, **cookie)
        return {"username": admin_sessions.username}

    @router.get("/me")
    def me(request: Request):
        return admin_sessions.require_session(request)

    @router.post("/logout", status_code=204)
    def logout(request: Request, response: Response):
        admin_sessions.logout(request)
        response.delete_cookie(COOKIE_NAME, **cookie)

    return router


def prevent_admin_caching(app):
    @app.middleware("http")
    async def add_no_store(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/admin/"):
            response.headers["Cache-Control"] = "no-store"
        return response
