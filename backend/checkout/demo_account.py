"""The single demo customer that a bearer token stands for."""

import secrets
from dataclasses import dataclass

from fastapi import HTTPException


@dataclass(frozen=True)
class DemoAccount:
    account_id: str
    token: bytes

    @classmethod
    def with_token(cls, account_id, token, setting):
        if len(token) < 32 or any(char.isspace() for char in token):
            raise ValueError(f"Set a randomly generated {setting}")
        return cls(account_id, token.encode())

    def require(self, authorization):
        """Return the account of an Authorization header, or answer 401."""
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.casefold() != "bearer" or not secrets.compare_digest(token.encode(), self.token):
            raise HTTPException(401, "Demo account authentication required")
        return self.account_id
