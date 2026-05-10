"""Shared helpers for Nia-backed research (query string resolution)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from config import Settings


def nia_research_query(settings: Settings) -> str:
    topic = (settings.research_topic or "").strip()
    if topic:
        return topic
    dq = (settings.default_research_query or "").strip()
    if dq:
        return dq
    return (settings.arxiv_query or "").strip() or "Recent technology and business news"
