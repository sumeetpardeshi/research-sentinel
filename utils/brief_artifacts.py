"""Structured brief metadata produced by OpenAI preprocess for Supabase."""

from __future__ import annotations

from dataclasses import dataclass

from memory.state import ResearchFinding


@dataclass(frozen=True)
class BriefRunArtifact:
    """One row in ``research_sentinel_brief_runs``."""

    key_takeaway: str
    confidence_0_100: int
    openai_model: str


@dataclass(frozen=True)
class EnrichOutcome:
    """Findings after optional OpenAI pass, plus optional brief header for this tick."""

    findings: list[ResearchFinding]
    brief: BriefRunArtifact | None
