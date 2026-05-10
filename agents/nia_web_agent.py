"""Nia web search via REST API (POST /v2/search, mode=web)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from agents.research_agent import ResearchAgent
from memory.state import ResearchFinding
from utils.nia_api import nia_web_search_api
from utils.nia_host import nia_research_query

if TYPE_CHECKING:
    from config import Settings

logger = logging.getLogger(__name__)


class NiaWebResearchAgent(ResearchAgent):
    """Calls Nia unified web search over HTTPS (requires ``NIA_API_KEY`` / settings)."""

    @property
    def agent_id(self) -> str:
        return "nia_web"

    async def execute(self) -> list[ResearchFinding]:
        api_key = self._require_nia_key()
        query = nia_research_query(self._settings)
        cat = (self._settings.nia_web_category or "").strip()

        logger.info("Nia web API query=%r", query[:200])
        rows = await nia_web_search_api(self._settings, api_key=api_key, query=query)

        findings: list[ResearchFinding] = []
        for row in rows:
            findings.append(
                ResearchFinding(
                    source="nia_web",
                    title=row.get("title") or row["url"],
                    url=row.get("url", ""),
                    summary=row.get("summary", ""),
                    raw={
                        "query": query,
                        "nia_category": cat or None,
                    },
                )
            )
        return findings

    def _require_nia_key(self) -> str:
        key = (self._settings.nia_api_key or "").strip()
        if not key:
            msg = "Missing Nia API key. Set NIA_API_KEY or RESEARCH_SENTINEL_NIA_API_KEY."
            raise RuntimeError(msg)
        return key
