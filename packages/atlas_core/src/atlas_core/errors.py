# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Domain errors. The API maps each class to one HTTP status and the standard error shape."""

from __future__ import annotations


class DomainError(Exception):
    """Base for errors a caller can act on. `code` is stable; `message` is plain language."""

    code = "error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class NotAuthenticatedError(DomainError):
    code = "not_authenticated"


class PermissionDeniedError(DomainError):
    code = "permission_denied"


class NotFoundError(DomainError):
    code = "not_found"


class ConflictError(DomainError):
    code = "conflict"


class InvalidInputError(DomainError):
    code = "invalid_input"


class EntitlementExceededError(DomainError):
    """The organization's plan does not include this, or a limit is reached."""

    code = "entitlement_exceeded"


class RateLimitedError(DomainError):
    code = "rate_limited"
