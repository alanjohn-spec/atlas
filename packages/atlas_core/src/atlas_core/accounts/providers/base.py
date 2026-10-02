# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""AuthProvider interface. Google is one implementation; Microsoft, magic links or SAML
plug in beside it without touching the sign-in service."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, EmailStr


class IdentityClaims(BaseModel):
    """The only identity data ATLAS keeps (Part 3: sub, email, name, avatar)."""

    model_config = ConfigDict(frozen=True)

    provider: str
    subject: str
    email: EmailStr
    name: str = ""
    avatar_url: str | None = None


class AuthorizationRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str
    state: str
    code_verifier: str
    nonce: str


class AuthProvider(Protocol):
    name: str

    def authorization_request(self, redirect_uri: str) -> AuthorizationRequest: ...

    async def complete(
        self, *, code: str, code_verifier: str, nonce: str, redirect_uri: str
    ) -> IdentityClaims: ...
