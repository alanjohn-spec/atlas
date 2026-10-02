# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Google ID-token validation, offline: a locally generated RSA key stands in for Google's."""

from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from atlas_core.accounts.providers.google import JWKS_URL, TOKEN_URL, GoogleProvider
from atlas_core.accounts.tokens import pkce_challenge
from atlas_core.errors import NotAuthenticatedError

CLIENT_ID = "client-123.apps.googleusercontent.com"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwks() -> dict[str, Any]:
    public = json.loads(RSAAlgorithm.to_jwk(KEY.public_key()))
    public.update(kid="k1", alg="RS256", use="sig")
    return {"keys": [public]}


def id_token(*, key: Any = KEY, kid: str = "k1", **overrides: Any) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": "1098",
        "email": "alan@example.com",
        "email_verified": True,
        "name": "Alan John",
        "picture": "https://example.com/a.png",
        "nonce": "n-1",
        "iat": now,
        "exp": now + 600,
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


def provider(token_response: dict[str, Any] | None = None) -> GoogleProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == JWKS_URL:
            return httpx.Response(200, json=jwks())
        if str(request.url) == TOKEN_URL:
            return httpx.Response(200, json=token_response or {"id_token": id_token()})
        return httpx.Response(404)

    return GoogleProvider(
        CLIENT_ID, "secret", httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


async def test_valid_token_yields_only_the_claims_we_keep() -> None:
    claims = await provider().validate_id_token(id_token(), nonce="n-1")
    assert claims.model_dump() == {
        "provider": "google",
        "subject": "1098",
        "email": "alan@example.com",
        "name": "Alan John",
        "avatar_url": "https://example.com/a.png",
    }


@pytest.mark.parametrize(
    ("overrides", "nonce"),
    [
        ({"aud": "someone-else"}, "n-1"),
        ({"iss": "https://evil.example"}, "n-1"),
        ({"exp": int(time.time()) - 10}, "n-1"),
        ({"email_verified": False}, "n-1"),
        ({"email_verified": None}, "n-1"),
        ({}, "different-nonce"),
        ({"sub": None}, "n-1"),
    ],
)
async def test_invalid_claims_are_rejected(overrides: dict[str, Any], nonce: str) -> None:
    with pytest.raises(NotAuthenticatedError):
        await provider().validate_id_token(id_token(**overrides), nonce=nonce)


async def test_wrong_signature_and_unknown_key_are_rejected() -> None:
    with pytest.raises(NotAuthenticatedError):
        await provider().validate_id_token(id_token(key=OTHER_KEY), nonce="n-1")
    with pytest.raises(NotAuthenticatedError):
        await provider().validate_id_token(id_token(kid="nope"), nonce="n-1")


async def test_authorization_request_uses_pkce_s256_and_nonce() -> None:
    req = provider().authorization_request("http://localhost:3100/api/v1/auth/google/callback")
    q = {k: v[0] for k, v in parse_qs(urlparse(req.url).query).items()}
    assert q["code_challenge"] == pkce_challenge(req.code_verifier)
    assert q["code_challenge_method"] == "S256"
    assert q["state"] == req.state
    assert q["nonce"] == req.nonce
    assert q["scope"] == "openid email profile"
    assert q["client_id"] == CLIENT_ID


async def test_complete_exchanges_code_and_validates() -> None:
    claims = await provider().complete(
        code="c", code_verifier="v", nonce="n-1", redirect_uri="http://x/cb"
    )
    assert claims.subject == "1098"
    with pytest.raises(NotAuthenticatedError):
        await provider({"error": "invalid_grant"}).complete(
            code="c", code_verifier="v", nonce="n-1", redirect_uri="http://x/cb"
        )
