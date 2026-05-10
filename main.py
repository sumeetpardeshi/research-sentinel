"""CLI entry: local asyncio scheduler calling the orchestrator."""

from __future__ import annotations

import argparse
import asyncio
import logging

from config import get_settings
from orchestrator.orchestrator import SentinelOrchestrator
from utils.logging import setup_logging

logger = logging.getLogger(__name__)


async def _async_main(*, run_once: bool, research_topic: str | None) -> None:
    settings = get_settings()
    settings.require_api_key()
    if research_topic is not None:
        settings = settings.model_copy(update={"research_topic": research_topic.strip()})
    setup_logging(settings.log_level)

    orchestrator = SentinelOrchestrator.from_settings(settings)

    if run_once:
        await orchestrator.run_once()
        return

    while True:
        await orchestrator.run_once()
        logger.info(
            "Sleeping %s s until next tick (local scheduler).",
            settings.poll_interval_seconds,
        )
        await asyncio.sleep(settings.poll_interval_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description="Research Sentinel — Tensorlake orchestrator")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single orchestration tick then exit.",
    )
    parser.add_argument(
        "--topic",
        type=str,
        default=None,
        metavar="TEXT",
        help='Plain research query for this process (Nia; arXiv too if paper agent enabled), '
        "e.g. \"TSLA Q1 earnings risks\". Overrides RESEARCH_SENTINEL_RESEARCH_TOPIC for this run.",
    )
    args = parser.parse_args()
    asyncio.run(_async_main(run_once=args.once, research_topic=args.topic))


if __name__ == "__main__":
    main()
