"""Insert this tick's findings into Supabase via PostgREST (no supabase-py dependency)."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import httpx

from memory.state import ResearchFinding
from utils.brief_artifacts import BriefRunArtifact

if TYPE_CHECKING:
    from config import Settings

logger = logging.getLogger(__name__)

_TABLE_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


async def _insert_brief_run(
    settings: Settings,
    *,
    client: httpx.AsyncClient,
    base: str,
    key: str,
    brief: BriefRunArtifact,
    run_count: int,
    research_topic: str,
) -> int | None:
    table = (settings.supabase_brief_runs_table or "").strip()
    if not table or not _TABLE_RE.match(table):
        logger.warning("Supabase brief runs table invalid or unset; skipping brief row.")
        return None
    url = f"{base}/rest/v1/{table}"
    topic = (research_topic or "").strip() or None
    payload = [
        {
            "run_count": run_count,
            "research_topic": topic,
            "key_takeaway": brief.key_takeaway,
            "confidence_0_100": brief.confidence_0_100,
            "openai_model": (brief.openai_model or "").strip() or None,
        }
    ]
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }
    try:
        response = await client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as e:
        logger.error("Supabase brief_run insert HTTP error: %s", e)
        return None
    if response.status_code >= 400:
        logger.error(
            "Supabase brief_run insert failed HTTP %s: %s",
            response.status_code,
            (response.text or "")[:2000],
        )
        return None
    try:
        rows = response.json()
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            bid = rows[0].get("id")
            if bid is not None:
                return int(bid)
    except (TypeError, ValueError, KeyError) as e:
        logger.error("Supabase brief_run insert unexpected body: %s", e)
    return None


def _rows_for_insert(
    merged: list[ResearchFinding],
    *,
    run_count: int,
    last_checked_iso: str,
    research_topic: str,
    brief_run_id: int | None,
) -> list[dict]:
    topic = (research_topic or "").strip() or None
    checked = last_checked_iso or None
    out: list[dict] = []
    for f in merged:
        row: dict = {
            "run_count": run_count,
            "last_checked_iso": checked,
            "research_topic": topic,
            "source": f.source,
            "title": f.title,
            "url": (f.url or "").strip() or None,
            "summary": (f.summary or "").strip() or None,
            "fetched_at": (f.fetched_at or "").strip() or None,
            "raw": f.raw,
        }
        if brief_run_id is not None:
            row["brief_run_id"] = brief_run_id
        if f.event_category:
            row["event_category"] = f.event_category
        if f.sentiment:
            row["sentiment"] = f.sentiment
        if f.event_at:
            row["event_at"] = f.event_at
        out.append(row)
    return out


async def insert_tick_findings_supabase(
    settings: Settings,
    *,
    merged: list[ResearchFinding],
    run_count: int,
    last_checked_iso: str,
    brief: BriefRunArtifact | None = None,
) -> int:
    """
    Optionally insert one brief_run row, then bulk-insert findings (with ``brief_run_id`` when present).

    Returns number of finding rows accepted by PostgREST (len(merged) on full success), or 0 on skip/failure.
    """
    if not merged:
        return 0
    base = (settings.supabase_url or "").strip().rstrip("/")
    key = (settings.supabase_service_role_key or "").strip()
    table = (settings.supabase_findings_table or "").strip()
    if not base or not key:
        logger.warning("Supabase sync skipped: missing url or service role key.")
        return 0
    if not _TABLE_RE.match(table):
        logger.error("Supabase table name invalid (use lowercase snake_case): %r", table)
        return 0

    findings_url = f"{base}/rest/v1/{table}"
    timeout = httpx.Timeout(settings.supabase_http_timeout_seconds)
    brief_run_id: int | None = None

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if brief is not None:
                brief_run_id = await _insert_brief_run(
                    settings,
                    client=client,
                    base=base,
                    key=key,
                    brief=brief,
                    run_count=run_count,
                    research_topic=settings.research_topic,
                )
                if brief_run_id is None:
                    logger.warning("Brief run not inserted; findings will omit brief_run_id.")

            payload = _rows_for_insert(
                merged,
                run_count=run_count,
                last_checked_iso=last_checked_iso,
                research_topic=settings.research_topic,
                brief_run_id=brief_run_id,
            )
            headers = {
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Prefer": "return=minimal",
            }
            response = await client.post(findings_url, headers=headers, json=payload)
    except httpx.HTTPError as e:
        logger.error("Supabase insert HTTP error: %s", e)
        return 0

    if response.status_code >= 400:
        logger.error(
            "Supabase insert failed HTTP %s: %s",
            response.status_code,
            (response.text or "")[:4000],
        )
        return 0

    logger.info("Supabase insert ok: %s row(s) into %s", len(merged), table)
    return len(merged)
