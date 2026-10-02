# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
from __future__ import annotations

from atlas_api.routers.auth import safe_next
from atlas_core.accounts.allowlist import is_allowlisted
from atlas_core.accounts.signin import default_org_name
from atlas_core.accounts.tokens import (
    csrf_token,
    csrf_valid,
    hash_token,
    new_api_key,
    pkce_challenge,
)


def test_pkce_matches_rfc7636_appendix_b() -> None:
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert pkce_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_csrf_is_bound_to_the_session() -> None:
    good = csrf_token("secret", "session-a")
    assert csrf_valid("secret", "session-a", good)
    assert not csrf_valid("secret", "session-b", good)
    assert not csrf_valid("other", "session-a", good)
    assert not csrf_valid("secret", "session-a", None)


def test_api_keys_are_prefixed_and_hash_stably() -> None:
    key, prefix = new_api_key()
    assert key.startswith(prefix + "_")
    assert prefix.startswith("atlas_")
    assert hash_token(key) == hash_token(key)
    assert len(hash_token(key)) == 32


def test_allowlist_matches_emails_and_domains_case_insensitively() -> None:
    entries = frozenset({"alan@x.com", "@corp.com"})
    assert is_allowlisted("Alan@X.com", entries)
    assert is_allowlisted("someone@corp.com", entries)
    assert not is_allowlisted("someone@corp.com.evil", entries)
    assert not is_allowlisted("bob@x.com", entries)


def test_redirects_after_sign_in_stay_on_site() -> None:
    assert safe_next("/explore?x=1") == "/explore?x=1"
    for bad in (None, "", "https://evil.test", "//evil.test", "/\\evil.test", "explore"):
        assert safe_next(bad) == "/overview"


def test_default_org_names() -> None:
    assert default_org_name("Alan John", "alan@gmail.com", None) == "Alan's organization"
    assert default_org_name("", "pat@gmail.com", None) == "pat's organization"
    assert default_org_name("Alan", "a@flow-togen.com", "flow-togen.com") == "Flow Togen"
