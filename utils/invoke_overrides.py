"""Merge Tensorlake HTTP/cron JSON body into Settings (whitelist only)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from config import Settings

logger = logging.getLogger(__name__)

_ALLOWED_KEYS = frozenset({"research_topic", "enable_nia_deep"})


def _coerce_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def apply_invoke_body_overrides(
    base: Settings,
    body: dict[str, Any] | None,
) -> tuple[Settings, dict[str, Any]]:
    """
    Apply only whitelisted keys from the platform JSON body for this invocation.

    Returns ``(settings, applied)`` where ``applied`` is a small dict echoed in the HTTP
    response (unknown body keys are ignored).
    """
    if not body or not isinstance(body, dict):
        return base, {}

    unknown = set(body) - _ALLOWED_KEYS
    if unknown:
        logger.debug("Invoke body ignored unknown keys: %s", sorted(unknown))

    updates: dict[str, Any] = {}
    applied: dict[str, Any] = {}

    if "research_topic" in body and body["research_topic"] is not None:
        updates["research_topic"] = str(body["research_topic"]).strip()
        applied["research_topic"] = updates["research_topic"]

    if "enable_nia_deep" in body and body["enable_nia_deep"] is not None:
        updates["enable_nia_deep"] = _coerce_bool(body["enable_nia_deep"])
        applied["enable_nia_deep"] = updates["enable_nia_deep"]

    if not updates:
        return base, {}

    merged = base.model_copy(update=updates)
    logger.info("Invoke body overrides applied: %s", applied)
    return merged, applied
