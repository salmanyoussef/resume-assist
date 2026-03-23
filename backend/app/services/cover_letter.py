"""Cover letter generation: top-k relevant experience + optional tone from samples."""

from __future__ import annotations

import asyncio
import threading

from app.config import settings

_openai_chat_lock = threading.Lock()
_openai_chat = None


def _get_openai_chat():
    """Reuse AsyncOpenAI for chat completions (cover letters)."""
    global _openai_chat
    with _openai_chat_lock:
        if _openai_chat is None:
            from openai import AsyncOpenAI

            _openai_chat = AsyncOpenAI(api_key=settings.openai_api_key)
        return _openai_chat
from app.embeddings import embed_query
from app.job_context import build_job_prompt_for_llm, build_retrieval_query
from app.weaviate_client import (
    get_client,
    ensure_schema,
    hybrid_search_experience,
    get_all_cover_letter_samples,
    fetch_profile,
)


async def get_relevant_experiences(
    retrieval_query: str,
    top_k: int = 10,
    alpha: float = 0.7,
    profile_id: str | None = None,
) -> list[dict]:
    """Retrieve top-k experiences via hybrid search (70% vector, 30% BM25)."""
    client = get_client()
    ensure_schema(client)
    query_vector = await embed_query(retrieval_query)
    return hybrid_search_experience(
        client,
        retrieval_query,
        query_vector,
        limit=top_k,
        alpha=alpha,
        profile_id=profile_id,
    )


async def get_tone_samples() -> list[str]:
    """Get all uploaded cover letter samples for tone."""
    client = get_client()
    return get_all_cover_letter_samples(client)


def _format_experiences(experiences: list[dict]) -> str:
    parts = []
    for i, ex in enumerate(experiences, 1):
        title = ex.get("title") or "Role"
        company = ex.get("company") or ""
        dates = ex.get("dates") or ""
        content = ex.get("content", "")
        skills = ex.get("skills") or []
        skill_str = f" Skills: {', '.join(skills)}" if skills else ""
        block = (
            f"[{i}] {title}"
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


async def generate_cover_letter(
    job_posting: str,
    job_title: str = "",
    organization_info: str = "",
    top_k: int = 10,
    use_tone: bool = True,
    profile_id: str | None = None,
) -> str:
    """Generate a cover letter using top-k experiences and optionally user's tone from samples."""
    retrieval_query = build_retrieval_query(
        job_title=job_title,
        job_posting=job_posting,
        organization_info=organization_info,
    )
    job_block = build_job_prompt_for_llm(
        job_title=job_title,
        job_posting=job_posting,
        organization_info=organization_info,
    )
    if use_tone:
        experiences, tone_samples = await asyncio.gather(
            get_relevant_experiences(retrieval_query, top_k=top_k, profile_id=profile_id),
            get_tone_samples(),
        )
    else:
        experiences = await get_relevant_experiences(
            retrieval_query, top_k=top_k, profile_id=profile_id
        )
        tone_samples = []

    profile_hint = ""
    if profile_id and str(profile_id).strip():
        c = get_client()
        ensure_schema(c)
        prow = fetch_profile(c, str(profile_id).strip())
        if prow:
            pn = (prow.get("name") or "").strip()
            pd = (prow.get("description") or "").strip()
            profile_hint = (
                "\n\n## Persona focus\n"
                f"The candidate is presenting primarily as: **{pn}**.\n"
                + (f"{pd}\n" if pd else "")
            )

    experiences_text = _format_experiences(experiences)
    tone_instruction = ""
    if tone_samples:
        tone_instruction = (
            "\n\n## Writing style / tone\n"
            "The candidate has provided the following past cover letter(s). Match their tone and style (formal/informal, phrasing, structure) while writing the new letter:\n\n"
            + "\n---\n".join(tone_samples[:3])  # cap at 3 samples to avoid token overflow
        )

    seniority_framing = (
        "Professional framing (mandatory): "
        "Do not use the words **intern**, **internship**, or close variants anywhere in the letter. "
        "Avoid phrasing that signals youth, trainee status, or lack of experience (e.g. "
        "\"just starting out\", \"eager to learn the basics\", \"looking to get my foot in the door\"). "
        "Write as a capable professional. When source experience titles or bullets imply a junior or intern role, "
        "do **not** repeat that label: describe the employer, the team or domain, and **concrete work, tools, and outcomes** "
        "the candidate delivered—same facts, stronger framing. Do not invent senior job titles or employers; "
        "stay truthful to company, dates, technologies, and achievements from the supplied text only."
    )

    system = (
        "You are an expert at writing compelling, tailored cover letters. "
        "Use ONLY the candidate's relevant experience listed below. Do not invent roles, companies, or skills. "
        "Some entries may include verified-style testimonials (quoted endorsements); you may weave them in sparingly "
        "when they strengthen fit—never invent quotes. "
        f"{seniority_framing} "
        "Keep the letter concise (under 400 words unless the job demands more). "
        "Address the job posting directly and highlight the most relevant achievements."
    )
    user = (
        "## Target role / job posting\n\n"
        f"{job_block}\n"
        f"{profile_hint}\n"
        "## Framing rules (follow strictly)\n\n"
        "- Never use **intern** / **internship** in the letter.\n"
        "- Do not sound junior or inexperienced; emphasize **what you did**, **how**, and **impact**.\n"
        "- If an experience line in the data uses those words, paraphrase to **role-at-company + contributions** only.\n\n"
        "## Candidate's relevant experience (use only these)\n\n"
        f"{experiences_text}"
        f"{tone_instruction}\n\n"
        "Write a single cover letter tailored to this job. Output only the letter, no preamble."
    )

    client = _get_openai_chat()
    resp = await client.chat.completions.create(
        model=settings.openai_model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    return resp.choices[0].message.content or ""
