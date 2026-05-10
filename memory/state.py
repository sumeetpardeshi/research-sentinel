"""Persistent Sentinel state: Pydantic models and pluggable async backends."""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field
from tensorlake.sandbox import AsyncSandbox, RemoteAPIError, SandboxNotFoundError

from config import StateBackend

logger = logging.getLogger(__name__)


class ResearchFinding(BaseModel):
    """One unit of research output from a sub-agent."""

    source: str
    title: str
    url: str = ""
    summary: str = ""
    fetched_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    raw: dict[str, Any] | None = None
    event_category: str | None = None
    sentiment: str | None = None
    event_at: str | None = None


class SentinelState(BaseModel):
    """Durable snapshot merged across orchestrator runs."""

    last_checked_iso: str | None = None
    findings: list[ResearchFinding] = Field(default_factory=list)
    run_count: int = 0


@runtime_checkable
class SentinelMemory(Protocol):
    async def load(self) -> SentinelState: ...
    async def save(self, state: SentinelState) -> None: ...


def _decode_read_file_result(content: Any) -> bytes:
    """Normalize Tensorlake read_file return shape (may be Traced[bytes] or raw bytes)."""
    if content is None:
        return b""
    inner = getattr(content, "value", content)
    if isinstance(inner, (bytes, bytearray)):
        return bytes(inner)
    return str(inner).encode("utf-8")


class LocalJsonMemory:
    """Store state as JSON on disk (atomic replace)."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path).expanduser().resolve()

    def _read_sync(self) -> SentinelState:
        if not self._path.is_file():
            return SentinelState()
        text = self._path.read_text(encoding="utf-8")
        if not text.strip():
            return SentinelState()
        data = json.loads(text)
        return SentinelState.model_validate(data)

    def _write_sync(self, state: SentinelState) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = state.model_dump(mode="json")
        text = json.dumps(payload, indent=2, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(
            dir=str(self._path.parent),
            prefix=".sentinel_state_",
            suffix=".tmp",
        )
        try:
            with open(fd, "w", encoding="utf-8", closefd=True) as f:
                f.write(text)
            Path(tmp).replace(self._path)
        except Exception:
            Path(tmp).unlink(missing_ok=True)
            raise

    async def load(self) -> SentinelState:
        return await asyncio.to_thread(self._read_sync)

    async def save(self, state: SentinelState) -> None:
        await asyncio.to_thread(self._write_sync, state)


class NamedSandboxMemory:
    """
    Persist JSON inside a named Tensorlake sandbox under /workspace.

    Connects to an existing named sandbox or creates one on first save/load miss.
    Replaceable later with an external store (same SentinelState shape).
    """

    def __init__(
        self,
        *,
        name: str,
        remote_path: str,
        cpus: float,
        memory_mb: int,
        api_key: str | None,
    ) -> None:
        self._name = name
        self._remote_path = remote_path
        self._cpus = cpus
        self._memory_mb = memory_mb
        self._api_key = (api_key or "").strip() or None

    async def _get_sandbox(self) -> AsyncSandbox:
        connect_kw: dict[str, str] = {}
        create_kw: dict[str, object] = {
            "name": self._name,
            "cpus": self._cpus,
            "memory_mb": self._memory_mb,
        }
        if self._api_key:
            connect_kw["api_key"] = self._api_key
            create_kw["api_key"] = self._api_key

        # connect() is lazy and does not verify the sandbox exists; resume() does.
        sandbox = await AsyncSandbox.connect(self._name, **connect_kw)
        try:
            await sandbox.resume(wait=True, timeout=300.0, poll_interval=1.0)
        except SandboxNotFoundError:
            logger.info("Named state sandbox %r not found; creating.", self._name)
            return await AsyncSandbox.create(**create_kw)
        except RemoteAPIError as e:
            msg = (e.message or "").upper()
            if e.status_code == 404 and (
                "SANDBOX_NOT_FOUND" in msg or "NOT FOUND" in msg or "NOT RUNNING" in msg
            ):
                logger.info("Named state sandbox %r missing or not running; creating.", self._name)
                return await AsyncSandbox.create(**create_kw)
            # Tensorlake: resume() is only valid when the VM is suspended. If it is already
            # running (e.g. suspend failed, or external state), the API returns 400.
            err_text = f"{getattr(e, 'message', '')} {e!s}".upper()
            if e.status_code == 400 and (
                "CAN ONLY RESUME" in err_text
                or "ONLY RESUME A SUSPENDED" in err_text
                or "SUSPENDED SANDBOX" in err_text
            ):
                logger.info(
                    "Named state sandbox %r is not suspended; skipping resume and using existing connection.",
                    self._name,
                )
                return sandbox
            raise
        return sandbox

    async def load(self) -> SentinelState:
        sandbox = await self._get_sandbox()
        try:
            try:
                content = await sandbox.read_file(self._remote_path)
            except Exception as e:
                logger.debug("State file missing or unreadable: %s", e)
                return SentinelState()
            raw = _decode_read_file_result(content).decode("utf-8")
            if not raw.strip():
                return SentinelState()
            return SentinelState.model_validate(json.loads(raw))
        finally:
            try:
                await sandbox.suspend()
            except Exception as e:
                logger.warning("Could not suspend state sandbox %r: %s", self._name, e)

    async def save(self, state: SentinelState) -> None:
        sandbox = await self._get_sandbox()
        try:
            text = json.dumps(state.model_dump(mode="json"), indent=2, ensure_ascii=False)
            await sandbox.write_file(self._remote_path, text.encode("utf-8"))
        finally:
            try:
                await sandbox.suspend()
            except Exception as e:
                logger.warning("Could not suspend state sandbox %r: %s", self._name, e)


def build_memory(
    *,
    backend: StateBackend,
    state_path: str,
    state_sandbox_name: str,
    state_file_in_sandbox: str,
    sandbox_cpus: float,
    sandbox_memory_mb: int,
    tensorlake_api_key: str | None = None,
) -> SentinelMemory:
    if backend == "local_json":
        return LocalJsonMemory(state_path)
    return NamedSandboxMemory(
        name=state_sandbox_name,
        remote_path=state_file_in_sandbox,
        cpus=sandbox_cpus,
        memory_mb=sandbox_memory_mb,
        api_key=tensorlake_api_key,
    )
