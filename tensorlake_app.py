"""Tensorlake Application entrypoint: one orchestration tick per HTTP or cron invocation.

Deploy from this directory::

    export TENSORLAKE_API_KEY=...
    tl deploy tensorlake_app.py

Application HTTP name matches the function below: ``research_sentinel``.

After deploy, create an hourly schedule (see README or ``scripts/create_cron_schedule.py``).
"""

from __future__ import annotations

import logging
import os
from typing import Any

from tensorlake.applications import application, function
from tensorlake.image import Image

from config import Settings, get_settings
from orchestrator.orchestrator import SentinelOrchestrator
from utils.invoke_overrides import apply_invoke_body_overrides
from utils.logging import setup_logging

logger = logging.getLogger(__name__)

# Tensorlake secret slots are limited — these are fixed for this deployment entrypoint.
_TENSORLAKE_HARDCODED_POSTGRES_DATABASE = "postgres"
_TENSORLAKE_HARDCODED_STATE_SANDBOX_NAME = "research-agent"


def _tensorlake_runtime_settings() -> Settings:
    """Load settings, then apply non-secret defaults (not read from Tensorlake secrets)."""
    os.environ["POSTGRES_DATABASE"] = _TENSORLAKE_HARDCODED_POSTGRES_DATABASE
    base = get_settings()
    return base.model_copy(
        update={
            "enable_nia_web": True,
            "enable_nia_context_ingest": True,
            "enable_supabase_sync": True,
            "state_sandbox_name": _TENSORLAKE_HARDCODED_STATE_SANDBOX_NAME,
            # OpenAI: only OPENAI_API_KEY is a Tensorlake secret; rest fixed here to save slots.
            "enable_openai_preprocess": True,
            "openai_model": "gpt-4o-mini",
            "openai_preprocess_nia_only": True,
            "openai_preprocess_timeout_seconds": 120,
            "openai_preprocess_max_input_chars_per_finding": 8000,
            "openai_preprocess_max_output_tokens": 6144,
            "merge_findings_per_tick": True,
        }
    )


# Match Python 3.11 runtime used by Tensorlake examples; install project deps in-image.
_APP_IMAGE = (
    Image(name="research-sentinel", base_image="python:3.11-slim-bookworm")
    .copy("requirements.txt", "/tmp/requirements.txt")
    .run("pip install --no-cache-dir -r /tmp/requirements.txt")
)


# Names must match secrets you create with `tl secrets set NAME=value`.
# Tensorlake only injects variables listed here (your local .env is not uploaded on deploy).
# Hardcoded in `_tensorlake_runtime_settings` (not secrets): enable_nia_web,
# enable_nia_context_ingest, enable_supabase_sync, state_sandbox_name, POSTGRES_DATABASE,
# OpenAI preprocess toggles and model (only OPENAI_API_KEY listed below as secret).
_SENTINEL_FUNCTION_SECRETS = [
    "TENSORLAKE_API_KEY",
    "RESEARCH_SENTINEL_TENSORLAKE_API_KEY",
    "RESEARCH_SENTINEL_NIA_API_KEY",
    "RESEARCH_SENTINEL_NIA_WEB_NUM_RESULTS",
    "RESEARCH_SENTINEL_NIA_WEB_CATEGORY",
    "RESEARCH_SENTINEL_RESEARCH_TOPIC",
    "RESEARCH_SENTINEL_ENABLE_NIA_DEEP",
    "SUPABASE_ANON_KEY",
    "SUPABASE_PUBLISHABLE_KEY",
    "SUPABASE_URL",
    "POSTGRES_HOST",
    "POSTGRES_PASSWORD",
    "POSTGRES_PRISMA_URL",
    "POSTGRES_URL",
    "POSTGRES_URL_NON_POOLING",
    "POSTGRES_USER",
    "SUPABASE_JWT_SECRET",
    "SUPABASE_SECRET_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "OPENAI_API_KEY",
]


@application()
@function(
    image=_APP_IMAGE,
    timeout=3600,
    memory=2.0,
    secrets=_SENTINEL_FUNCTION_SECRETS,
)
async def research_sentinel(body: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Run a single Sentinel tick.

    Optional JSON body (HTTP or cron payload) may override **only**:
    ``research_topic``, ``enable_nia_deep`` (all other keys ignored).

    Web / context ingest / Supabase sync / state sandbox name / ``POSTGRES_DATABASE`` /
    OpenAI preprocess (model, timeouts, enabled) are fixed in ``_tensorlake_runtime_settings``.
    Only ``OPENAI_API_KEY`` is injected as a secret for summarization.
    """
    settings, applied = apply_invoke_body_overrides(_tensorlake_runtime_settings(), body)
    settings.require_api_key()
    setup_logging(settings.log_level)

    orch = SentinelOrchestrator.from_settings(settings)
    state = await orch.run_once()
    out: dict[str, Any] = {
        "ok": True,
        "run_count": state.run_count,
        "last_checked_iso": state.last_checked_iso,
        "findings_total": len(state.findings),
    }
    if applied:
        out["invoke_overrides"] = applied
    return out


if __name__ == "__main__":
    from tensorlake.applications import run_local_application

    print(run_local_application(research_sentinel, None).output())
