# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Resilient HTTP for adapters (Part 5): timeouts, retries with exponential backoff and
jitter, a per-host minimum interval (rate limit), and a per-host circuit breaker.

Adapters receive a `SourceHttp`; tests inject an `httpx.MockTransport` so no test touches
the network.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

Params = Mapping[str, str] | tuple[tuple[str, str], ...]

RETRYABLE = {408, 425, 429, 500, 502, 503, 504}


class SourceUnavailableError(RuntimeError):
    """The source kept failing; the circuit is open for a while."""


@dataclass
class _HostState:
    last_request: float = 0.0
    consecutive_failures: int = 0
    open_until: float = 0.0


@dataclass
class SourceHttp:
    client: httpx.AsyncClient
    attempts: int = 4
    base_delay: float = 0.5
    max_delay: float = 8.0
    min_interval: float = 0.25  # seconds between requests to one host
    breaker_threshold: int = 5
    breaker_cooldown: float = 300.0
    timeout: float = 60.0
    sleep: Callable[[float], Awaitable[None]] | None = None  # injectable for tests
    _hosts: dict[str, _HostState] = field(default_factory=dict)

    async def pause(self, seconds: float) -> None:
        if seconds <= 0:
            return
        if self.sleep is not None:
            await self.sleep(seconds)
        else:
            await asyncio.sleep(seconds)

    async def get(
        self, url: str, *, params: Params | None = None, headers: dict[str, str] | None = None
    ) -> httpx.Response:
        """GET with query parameters: a mapping, or a tuple of (key, value) pairs when a key
        repeats."""
        return await self._request("GET", url, params=params, headers=headers)

    async def post(self, url: str, *, data: dict[str, str]) -> httpx.Response:
        """A form POST, for sources whose public tables are only served that way (PPAC)."""
        return await self._request("POST", url, data=data)

    async def post_json(
        self,
        url: str,
        *,
        body: object,
        params: Params | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """A JSON POST with query parameters (Global Fishing Watch reports take a region)."""
        return await self._request("POST", url, params=params, json=body, headers=headers)

    async def _request(
        self,
        method: str,
        url: str,
        *,
        params: Params | None = None,
        data: dict[str, str] | None = None,
        json: object = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        host = urlsplit(url).netloc
        state = self._hosts.setdefault(host, _HostState())
        now = time.monotonic()
        if state.open_until > now:
            raise SourceUnavailableError(
                f"{host} failed {state.consecutive_failures} times in a row; pausing requests"
            )
        last_error: Exception | None = None
        for attempt in range(self.attempts):
            await self.pause(state.last_request + self.min_interval - time.monotonic())
            state.last_request = time.monotonic()
            try:
                response = await self.client.request(
                    method,
                    url,
                    params=params,
                    data=data,
                    json=json,
                    headers=headers,
                    timeout=self.timeout,
                    follow_redirects=True,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
            else:
                if response.status_code not in RETRYABLE:
                    if response.is_success:
                        state.consecutive_failures = 0
                        return response
                    # Not httpx's raise_for_status(): its message carries the full URL, query
                    # string and any API key in it, into run reports and logs.
                    raise httpx.HTTPStatusError(
                        f"{response.status_code} from {host}{urlsplit(url).path}",
                        request=response.request,
                        response=response,
                    )
                last_error = httpx.HTTPStatusError(
                    f"{response.status_code} from {host}",
                    request=response.request,
                    response=response,
                )
            backoff = min(self.max_delay, self.base_delay * 2**attempt)
            await self.pause(backoff * (0.5 + random.random() / 2))  # noqa: S311 - jitter
        state.consecutive_failures += 1
        if state.consecutive_failures >= self.breaker_threshold:
            state.open_until = time.monotonic() + self.breaker_cooldown
        raise SourceUnavailableError(
            f"{host} did not answer after {self.attempts} attempts: {last_error}"
        )
