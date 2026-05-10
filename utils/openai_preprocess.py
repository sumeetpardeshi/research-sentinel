"""Optional OpenAI pass: structured brief + merged or per-row summaries before Supabase insert."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import httpx

from memory.state import ResearchFinding
from utils.brief_artifacts import BriefRunArtifact, EnrichOutcome

if TYPE_CHECKING:
    from config import Settings

logger = logging.getLogger(__name__)

_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)

_ALLOWED_CATEGORIES = frozenset({"market", "regulation", "company", "macro", "other"})
_ALLOWED_SENTIMENT = frozenset({"positive", "neutral", "negative"})


def _strip_fences(text: str) -> str:
    text = text.strip()
    m = _FENCED_JSON_RE.search(text)
    if m:
        return m.group(1).strip()
    return text


def _enrichments_from_root(data: dict[str, Any]) -> list[dict[str, Any]]:
    inner = data.get("enrichments")
    if isinstance(inner, list):
        return [x for x in inner if isinstance(x, dict)]
    inner = data.get("items")
    if isinstance(inner, list):
        return [x for x in inner if isinstance(x, dict)]
    return []


def _truncate(s: str, max_chars: int) -> str:
    s = (s or "").strip()
    if len(s) <= max_chars:
        return s
    return s[: max_chars - 3] + "..."


def _clamp_confidence(v: Any) -> int:
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return 50
    return max(0, min(100, n))


def _norm_category(v: Any) -> str | None:
    if not isinstance(v, str):
        return None
    s = v.strip().lower()
    return s if s in _ALLOWED_CATEGORIES else "other"


def _norm_sentiment(v: Any) -> str | None:
    if not isinstance(v, str):
        return None
    s = v.strip().lower()
    return s if s in _ALLOWED_SENTIMENT else "neutral"


async def _openai_chat_json(
    settings: Settings,
    *,
    api_key: str,
    system_prompt: str,
    user_prompt: str,
) -> dict[str, Any] | None:
    url = f"{settings.openai_api_base_url.rstrip('/')}/chat/completions"
    body: dict[str, Any] = {
        "model": settings.openai_model,
        "temperature": 0.35,
        "max_tokens": settings.openai_preprocess_max_output_tokens,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    timeout = httpx.Timeout(settings.openai_preprocess_timeout_seconds)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, headers=headers, json=body)
    except httpx.HTTPError as e:
        logger.error("OpenAI preprocess HTTP error: %s", e)
        return None
    if response.status_code >= 400:
        logger.error(
            "OpenAI preprocess failed HTTP %s: %s",
            response.status_code,
            (response.text or "")[:2000],
        )
        return None
    try:
        resp_json = response.json()
        content = (resp_json.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    except (json.JSONDecodeError, TypeError, IndexError) as e:
        logger.error("OpenAI preprocess bad response shape: %s", e)
        return None
    if not (content and str(content).strip()):
        logger.error("OpenAI preprocess empty content")
        return None
    try:
        raw = _strip_fences(str(content))
        return json.loads(raw)
    except json.JSONDecodeError as e:
        logger.error("OpenAI preprocess JSON parse failed: %s", e)
        return None


async def _merge_tick_with_openai(
    settings: Settings,
    *,
    api_key: str,
    topic: str,
    merged: list[ResearchFinding],
    payload_items: list[dict[str, Any]],
) -> EnrichOutcome | None:
    """One consolidated finding + brief; returns None on failure (caller uses raw merged)."""
    user_prompt = (
        f"Research topic / watchlist context: {topic}\n\n"
        "Evidence rows (JSON) to merge into ONE hourly analyst view:\n"
        f"{json.dumps(payload_items, ensure_ascii=False)}\n\n"
        "Return a single JSON object with exactly these keys (no other top-level keys):\n"
        '- "key_takeaway": string, 2-4 sentences executive summary for the whole set.\n'
        '- "confidence_0_100": integer 0-100 for overall evidence quality.\n'
        '- "moment_sentiment": exactly one of positive | neutral | negative — tone for this tick '
        "for the watchlist (not per-article).\n"
        '- "merged_headline": string, <= 120 characters, punchy headline for this moment.\n'
        '- "merged_display_summary": string, 6-14 markdown bullet lines using "- " that synthesize '
        "themes, risks, and catalysts across ALL rows (do not mirror one bullet per input unless justified).\n"
        '- "moment_event_category": one of market | regulation | company | macro | other — '
        "best single label for this merged moment.\n"
        "No prose outside the JSON."
    )
    system_prompt = (
        "You are a senior equity research editor merging noisy feeds into one crisp institutional brief. "
        "Output only valid JSON matching the user schema."
    )
    root = await _openai_chat_json(settings, api_key=api_key, system_prompt=system_prompt, user_prompt=user_prompt)
    if not isinstance(root, dict):
        return None

    takeaway_raw = root.get("key_takeaway")
    takeaway = takeaway_raw.strip() if isinstance(takeaway_raw, str) else ""
    confidence = _clamp_confidence(root.get("confidence_0_100"))
    moment_sentiment = _norm_sentiment(root.get("moment_sentiment"))
    moment_cat = _norm_category(root.get("moment_event_category"))

    md_raw = root.get("merged_display_summary")
    merged_md = md_raw.strip() if isinstance(md_raw, str) else ""
    if not merged_md and takeaway:
        merged_md = takeaway

    hl_raw = root.get("merged_headline")
    headline = hl_raw.strip() if isinstance(hl_raw, str) else ""
    if not headline:
        headline = _truncate(takeaway or "Research brief", 120)

    brief: BriefRunArtifact | None = None
    if takeaway:
        brief = BriefRunArtifact(
            key_takeaway=takeaway[:12_000],
            confidence_0_100=confidence,
            openai_model=settings.openai_model,
        )

    if not merged_md:
        logger.warning("OpenAI merge mode returned empty merged_display_summary; skipping merge output.")
        return None

    pre_snap = json.dumps(payload_items, ensure_ascii=False)[:40_000]
    pre_text_join = "\n\n---\n\n".join(_truncate(f.summary or "", 4000) for f in merged)[:50_000]

    first_url = ""
    for f in merged:
        u = (f.url or "").strip()
        if u:
            first_url = u
            break

    raw_base: dict[str, Any] = {
        "pre_merge_snapshot": payload_items,
        "pre_openai_summary": pre_text_join,
        "merged_findings_count": len(merged),
        "openai_model": settings.openai_model,
        "pre_merge_json": pre_snap,
    }

    tick_iso = datetime.now(UTC).isoformat()
    single = ResearchFinding(
        source="sentinel_merge",
        title=headline[:500],
        url=first_url,
        summary=merged_md[:200_000],
        fetched_at=tick_iso,
        raw=raw_base,
        event_category=moment_cat,
        sentiment=moment_sentiment,
        event_at=tick_iso,
    )
    logger.info("OpenAI merge tick ok: 1 consolidated finding, brief=%s", brief is not None)
    return EnrichOutcome([single], brief)


async def enrich_findings_for_supabase(
    settings: Settings,
    merged: list[ResearchFinding],
) -> EnrichOutcome:
    """
    When enabled and ``OPENAI_API_KEY`` is set:

    - **merge_findings_per_tick** (default True): one OpenAI call merges all rows into a single
      ``ResearchFinding`` with ``moment_sentiment`` + ``key_takeaway`` / confidence on the brief row.
    - Otherwise: per-input enrichments (legacy multi-row output).

    On failure or skip, returns ``EnrichOutcome(merged, None)``. If merge mode fails after a
    successful merge attempt, falls back to per-hit enrichment (second API call).
    """
    if not merged:
        return EnrichOutcome(merged, None)
    if not settings.enable_openai_preprocess:
        return EnrichOutcome(merged, None)

    if settings.openai_preprocess_nia_only and not any(
        (f.source or "").startswith("nia") for f in merged
    ):
        return EnrichOutcome(merged, None)

    api_key = (settings.openai_api_key or "").strip()
    if not api_key:
        logger.warning("OpenAI preprocess enabled but no API key; skipping enrich.")
        return EnrichOutcome(merged, None)

    topic = (settings.research_topic or "").strip() or "(no topic)"
    per_cap = max(500, settings.openai_preprocess_max_input_chars_per_finding)
    payload_items: list[dict[str, Any]] = []
    for i, f in enumerate(merged):
        payload_items.append(
            {
                "index": i,
                "source": f.source,
                "title": _truncate(f.title, 400),
                "summary": _truncate(f.summary or "", per_cap),
            }
        )

    if settings.merge_findings_per_tick:
        merged_out = await _merge_tick_with_openai(
            settings,
            api_key=api_key,
            topic=topic,
            merged=merged,
            payload_items=payload_items,
        )
        if merged_out is not None:
            return merged_out
        logger.warning("OpenAI merge tick failed; falling back to per-hit enrichment.")

    user_prompt = (
        f"Research topic / watchlist context: {topic}\n\n"
        "Findings (JSON array; each has index, source, title, summary):\n"
        f"{json.dumps(payload_items, ensure_ascii=False)}\n\n"
        "Respond with a single JSON object with exactly these keys:\n"
        '- "key_takeaway": string, 2-4 sentences executive summary of the set.\n'
        '- "confidence_0_100": integer 0-100 (your confidence in the evidence quality as a whole).\n'
        '- "enrichments": array with one object per input index (0 through '
        f"{len(merged) - 1}), any order. Each object:\n"
        '  * "index" (int)\n'
        '  * "display_summary" (string, 3-8 markdown bullet lines using "- ")\n'
        '  * "headline" (optional string; short headline for timeline; default use input title)\n'
        '  * "event_category": one of market | regulation | company | macro | other\n'
        '  * "sentiment": one of positive | neutral | negative\n'
        '  * "event_at" (optional string ISO 8601 datetime for timeline; omit or null if unknown)\n'
        "No text outside the JSON object."
    )
    system_prompt = (
        "You are a senior equity research editor. Output only valid JSON matching the user schema."
    )
    root = await _openai_chat_json(settings, api_key=api_key, system_prompt=system_prompt, user_prompt=user_prompt)
    if not isinstance(root, dict):
        return EnrichOutcome(merged, None)

    rows = _enrichments_from_root(root)

    by_index: dict[int, dict[str, Any]] = {}
    for row in rows:
        try:
            idx = int(row["index"])
        except (KeyError, TypeError, ValueError):
            continue
        by_index[idx] = row

    if len(by_index) < len(merged):
        logger.warning(
            "OpenAI preprocess partial: got %s enrichments for %s findings",
            len(by_index),
            len(merged),
        )

    takeaway_raw = root.get("key_takeaway")
    takeaway = takeaway_raw.strip() if isinstance(takeaway_raw, str) else ""
    confidence = _clamp_confidence(root.get("confidence_0_100"))
    brief: BriefRunArtifact | None = None
    if takeaway:
        brief = BriefRunArtifact(
            key_takeaway=takeaway[:12_000],
            confidence_0_100=confidence,
            openai_model=settings.openai_model,
        )

    out: list[ResearchFinding] = []
    for i, f in enumerate(merged):
        row = by_index.get(i, {})
        new_summary = row.get("display_summary") if isinstance(row.get("display_summary"), str) else None
        if not (new_summary and new_summary.strip()):
            new_summary = f.summary
        else:
            new_summary = new_summary.strip()

        headline = row.get("headline") if isinstance(row.get("headline"), str) else None
        new_title = headline.strip() if headline and headline.strip() else f.title

        raw_base: dict[str, Any] = dict(f.raw) if f.raw else {}
        raw_base["pre_openai_summary"] = f.summary
        raw_base["openai_model"] = settings.openai_model

        event_at: str | None = None
        eat = row.get("event_at")
        if isinstance(eat, str) and eat.strip():
            event_at = eat.strip()[:40]

        out.append(
            ResearchFinding(
                source=f.source,
                title=new_title,
                url=f.url,
                summary=new_summary,
                fetched_at=f.fetched_at,
                raw=raw_base,
                event_category=_norm_category(row.get("event_category")),
                sentiment=_norm_sentiment(row.get("sentiment")),
                event_at=event_at,
            )
        )

    logger.info("OpenAI preprocess ok: %s finding(s), brief=%s", len(out), brief is not None)
    return EnrichOutcome(out, brief)
