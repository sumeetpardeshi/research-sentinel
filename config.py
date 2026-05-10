"""Application settings (environment variables)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parent

StateBackend = Literal["local_json", "named_sandbox"]
NiaContextMemoryType = Literal["scratchpad", "episodic", "fact", "procedural"]


_STATE_SANDBOX_NAME_RE = re.compile(r"^[a-z]([0-9a-z-]*[0-9a-z])?$")


class Settings(BaseSettings):
    """Loaded from env; `RESEARCH_SENTINEL_*` overrides documented in README."""

    model_config = SettingsConfigDict(
        env_prefix="RESEARCH_SENTINEL_",
        env_file=str(_PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    tensorlake_api_key: str | None = Field(
        default=None,
        description="Tensorlake API key; falls back to TENSORLAKE_API_KEY if unset.",
    )

    poll_interval_seconds: int = Field(default=300, ge=60, description="Local main loop interval.")
    sandbox_cpus: float = Field(default=1.0, gt=0)
    sandbox_memory_mb: int = Field(default=1024, ge=512)

    state_backend: StateBackend = Field(
        default="named_sandbox",
        description="Durable state: named_sandbox (Tensorlake VM JSON, default) or local_json (dev file). "
        "Swap to an external store later without changing agent code.",
    )
    state_path: str = Field(default="./.sentinel_state.json")
    state_sandbox_name: str = Field(
        default="research-agent",
        description=(
            "Tensorlake named sandbox id for state (named_sandbox). "
            "Must be a valid label: start with a lowercase letter, only [a-z0-9-], "
            "max 63 chars, not exactly 21 lowercase alphanumerics (Tensorlake rules)."
        ),
    )
    state_file_in_sandbox: str = Field(default="/workspace/sentinel_state.json")

    enable_paper_agent: bool = Field(
        default=False,
        description="If true, run the arXiv paper agent in a Tensorlake sandbox (opt-in).",
    )
    research_topic: str = Field(
        default="",
        description='Plain topic for Nia (and arXiv when paper agent is on), e.g. "Tesla (TSLA) Q1 earnings risks".',
    )
    default_research_query: str = Field(
        default="",
        description="Nia query when research_topic is empty; if empty, falls back to arxiv_query then a generic default.",
    )
    arxiv_query: str = Field(
        default="cat:cs.AI",
        description="arXiv search_query when paper agent is on and research_topic is empty.",
    )
    arxiv_max_results: int = Field(default=5, ge=1, le=50)

    enable_nia_web: bool = Field(
        default=False,
        description="If true, call Nia web search over HTTPS (requires Nia API key).",
    )
    nia_api_key: str | None = Field(
        default=None,
        description="Nia API key (Bearer) for POST /v2/search; use NIA_API_KEY or this field.",
    )
    nia_api_base_url: str = Field(
        default="https://apigcp.trynia.ai/v2",
        description="Nia REST API base URL including /v2 prefix.",
    )
    nia_web_timeout_seconds: int = Field(default=120, ge=30, le=600)
    nia_cli: str = Field(
        default="nia",
        description="Unused (legacy). Nia integration uses nia-ai-py over HTTPS.",
    )
    nia_web_num_results: int = Field(
        default=8,
        ge=1,
        le=10,
        description="Web search hit count (Nia API allows up to 10).",
    )
    nia_web_category: str = Field(
        default="",
        description="Optional: news, research, github, company, tweet, pdf, blog.",
    )

    enable_nia_deep: bool = Field(
        default=False,
        description="If true, call Nia deep research over HTTPS (Pro; can be slow).",
    )
    nia_deep_verbose: bool = Field(
        default=False,
        description="If true, request verbose trace fields from Nia deep search.",
    )
    nia_deep_model: str = Field(default="", description="Optional model hint for Nia deep search.")
    nia_deep_output_format: str = Field(
        default="",
        description="Optional output_format hint for Nia deep search.",
    )
    nia_deep_timeout_seconds: int = Field(default=600, ge=60, le=3600)
    nia_deep_summary_max_chars: int = Field(default=12000, ge=500, le=200_000)
    nia_deep_raw_max_chars: int = Field(default=50_000, ge=1000, le=500_000)

    enable_nia_context_ingest: bool = Field(
        default=False,
        description="If true, POST this tick's new findings to Nia Context Sharing (POST /v2/contexts).",
    )
    nia_context_agent_source: str = Field(
        default="research-sentinel",
        description="Nia `agent_source` on saved contexts (identify the producer).",
    )
    nia_context_memory_type: NiaContextMemoryType = Field(
        default="fact",
        description="Nia `memory_type` for ingested contexts (`fact` favors long retention per Nia docs).",
    )
    nia_context_http_timeout_seconds: int = Field(default=120, ge=10, le=600)

    enable_supabase_sync: bool = Field(
        default=False,
        description="If true, bulk-insert this tick's new findings into Supabase (PostgREST).",
    )
    supabase_url: str | None = Field(
        default=None,
        description="Project URL, e.g. https://xxx.supabase.co — also read from SUPABASE_URL.",
    )
    supabase_service_role_key: str | None = Field(
        default=None,
        description="Service role JWT for server writes — also read from SUPABASE_SERVICE_ROLE_KEY.",
    )
    supabase_findings_table: str = Field(
        default="research_sentinel_findings",
        description="Table name in public schema for PostgREST inserts.",
    )
    supabase_brief_runs_table: str = Field(
        default="research_sentinel_brief_runs",
        description="Table for one headline brief row per tick (OpenAI key takeaway + confidence).",
    )
    supabase_http_timeout_seconds: int = Field(default=45, ge=5, le=120)

    enable_openai_preprocess: bool = Field(
        default=False,
        description="If true, one OpenAI call refines summaries before state extend / Supabase / Nia ingest.",
    )
    openai_api_key: str | None = Field(
        default=None,
        description="OpenAI API key for preprocess; also read from OPENAI_API_KEY.",
    )
    openai_api_base_url: str = Field(
        default="https://api.openai.com/v1",
        description="OpenAI-compatible chat completions base URL.",
    )
    openai_model: str = Field(
        default="gpt-4o-mini",
        description="Chat model for finding-summary enrichment.",
    )
    openai_preprocess_nia_only: bool = Field(
        default=True,
        description="If true, skip OpenAI when no finding has source starting with 'nia'.",
    )
    openai_preprocess_timeout_seconds: int = Field(default=120, ge=10, le=600)
    openai_preprocess_max_input_chars_per_finding: int = Field(
        default=8000,
        ge=500,
        le=100_000,
        description="Truncate each finding summary before sending to the model.",
    )
    openai_preprocess_max_output_tokens: int = Field(default=4096, ge=256, le=16_000)
    merge_findings_per_tick: bool = Field(
        default=True,
        description="If true (with OpenAI preprocess), collapse this tick's findings into one row with moment sentiment.",
    )

    log_level: str = Field(default="INFO")

    @field_validator("state_sandbox_name")
    @classmethod
    def validate_state_sandbox_name(cls, value: str) -> str:
        name = (value or "").strip()
        if not name:
            msg = "RESEARCH_SENTINEL_STATE_SANDBOX_NAME must be non-empty when using named_sandbox."
            raise ValueError(msg)
        if len(name) > 63:
            msg = "RESEARCH_SENTINEL_STATE_SANDBOX_NAME must be at most 63 characters."
            raise ValueError(msg)
        if not _STATE_SANDBOX_NAME_RE.match(name):
            msg = (
                "Invalid RESEARCH_SENTINEL_STATE_SANDBOX_NAME for Tensorlake: use a DNS-like id "
                "(e.g. research-agent). It must start with a lowercase letter, contain only "
                "lowercase letters, digits, and hyphens, and not end with a hyphen. "
                "Names like 'ResearchAgent' are rejected by the platform."
            )
            raise ValueError(msg)
        if len(name) == 21 and re.fullmatch(r"[a-z0-9]{21}", name):
            msg = (
                "RESEARCH_SENTINEL_STATE_SANDBOX_NAME cannot be exactly 21 lowercase "
                "alphanumeric characters (Tensorlake disambiguation rule)."
            )
            raise ValueError(msg)
        return name

    @model_validator(mode="after")
    def fill_api_keys_from_env(self) -> Settings:
        def _strip_key(v: str | None) -> str | None:
            if v is None:
                return None
            s = str(v).strip()
            return s or None

        if not _strip_key(self.tensorlake_api_key):
            for env_name in ("TENSORLAKE_API_KEY", "RESEARCH_SENTINEL_TENSORLAKE_API_KEY"):
                env_key = _strip_key(os.environ.get(env_name))
                if env_key:
                    object.__setattr__(self, "tensorlake_api_key", env_key)
                    break
        if not self.nia_api_key:
            nk = os.environ.get("NIA_API_KEY") or os.environ.get("RESEARCH_SENTINEL_NIA_API_KEY")
            if nk:
                object.__setattr__(self, "nia_api_key", nk)
        if not self.supabase_url:
            su = os.environ.get("RESEARCH_SENTINEL_SUPABASE_URL") or os.environ.get("SUPABASE_URL")
            if su and str(su).strip():
                object.__setattr__(self, "supabase_url", str(su).strip().rstrip("/"))
        if not self.supabase_service_role_key:
            sk = os.environ.get("RESEARCH_SENTINEL_SUPABASE_SERVICE_ROLE_KEY") or os.environ.get(
                "SUPABASE_SERVICE_ROLE_KEY"
            )
            if sk and str(sk).strip():
                object.__setattr__(self, "supabase_service_role_key", str(sk).strip())
        if not _strip_key(self.openai_api_key):
            ok = _strip_key(os.environ.get("OPENAI_API_KEY")) or _strip_key(
                os.environ.get("RESEARCH_SENTINEL_OPENAI_API_KEY")
            )
            if ok:
                object.__setattr__(self, "openai_api_key", ok)
        return self

    def require_api_key(self) -> str:
        if not self.tensorlake_api_key or not self.tensorlake_api_key.strip():
            msg = (
                "Missing Tensorlake API key. Set TENSORLAKE_API_KEY or "
                "RESEARCH_SENTINEL_TENSORLAKE_API_KEY in the environment."
            )
            raise ValueError(msg)
        return self.tensorlake_api_key.strip()


def get_settings() -> Settings:
    return Settings()


load_dotenv(_PROJECT_ROOT / ".env", override=False)
load_dotenv(override=False)
