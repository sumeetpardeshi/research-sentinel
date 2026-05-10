"""Async calls to Nia unified search REST API (https://apigcp.trynia.ai/v2/search)."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

import httpx
from nia_py.api.v2_api import unified_search_v2_v2_search_post
from nia_py.client import AuthenticatedClient
from nia_py.errors import UnexpectedStatus
from nia_py.models.deep_research_request_with_mode import DeepResearchRequestWithMode
from nia_py.models.http_validation_error import HTTPValidationError
from nia_py.models.web_search_request_with_mode import WebSearchRequestWithMode

if TYPE_CHECKING:
    from config import Settings

logger = logging.getLogger(__name__)


def _hits_from_web_payload(data: Any) -> list[dict[str, str]]:
    """Best-effort extraction of {url, title, summary} dicts from arbitrary JSON."""
    found: list[dict[str, Any]] = []

    def walk(obj: Any, depth: int) -> None:
        if depth > 14:
            return
        if isinstance(obj, dict):
            u = obj.get("url") or obj.get("link")
            if isinstance(u, str) and u.startswith("http"):
                found.append(obj)
                return
            for v in obj.values():
                walk(v, depth + 1)
        elif isinstance(obj, list):
            for item in obj:
                walk(item, depth + 1)

    walk(data, 0)
    rows: list[dict[str, str]] = []
    for hit in found:
        url = str(hit.get("url") or hit.get("link") or "").strip()
        if not url:
            continue
        title = str(hit.get("title") or hit.get("name") or url).strip()
        summary = hit.get("summary") or hit.get("snippet") or hit.get("description") or hit.get("content")
        summary_s = str(summary).strip() if summary is not None else ""
        if len(summary_s) > 600:
            summary_s = summary_s[:600]
        rows.append({"url": url, "title": title, "summary": summary_s})
    return rows


def _text_from_deep_payload(data: Any) -> str:
    if isinstance(data, str):
        return data.strip()
    if isinstance(data, dict):
        for key in ("answer", "response", "result", "content", "text", "output", "message"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        for val in data.values():
            t = _text_from_deep_payload(val)
            if t:
                return t
    if isinstance(data, list):
        parts = [_text_from_deep_payload(x) for x in data]
        joined = "\n\n".join(p for p in parts if p)
        return joined.strip()
    return ""


async def nia_web_search_api(settings: Settings, *, api_key: str, query: str) -> list[dict[str, str]]:
    num = min(max(1, settings.nia_web_num_results), 10)
    cat = (settings.nia_web_category or "").strip()
    if cat:
        body = WebSearchRequestWithMode(query=query, num_results=num, category=cat)
    else:
        body = WebSearchRequestWithMode(query=query, num_results=num)
    timeout = httpx.Timeout(settings.nia_web_timeout_seconds)
    async with AuthenticatedClient(
        base_url=settings.nia_api_base_url.rstrip("/"),
        token=api_key,
        timeout=timeout,
        raise_on_unexpected_status=True,
    ) as client:
        try:
            parsed = await unified_search_v2_v2_search_post.asyncio(client=client, body=body)
        except UnexpectedStatus as e:
            logger.error("Nia web search HTTP %s: %s", e.status_code, e.content[:2000])
            raise RuntimeError(f"Nia web search failed: HTTP {e.status_code}") from e

    if isinstance(parsed, HTTPValidationError):
        detail = json.dumps(parsed.to_dict(), default=str)[:4000]
        raise RuntimeError(f"Nia web search validation error: {detail}")
    if parsed is None:
        raise RuntimeError("Nia web search returned no body")

    rows = _hits_from_web_payload(parsed)
    if not rows:
        logger.warning(
            "Nia web search returned no extractable hits; top-level keys=%s",
            list(parsed.keys()) if isinstance(parsed, dict) else type(parsed).__name__,
        )
    seen: set[str] = set()
    unique: list[dict[str, str]] = []
    for row in rows:
        u = row.get("url", "")
        if u in seen:
            continue
        seen.add(u)
        unique.append(row)
    return unique


async def nia_deep_search_api(settings: Settings, *, api_key: str, query: str) -> str:
    payload: dict[str, Any] = {
        "mode": "deep",
        "query": query,
        "verbose": settings.nia_deep_verbose,
    }
    of = (settings.nia_deep_output_format or "").strip()
    if of:
        payload["output_format"] = of
    model = (settings.nia_deep_model or "").strip()
    if model:
        payload["model"] = model
    body = DeepResearchRequestWithMode.from_dict(payload)
    timeout = httpx.Timeout(settings.nia_deep_timeout_seconds)
    async with AuthenticatedClient(
        base_url=settings.nia_api_base_url.rstrip("/"),
        token=api_key,
        timeout=timeout,
        raise_on_unexpected_status=True,
    ) as client:
        try:
            parsed = await unified_search_v2_v2_search_post.asyncio(client=client, body=body)
        except UnexpectedStatus as e:
            logger.error("Nia deep search HTTP %s: %s", e.status_code, e.content[:2000])
            raise RuntimeError(f"Nia deep search failed: HTTP {e.status_code}") from e

    if isinstance(parsed, HTTPValidationError):
        detail = json.dumps(parsed.to_dict(), default=str)[:4000]
        raise RuntimeError(f"Nia deep search validation error: {detail}")
    if parsed is None:
        raise RuntimeError("Nia deep search returned no body")

    text = _text_from_deep_payload(parsed)
    if not text and isinstance(parsed, (dict, list)):
        text = json.dumps(parsed, default=str)[:8000]
    return text.strip()
