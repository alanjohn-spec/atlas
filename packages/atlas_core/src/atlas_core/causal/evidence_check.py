# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Checks that every evidence quote still appears at its URL (`atlas causal verify`).

This touches the network, so it runs from the CLI and the worker, never in the test suite.
Pages are reduced to text (HTML tags removed, PDF and XLSX text extracted) and compared with
all whitespace removed, so line breaks in a PDF do not hide a quote.
"""

from __future__ import annotations

import html
import io
import re
from datetime import UTC, datetime

import httpx
import openpyxl
from pydantic import BaseModel, ConfigDict
from pypdf import PdfReader

from atlas_core.causal.rules import RuleSet

USER_AGENT = "ATLAS evidence check (contact: alan.john@flowtogen.com)"


class QuoteCheck(BaseModel):
    model_config = ConfigDict(frozen=True)
    evidence_id: str
    url: str
    quote: str
    found: bool
    error: str | None = None


def page_text(content: bytes, content_type: str, url: str) -> str:
    if "pdf" in content_type or url.lower().endswith(".pdf") or content[:4] == b"%PDF":
        reader = PdfReader(io.BytesIO(content))
        return " ".join(page.extract_text() or "" for page in reader.pages)
    if url.lower().endswith(".xlsx") or content[:2] == b"PK":
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        return " ".join(
            str(cell)
            for sheet in book
            for row in sheet.iter_rows(values_only=True)
            for cell in row
            if cell is not None
        )
    raw = content.decode("utf-8", "ignore")
    raw = re.sub(r"(?s)<(script|style).*?</\1>", " ", raw)
    return html.unescape(re.sub(r"<[^>]+>", " ", raw))


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


async def verify(rules: RuleSet, client: httpx.AsyncClient | None = None) -> list[QuoteCheck]:
    own = client is None
    http = client or httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=60)
    out: list[QuoteCheck] = []
    try:
        for ev in rules.evidence:
            try:
                response = await http.get(ev.url, follow_redirects=True)
                response.raise_for_status()
                text = squash(
                    page_text(response.content, response.headers.get("content-type", ""), ev.url)
                )
                error = None
            except (httpx.HTTPError, ValueError) as exc:
                text, error = "", f"{type(exc).__name__}: {exc}"
            for quote in ev.quotes:
                out.append(
                    QuoteCheck(
                        evidence_id=ev.id,
                        url=ev.url,
                        quote=quote,
                        found=bool(text) and squash(quote) in text,
                        error=error,
                    )
                )
    finally:
        if own:
            await http.aclose()
    return out


def report(checks: list[QuoteCheck]) -> str:
    bad = [c for c in checks if not c.found]
    when = f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC"
    lines = [f"{len(checks) - len(bad)} of {len(checks)} quotes found ({when})"]
    lines += [f"MISSING {c.evidence_id}: {c.quote[:90]!r} {c.error or ''}" for c in bad]
    return "\n".join(lines)
