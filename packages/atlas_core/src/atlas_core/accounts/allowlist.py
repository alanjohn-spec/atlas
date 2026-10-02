# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Private-beta gate: exact emails or `@domain` entries (Part 3)."""

from __future__ import annotations

from collections.abc import Set


def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower()


def is_allowlisted(email: str, entries: Set[str]) -> bool:
    address = email.strip().lower()
    return address in entries or f"@{email_domain(address)}" in entries
