"""
Dynamic RLM budgets: retrieval k-bounds, iterations, and LLM call caps.

Modes (``RLM_PARAMS_MODE`` in .env):
- **fixed** — use ``RLM_RETRIEVAL_MIN_K`` / ``MAX_K`` / ``RLM_MAX_*`` verbatim.
- **heuristic** — derive from experience count, type mix, and job-text size (no extra API call).
- **agent** — small JSON-hungry LLM call proposes values; clamped to safe bounds (fallback: heuristic).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from app.config import settings


@dataclass(frozen=True)
class RLMRuntimeParams:
    retrieval_min_k: int
    retrieval_max_k: int
    max_iterations: int
    max_llm_calls: int
    source: str  # "fixed" | "heuristic" | "agent" | "agent_fallback"


# Hard safety rails (even agent cannot exceed)
_SAFE = {
    "min_k_low": 6,
    "min_k_high": 22,
    "max_k_low": 12,
    "max_k_high": 36,
    "iter_low": 10,
    "iter_high": 28,
    "calls_low": 20,
    "calls_high": 52,
}


def _clamp_params(
    min_k: int,
    max_k: int,
    iterations: int,
    llm_calls: int,
    source: str,
) -> RLMRuntimeParams:
    min_k = max(_SAFE["min_k_low"], min(int(min_k), _SAFE["min_k_high"]))
    max_k = max(_SAFE["max_k_low"], min(int(max_k), _SAFE["max_k_high"]))
    max_k = max(max_k, min_k)
    max_k = min(max_k, _SAFE["max_k_high"])

    it = max(_SAFE["iter_low"], min(int(iterations), _SAFE["iter_high"]))
    calls = max(_SAFE["calls_low"], min(int(llm_calls), _SAFE["calls_high"]))
    calls = max(calls, it + 4)
    return RLMRuntimeParams(
        retrieval_min_k=min_k,
        retrieval_max_k=max_k,
        max_iterations=it,
        max_llm_calls=calls,
        source=source,
    )


def fixed_params_from_env() -> RLMRuntimeParams:
    """Use .env values literally (no safety shrinking), only ensure max_k >= min_k."""
    min_k = max(1, int(settings.rlm_retrieval_min_k))
    max_k = max(min_k, int(settings.rlm_retrieval_max_k))
    it = max(1, int(settings.rlm_max_iterations))
    calls = max(int(settings.rlm_max_llm_calls), it + 2)
    return RLMRuntimeParams(
        retrieval_min_k=min_k,
        retrieval_max_k=max_k,
        max_iterations=it,
        max_llm_calls=calls,
        source="fixed",
    )


def _histogram_types(experiences: list[dict[str, Any]]) -> dict[str, int]:
    h: dict[str, int] = {}
    for ex in experiences:
        t = (ex.get("type") or "job").lower().strip()
        h[t] = h.get(t, 0) + 1
    return h


def heuristic_rlm_params(
    experiences: list[dict[str, Any]],
    job_posting: str = "",
    job_title: str = "",
    organization_info: str = "",
) -> RLMRuntimeParams:
    n = len(experiences)
    by_type = _histogram_types(experiences)
    job_like = by_type.get("job", 0) + by_type.get("project", 0)
    job_chars = len(job_posting or "") + len(job_title or "") + len(organization_info or "")

    freelance_ratio = job_like / max(n, 1) if n else 0.0

    if n <= 0:
        min_k, max_k, it, calls = 10, 18, 14, 28
    elif n <= 10:
        min_k = max(8, min(n + 2, 14))
        max_k = max(min_k + 4, min(n + 8, 22))
        it, calls = 14, 30
    elif n <= 30:
        min_k, max_k = 13, 25
        it, calls = 18, 34
    elif n <= 70:
        min_k, max_k = 15, 29
        it, calls = 20, 38
    else:
        min_k, max_k = 17, 32
        it, calls = 22, 44

    if freelance_ratio >= 0.55 and n >= 12:
        min_k += 2
        max_k += 3
        it += 2
        calls += 6

    if n >= 25:
        boost = int(math.log2(n / 25) + 1) if n > 25 else 0
        max_k = min(max_k + boost * 2, _SAFE["max_k_high"])
        it = min(it + boost, _SAFE["iter_high"])
        calls = min(calls + boost * 4, _SAFE["calls_high"])

    if job_chars > 4500:
        it += 1
        calls += 4
    elif job_chars < 400 and n > 5:
        it = max(it - 1, _SAFE["iter_low"])
        calls = max(calls - 4, _SAFE["calls_low"])

    return _clamp_params(min_k, max_k, it, calls, "heuristic")


def agent_rlm_params(
    experiences: list[dict[str, Any]],
    job_posting: str = "",
    job_title: str = "",
    organization_info: str = "",
) -> RLMRuntimeParams:
    """LLM proposes budgets from a tiny summary; on failure uses heuristic."""
    fallback = heuristic_rlm_params(
        experiences, job_posting=job_posting, job_title=job_title, organization_info=organization_info
    )
    if not settings.openai_api_key:
        return RLMRuntimeParams(
            retrieval_min_k=fallback.retrieval_min_k,
            retrieval_max_k=fallback.retrieval_max_k,
            max_iterations=fallback.max_iterations,
            max_llm_calls=fallback.max_llm_calls,
            source="agent_fallback",
        )

    by_type = _histogram_types(experiences)
    n_exp = len(experiences)
    avg_len = (
        sum(len((ex.get("content") or "")) for ex in experiences) // n_exp if n_exp else 0
    )

    snapshot = {
        "experience_count": len(experiences),
        "types": by_type,
        "avg_content_chars": avg_len,
        "job_title_chars": len(job_title or ""),
        "job_posting_chars": len(job_posting or ""),
        "organization_chars": len(organization_info or ""),
        "task": "Pick RLM retrieval/tool budgets for resume generation.",
        "constraints": (
            "Return JSON only with integer keys: retrieval_min_k, retrieval_max_k, "
            "max_iterations, max_llm_calls. The resume agent uses hybrid search over many "
            "experiences; freelancers with many short jobs need higher k and more iterations."
        ),
    }

    try:
        from openai import OpenAI

        model = (settings.rlm_params_agent_model or settings.openai_model).strip()
        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You output only compact JSON for Ressist resume RLM limits. "
                        "Be conservative with llm_calls vs iterations (each iteration may use multiple LLM calls)."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(snapshot),
                },
            ],
            temperature=0.2,
            max_tokens=180,
        )
        text = resp.choices[0].message.content or "{}"
        data = json.loads(text)
        min_k = int(data.get("retrieval_min_k", fallback.retrieval_min_k))
        max_k = int(data.get("retrieval_max_k", fallback.retrieval_max_k))
        it = int(data.get("max_iterations", fallback.max_iterations))
        calls = int(data.get("max_llm_calls", fallback.max_llm_calls))
        return _clamp_params(min_k, max_k, it, calls, "agent")
    except Exception:
        return RLMRuntimeParams(
            retrieval_min_k=fallback.retrieval_min_k,
            retrieval_max_k=fallback.retrieval_max_k,
            max_iterations=fallback.max_iterations,
            max_llm_calls=fallback.max_llm_calls,
            source="agent_fallback",
        )


def resolve_rlm_runtime_params(
    experiences: list[dict[str, Any]],
    job_posting: str = "",
    job_title: str = "",
    organization_info: str = "",
) -> RLMRuntimeParams:
    mode = (settings.rlm_params_mode or "fixed").lower().strip()
    if mode == "heuristic":
        return heuristic_rlm_params(
            experiences,
            job_posting=job_posting,
            job_title=job_title,
            organization_info=organization_info,
        )
    if mode == "agent":
        return agent_rlm_params(
            experiences,
            job_posting=job_posting,
            job_title=job_title,
            organization_info=organization_info,
        )
    return fixed_params_from_env()
