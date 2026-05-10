"""Base class for research sub-agents (Tensorlake isolated sandboxes)."""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from tensorlake.sandbox import AsyncSandbox

from memory.state import ResearchFinding

if TYPE_CHECKING:
    from config import Settings

logger = logging.getLogger(__name__)


class ResearchAgent(ABC):
    """
    One research role executed inside its own ephemeral AsyncSandbox.

    TODO(Nia): Swap static fetches for Nia-driven semantic / web search and synthesis.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    @abstractmethod
    def agent_id(self) -> str:
        """Stable id for logging and `ResearchFinding.source`."""

    @abstractmethod
    async def execute(self) -> list[ResearchFinding]:
        """Provision sandbox, run work, return structured findings."""

    async def _run_ephemeral(
        self,
        *,
        files: dict[str, bytes],
        argv: list[str],
    ) -> str:
        """Create sandbox, write `files` (paths -> bytes), run argv, return stdout text."""
        # Pass api_key explicitly: the SDK HTTP client does not read Pydantic settings,
        # and `TENSORLAKE_API_KEY` may be absent from os.environ if only loaded into Settings.
        api_key = (self._settings.tensorlake_api_key or "").strip() or None
        if not api_key:
            msg = "Tensorlake API key missing on Settings; call require_api_key() before agents."
            raise RuntimeError(msg)
        async with await AsyncSandbox.create(
            cpus=self._settings.sandbox_cpus,
            memory_mb=self._settings.sandbox_memory_mb,
            api_key=api_key,
        ) as sandbox:
            for path, data in files.items():
                await sandbox.write_file(path, data)
            proc = await sandbox.run(argv[0], argv[1:])
            stdout_raw = proc.stdout
            stderr_raw = proc.stderr
            stdout = str(stdout_raw or "").strip()
            stderr = str(stderr_raw or "").strip()
            if proc.exit_code != 0:
                logger.error(
                    "%s sandbox exit %s stderr=%s",
                    self.agent_id,
                    proc.exit_code,
                    stderr[:2000],
                )
                msg = f"{self.agent_id} subprocess failed with exit {proc.exit_code}"
                raise RuntimeError(msg)
            if stderr:
                logger.warning("%s sandbox stderr: %s", self.agent_id, stderr[:2000])
            return stdout

    @staticmethod
    def parse_json_stdout(stdout: str) -> list[ResearchFinding]:
        """Expect last non-empty line to be a JSON array of finding objects."""
        lines = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
        if not lines:
            return []
        payload = lines[-1]
        data = json.loads(payload)
        if isinstance(data, dict):
            return [ResearchFinding.model_validate(data)]
        if isinstance(data, list):
            return [ResearchFinding.model_validate(item) for item in data]
        return []
