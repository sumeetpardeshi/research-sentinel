"""Push each tick's new findings to Nia Context Sharing (POST /v2/contexts) for later search."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

import httpx

from memory.state import ResearchFinding

if TYPE_CHECKING:
    from config import Settings

logger = logging.getLogger(__name__)

_MAX_CONTENT_CHARS = 120_000


def _markdown_for_findings(findings: list[ResearchFinding]) -> str:
    lines = ["# Research Sentinel export", ""]
    for i, f in enumerate(findings, 1):
        lines.append(f"## [{i}] {f.source}: {f.title}")
        lines.append(f"- **url:** {f.url or '(none)'}")
        lines.append(f"- **fetched_at:** {f.fetched_at}")
        if f.summary:
            lines.append(f"- **summary:**\n\n{f.summary}\n")
        if f.raw:
            raw_s = json.dumps(f.raw, indent=2, default=str)
            if len(raw_s) > 12_000:
                raw_s = raw_s[:12_000] + "\n… (truncated)"
            lines.append(f"- **raw:**\n\n```json\n{raw_s}\n```\n")
    text = "\n".join(lines).strip()
    if len(text) > _MAX_CONTENT_CHARS:
        text = text[: _MAX_CONTENT_CHARS - 20] + "\n\n… (truncated)"
    if len(text) < 50:
        text = text + "\n" + "-" * (50 - len(text))
    return text


def _summary_for_api(findings: list[ResearchFinding]) -> str:
    by_source: dict[str, int] = {}
    for f in findings:
        by_source[f.source] = by_source.get(f.source, 0) + 1
    parts = [f"{len(findings)} finding(s)", ", ".join(f"{k}:{v}" for k, v in sorted(by_source.items()))]
    if findings:
        t0 = (findings[0].title or findings[0].summary or "")[:400]
        parts.append(t0)
    s = " — ".join(parts).strip()
    if len(s) < 10:
        s = (s + " — sentinel tick")[:1000]
    if len(s) < 10:
        s = "Sentinel tick export"
    return s[:1000]


def _title_for_api(*, run_count: int, last_checked_iso: str) -> str:
    base = f"Sentinel tick run_count={run_count} @ {last_checked_iso}"
    return base[:200]


async def ingest_tick_findings_to_nia(
    settings: Settings,
    *,
    api_key: str,
    merged: list[ResearchFinding],
    run_count: int,
    last_checked_iso: str,
) -> str | None:
    """
    POST one context document for this tick's new findings.

    Returns Nia context id on success, or None if skipped/failed (caller logs).
    """
    if not merged:
        return None

    base = settings.nia_api_base_url.rstrip("/")
    url = f"{base}/contexts"
    title = _title_for_api(run_count=run_count, last_checked_iso=last_checked_iso)
    summary = _summary_for_api(merged)
    content = _markdown_for_findings(merged)
    topic = (settings.research_topic or "").strip()
    tags = [
        "research-sentinel",
        f"run-{run_count}",
        last_checked_iso[:10] if last_checked_iso else "undated",
    ]
    body: dict = {
        "title": title,
        "summary": summary,
        "content": content,
        "agent_source": settings.nia_context_agent_source.strip() or "research-sentinel",
        "tags": tags,
        "memory_type": settings.nia_context_memory_type,
        "metadata": {
            "sentinel_run_count": run_count,
            "sentinel_last_checked_iso": last_checked_iso,
            "finding_count": len(merged),
            "research_topic": topic or None,
        },
    }

    timeout = httpx.Timeout(settings.nia_context_http_timeout_seconds)
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, headers=headers, json=body)
    except httpx.HTTPError as e:
        logger.error("Nia context ingest HTTP error: %s", e)
        return None

    if response.status_code >= 400:
        logger.error(
            "Nia context ingest failed HTTP %s: %s",
            response.status_code,
            (response.text or "")[:4000],
        )
        return None

    try:
        data = response.json()
    except json.JSONDecodeError:
        logger.error("Nia context ingest: non-JSON response")
        return None
    cid = data.get("id")
    if isinstance(cid, str):
        return cid
    logger.warning("Nia context ingest: missing id in response keys=%s", list(data.keys()) if isinstance(data, dict) else type(data))
    return None
