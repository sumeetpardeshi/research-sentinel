"""Main orchestrator: load state, fan out research agents, persist results."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from agents.nia_deep_agent import NiaDeepResearchAgent
from agents.nia_web_agent import NiaWebResearchAgent
from agents.paper_agent import PaperResearchAgent
from agents.research_agent import ResearchAgent
from config import Settings
from memory.state import ResearchFinding, SentinelMemory, SentinelState, build_memory
from utils.nia_context_ingest import ingest_tick_findings_to_nia
from utils.openai_preprocess import enrich_findings_for_supabase
from utils.supabase_findings import insert_tick_findings_supabase

logger = logging.getLogger(__name__)


class SentinelOrchestrator:
    """
    Runs one logical tick: parallel sub-agents in isolated sandboxes, then merges memory.

    **Tensorlake:** use the deployed entrypoint in `tensorlake_app.py` (`research_sentinel`), then attach a
    [cron schedule](https://docs.tensorlake.ai/applications/cron-scheduler) (see README).
    """

    def __init__(
        self,
        settings: Settings,
        memory: SentinelMemory,
        agents: list[ResearchAgent],
    ) -> None:
        self._settings = settings
        self._memory = memory
        self._agents = agents

    @classmethod
    def from_settings(cls, settings: Settings) -> SentinelOrchestrator:
        memory = build_memory(
            backend=settings.state_backend,
            state_path=settings.state_path,
            state_sandbox_name=settings.state_sandbox_name,
            state_file_in_sandbox=settings.state_file_in_sandbox,
            sandbox_cpus=settings.sandbox_cpus,
            sandbox_memory_mb=settings.sandbox_memory_mb,
            tensorlake_api_key=settings.tensorlake_api_key,
        )
        agents: list[ResearchAgent] = []
        if settings.enable_paper_agent:
            agents.append(PaperResearchAgent(settings))
        if settings.enable_nia_web:
            agents.append(NiaWebResearchAgent(settings))
        if settings.enable_nia_deep:
            agents.append(NiaDeepResearchAgent(settings))
        return cls(settings, memory, agents)

    async def run_once(self) -> SentinelState:
        """
        Execute all enabled agents concurrently and persist merged state.

        TODO(Nia): Optional topic-discovery / query expansion before fan-out.
        """
        state = await self._memory.load()
        merged: list[ResearchFinding] = []
        brief_for_supabase = None
        if not self._agents:
            logger.warning("No research agents enabled; skipping sandbox work.")
        else:
            results = await asyncio.gather(
                *[agent.execute() for agent in self._agents],
                return_exceptions=True,
            )
            for agent, result in zip(self._agents, results, strict=True):
                if isinstance(result, BaseException):
                    logger.error(
                        "Agent %s failed",
                        agent.agent_id,
                        exc_info=result,
                    )
                    continue
                merged.extend(result)
            if merged:
                outcome = await enrich_findings_for_supabase(self._settings, merged)
                merged = outcome.findings
                brief_for_supabase = outcome.brief
            if merged:
                state.findings.extend(merged)
            logger.info(
                "Agents finished: %s new finding(s) this tick.",
                len(merged),
            )

        state.last_checked_iso = datetime.now(UTC).isoformat()
        state.run_count += 1

        nia_coro = None
        if self._settings.enable_nia_context_ingest and merged:
            nia_key = (self._settings.nia_api_key or "").strip()
            if nia_key:
                nia_coro = ingest_tick_findings_to_nia(
                    self._settings,
                    api_key=nia_key,
                    merged=merged,
                    run_count=state.run_count,
                    last_checked_iso=state.last_checked_iso,
                )
            else:
                logger.warning("Nia context ingest enabled but no Nia API key; skipping ingest.")

        supa_coro = None
        if self._settings.enable_supabase_sync and merged:
            if (self._settings.supabase_url or "").strip() and (
                self._settings.supabase_service_role_key or ""
            ).strip():
                supa_coro = insert_tick_findings_supabase(
                    self._settings,
                    merged=merged,
                    run_count=state.run_count,
                    last_checked_iso=state.last_checked_iso,
                    brief=brief_for_supabase,
                )
            else:
                logger.warning("Supabase sync enabled but SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY missing.")

        pending = [c for c in (nia_coro, supa_coro) if c is not None]
        if pending:
            results = await asyncio.gather(*pending, return_exceptions=True)
            ri = 0
            if nia_coro is not None:
                r_nia = results[ri]
                ri += 1
                if isinstance(r_nia, BaseException):
                    logger.exception("Nia context ingest failed", exc_info=r_nia)
                elif isinstance(r_nia, str) and r_nia:
                    logger.info("Nia context ingest saved id=%s", r_nia)
            if supa_coro is not None:
                r_sup = results[ri]
                if isinstance(r_sup, BaseException):
                    logger.exception("Supabase insert failed", exc_info=r_sup)

        await self._memory.save(state)
        logger.info(
            "Tick persisted run_count=%s last_checked=%s total_findings=%s",
            state.run_count,
            state.last_checked_iso,
            len(state.findings),
        )
        return state
