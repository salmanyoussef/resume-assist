"""Resume generation using DSPy RLM: explore full profile, use RAG tool for top-k, produce tailored resume."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from app.config import settings
from app.embeddings import embed_query_sync
from app.job_context import build_job_prompt_for_llm, build_retrieval_query
from app.services.dspy_debug import log_lm_history, log_rlm_trajectory
from app.services.rlm_params import RLMRuntimeParams, resolve_rlm_runtime_params
from app.weaviate_client import (
    get_client,
    ensure_schema,
    hybrid_search_experience,
    get_all_experiences,
    enrich_experiences_with_testimonials,
    fetch_profile,
)


def _make_retrieve_tool(
    retrieval_query: str,
    rlm_params: RLMRuntimeParams,
    profile_id: str | None = None,
):
    """Build a sync tool that the RLM can call from the REPL to get top-k experiences for a query."""
    min_k = max(1, int(rlm_params.retrieval_min_k))
    max_k = max(min_k, int(rlm_params.retrieval_max_k))

    def retrieve_top_k_experiences(query: str, k: int = 20) -> str:
        """Retrieve ranked experiences (hybrid search + type weighting: jobs/projects over certificates).

        The argument `k` is clamped to a configured minimum and maximum so the model cannot
        retrieve too few items. Call this tool multiple times with different queries (skills,
        domain, leadership, client types) when the candidate has many roles.

        Returns JSON: list of objects with content, title, company, dates, type, skills,
        and testimonials (list of {content, author, author_title}) when present.
        """

        try:
            k_int = int(k)
        except (TypeError, ValueError):
            k_int = min_k
        k_int = max(min_k, min(k_int, max_k))

        query_vector = embed_query_sync(query)
        client = get_client()
        ensure_schema(client)
        results = hybrid_search_experience(
            client,
            query,
            query_vector,
            limit=k_int,
            alpha=0.7,
            profile_id=profile_id,
        )
        return json.dumps(
            [
                {
                    "content": r["content"],
                    "title": r["title"],
                    "company": r["company"],
                    "dates": r["dates"],
                    "type": r.get("type", "job"),
                    "skills": r.get("skills", []),
                    "testimonials": r.get("testimonials") or [],
                }
                for r in results
            ]
        )

    return retrieve_top_k_experiences


def _profile_context(experiences: list[dict[str, Any]], summary: str = "", skills: str = "", education: str = "") -> str:
    """Build the profile context string for the RLM (variable space)."""
    parts = []
    if summary:
        parts.append("## Candidate summary\n" + summary)
    if skills:
        parts.append("## Skills / technologies\n" + skills)
    if education:
        parts.append("## Education\n" + education)
    parts.append(
        "## All experience entries (full list)\n"
        "Use `retrieve_top_k_experiences(query, k)` to pull job-relevant subsets. "
        "For large freelance histories, issue several retrievals with different queries; "
        "synthesize across results instead of relying on a single call."
    )
    for i, ex in enumerate(experiences, 1):
        exp_type = ex.get("type") or "job"
        title = ex.get("title") or "Role"
        company = ex.get("company") or ""
        dates = ex.get("dates") or ""
        content = ex.get("content", "")
        skills = ex.get("skills") or []
        skill_str = f" Skills: {', '.join(skills)}" if skills else ""
        block = (
            f"[{i}] [{exp_type}] {title}"
            + (f" at {company}" if company else "")
            + (f" ({dates})" if dates else "")
            + skill_str
            + f"\n{content}"
        )
        testimonials = ex.get("testimonials") or []
        if testimonials:
            tlines = []
            for t in testimonials:
                q = (t.get("content") or "").strip()
                if not q:
                    continue
                au = (t.get("author") or "").strip()
                at = (t.get("author_title") or "").strip()
                who_bits = []
                if au:
                    who_bits.append(au)
                if at:
                    who_bits.append(at)
                who = f" — {', '.join(who_bits)}" if who_bits else ""
                tlines.append(f'  Testimonial: "{q}"{who}')
            if tlines:
                block += "\n" + "\n".join(tlines)
        parts.append(block)
    return "\n\n".join(parts)


def generate_resume_sync(
    job_posting: str,
    job_title: str = "",
    organization_info: str = "",
    summary: str = "",
    skills: str = "",
    education: str = "",
    profile_id: str | None = None,
) -> str:
    """
    Generate a tailored resume using DSPy RLM. The RLM receives full profile in context
    and can call retrieve_top_k_experiences(query, k) to pull job-relevant experiences.
    """
    import dspy

    client = get_client()
    ensure_schema(client)
    experiences = get_all_experiences(client, profile_id=profile_id)
    enrich_experiences_with_testimonials(client, experiences)

    rlm_params = resolve_rlm_runtime_params(
        experiences,
        job_posting=job_posting,
        job_title=job_title,
        organization_info=organization_info,
    )
    if settings.dspy_log_history or settings.dspy_log_rlm_trajectory:
        print(
            f"[rlm_params:{rlm_params.source}] min_k={rlm_params.retrieval_min_k} "
            f"max_k={rlm_params.retrieval_max_k} iterations={rlm_params.max_iterations} "
            f"llm_calls={rlm_params.max_llm_calls}"
        )

    retrieval_guidance = (
        "## Retrieval policy (mandatory)\n"
        f"- Each `retrieve_top_k_experiences` call returns between **{rlm_params.retrieval_min_k}** and "
        f"**{rlm_params.retrieval_max_k}** items (your `k` is clamped).\n"
        "- For broad job descriptions or many past contracts, call the tool **more than once** with different "
        "queries; do **not** write the full resume from one narrow retrieval.\n"
        "- Prefer inclusive queries so strong **job** and **project** entries surface; certificates appear when relevant.\n\n"
    )
    professional_framing = (
        "## Resume wording (mandatory)\n"
        "Do not use the words **intern** or **internship** in the final resume. "
        "When source material used those titles, describe the employer, scope, tools, and outcomes—what the candidate "
        "actually did—without repeating junior/trainee labels. Avoid phrasing that sounds inexperienced. "
        "Do not fabricate senior titles; stay truthful to companies, dates, and facts from the profile and retrievals.\n\n"
    )
    active_lane = ""
    if profile_id and str(profile_id).strip():
        prow = fetch_profile(client, str(profile_id).strip())
        if prow:
            pn = (prow.get("name") or "Career profile").strip()
            pd = (prow.get("description") or "").strip()
            active_lane = (
                f"## Active career profile: {pn}\n"
                "When choosing what to emphasize, bias toward this persona and the experiences shown below.\n"
                + (f"\n{pd}\n\n" if pd else "\n")
            )
    profile = retrieval_guidance + professional_framing + active_lane + _profile_context(
        experiences, summary=summary, skills=skills, education=education
    )
    retrieval_seed = build_retrieval_query(
        job_title=job_title,
        job_posting=job_posting,
        organization_info=organization_info,
    )
    retrieve_tool = _make_retrieve_tool(retrieval_seed, rlm_params, profile_id=profile_id)

    # Configure LM (OpenAI)
    lm = dspy.LM(
        f"openai/{settings.openai_model}",
        api_key=settings.openai_api_key,
    )
    dspy.configure(lm=lm)

    rlm = dspy.RLM(
        "profile_data, job_posting -> resume_text",
        max_iterations=rlm_params.max_iterations,
        max_llm_calls=rlm_params.max_llm_calls,
        tools=[retrieve_tool],
        verbose=False,
    )

    job_context = build_job_prompt_for_llm(
        job_title=job_title,
        job_posting=job_posting,
        organization_info=organization_info,
    )
    result = rlm(
        profile_data=profile,
        job_posting=job_context,
    )
    log_lm_history(lm, "generate_resume_sync")
    log_rlm_trajectory(result, "generate_resume_sync")
    return getattr(result, "resume_text", "") or str(result)


async def generate_resume(
    job_posting: str,
    job_title: str = "",
    organization_info: str = "",
    summary: str = "",
    skills: str = "",
    education: str = "",
    profile_id: str | None = None,
) -> str:
    """Async wrapper: run RLM in thread pool to avoid blocking."""
    import asyncio

    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None,
        lambda: generate_resume_sync(
            job_posting,
            job_title=job_title,
            organization_info=organization_info,
            summary=summary,
            skills=skills,
            education=education,
            profile_id=profile_id,
        ),
    )
