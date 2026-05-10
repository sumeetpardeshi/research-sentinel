"""Nia deep research via REST API (POST /v2/search, mode=deep; Pro plan)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from agents.research_agent import ResearchAgent
from memory.state import ResearchFinding
from utils.nia_api import nia_deep_search_api
from utils.nia_host import nia_research_query

if TYPE_CHECKING:
    from config import Settings

logger = logging.getLogger(__name__)


def _title_from_deep_text(query: str, text: str) -> str:
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            return (s[:200] + ("..." if len(s) > 200 else "")) if len(s) > 200 else s
    return f"Nia deep research: {query[:120]}"


class NiaDeepResearchAgent(ResearchAgent):
    """Runs Nia deep mode over HTTPS (same API key as web search)."""

    @property
    def agent_id(self) -> str:
        return "nia_deep"

    async def execute(self) -> list[ResearchFinding]:
        api_key = self._require_nia_key()
        query = nia_research_query(self._settings)

        logger.info(
            "Nia deep API query=%r timeout=%ss",
            query[:200],
            self._settings.nia_deep_timeout_seconds,
        )
        text = await nia_deep_search_api(self._settings, api_key=api_key, query=query)
        if not text:
            return []

        max_summary = self._settings.nia_deep_summary_max_chars
        summary = text if len(text) <= max_summary else text[: max_summary - 3] + "..."
        max_raw = self._settings.nia_deep_raw_max_chars
        raw_body = text if len(text) <= max_raw else text[: max_raw - 3] + "..."

        title = _title_from_deep_text(query, text)
        return [
            ResearchFinding(
                source="nia_deep",
                title=title,
                url="",
                summary=summary,
                raw={
                    "query": query,
                    "response_chars": len(text),
                    "response_truncated": len(text) > max_raw,
                    "full_response": raw_body,
                },
            )
        ]

    def _require_nia_key(self) -> str:
        key = (self._settings.nia_api_key or "").strip()
        if not key:
            msg = "Missing Nia API key. Set NIA_API_KEY or RESEARCH_SENTINEL_NIA_API_KEY."
            raise RuntimeError(msg)
        return key
