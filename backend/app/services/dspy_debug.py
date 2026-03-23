"""Helpers to log DSPy LM history and RLM trajectory."""

from __future__ import annotations

import json
import logging
from typing import Any

from app.config import settings

logger = logging.getLogger("app.dspy")


def log_lm_history(lm: Any, label: str) -> None:
    """Log recent DSPy LM history if enabled via env."""
    if not settings.dspy_log_history:
        return
    n = max(1, int(settings.dspy_log_history_n or 1))
    try:
        # DSPy LM usually provides inspect_history(n=...)
        if hasattr(lm, "inspect_history"):
            rendered = lm.inspect_history(n=n)
            logger.info("DSPY[%s] inspect_history(n=%s):\n%s", label, n, rendered)
            return
        # Fallback to raw history objects
        hist = getattr(lm, "history", [])
        logger.info("DSPY[%s] history tail (%s): %s", label, n, json.dumps(hist[-n:], default=str, indent=2))
    except Exception as exc:
        logger.warning("DSPY[%s] failed to log history: %s", label, exc)


def log_rlm_trajectory(result: Any, label: str) -> None:
    """Log RLM trajectory (reasoning/code/output per step) if enabled."""
    if not settings.dspy_log_rlm_trajectory:
        return
    try:
        traj = getattr(result, "trajectory", None) or []
        logger.info("DSPY[%s] RLM trajectory steps=%s", label, len(traj))
        for i, step in enumerate(traj, 1):
            logger.info(
                "DSPY[%s] step=%s\nreasoning=%s\ncode=\n%s\noutput=\n%s\n",
                label,
                i,
                step.get("reasoning", ""),
                step.get("code", ""),
                step.get("output", ""),
            )
    except Exception as exc:
        logger.warning("DSPY[%s] failed to log RLM trajectory: %s", label, exc)
