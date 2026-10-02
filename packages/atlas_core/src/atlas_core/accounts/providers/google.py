# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Google OpenID Connect: authorization code + PKCE (S256) + nonce.

The ID token is fully validated: RS256 signature against Google's JWKS, iss, aud,
exp, iat, nonce and email_verified. HTTP goes through an injected httpx client so
tests never touch the network.
"""

from __future__ import annotations

import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from jwt import PyJWK

from atlas_core.accounts.providers.base import AuthorizationRequest, IdentityClaims
from atlas_core.accounts.tokens import pkce_challenge
from atlas_core.errors import NotAuthenticatedError

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - endpoint URL, not a secret
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
JWKS_TTL_SECONDS = 3600


class GoogleProvider:
    name = "google"

    def __init__(self, client_id: str, client_secret: str, http: httpx.AsyncClient) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._http = http
        self._jwks: dict[str, PyJWK] = {}
        self._jwks_fetched_at = 0.0

    def authorization_request(self, redirect_uri: str) -> AuthorizationRequest:
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        nonce = secrets.token_urlsafe(32)
        query = urlencode(
            {
                "client_id": self._client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": "openid email profile",
                "state": state,
                "nonce": nonce,
                "code_challenge": pkce_challenge(verifier),
                "code_challenge_method": "S256",
                "prompt": "select_account",
            }
        )
        return AuthorizationRequest(
            url=f"{AUTHORIZE_URL}?{query}", state=state, code_verifier=verifier, nonce=nonce
        )

    async def complete(
        self, *, code: str, code_verifier: str, nonce: str, redirect_uri: str
    ) -> IdentityClaims:
        response = await self._http.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": code_verifier,
            },
            timeout=10.0,
        )
        if response.status_code != 200:
            raise NotAuthenticatedError("Google did not accept the sign-in. Please try again.")
        id_token = response.json().get("id_token")
        if not isinstance(id_token, str):
            raise NotAuthenticatedError("Google returned no identity token.")
        return await self.validate_id_token(id_token, nonce=nonce)

    async def validate_id_token(self, id_token: str, *, nonce: str) -> IdentityClaims:
        try:
            kid = jwt.get_unverified_header(id_token).get("kid")
            key = await self._key(str(kid))
            claims: dict[str, Any] = jwt.decode(
                id_token,
                key=key,
                algorithms=["RS256"],
                audience=self._client_id,
                issuer=ISSUERS,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as exc:
            raise NotAuthenticatedError("The sign-in token could not be verified.") from exc
        if claims.get("nonce") != nonce:
            raise NotAuthenticatedError("The sign-in token does not match this sign-in attempt.")
        if claims.get("email_verified") is not True:
            raise NotAuthenticatedError("Your Google email address is not verified.")
        return IdentityClaims(
            provider=self.name,
            subject=str(claims["sub"]),
            email=str(claims["email"]),
            name=str(claims.get("name", "")),
            avatar_url=claims.get("picture"),
        )

    async def _key(self, kid: str) -> PyJWK:
        stale = time.monotonic() - self._jwks_fetched_at > JWKS_TTL_SECONDS
        if stale or kid not in self._jwks:
            response = await self._http.get(JWKS_URL, timeout=10.0)
            response.raise_for_status()
            self._jwks = {
                str(k["kid"]): PyJWK(k) for k in response.json().get("keys", []) if "kid" in k
            }
            self._jwks_fetched_at = time.monotonic()
        if kid not in self._jwks:
            raise NotAuthenticatedError("The sign-in token was signed with an unknown key.")
        return self._jwks[kid]
