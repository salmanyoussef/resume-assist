"""Normalize job title, description, and optional organization/client context for RAG + LLM prompts."""

from __future__ import annotations


def has_any_job_input(job_title: str = "", job_posting: str = "") -> bool:
    return bool((job_title or "").strip() or (job_posting or "").strip())


def build_retrieval_query(job_title: str = "", job_posting: str = "", organization_info: str = "") -> str:
    """
    Single string for hybrid search / embeddings: title + description + org hints.
    """
    parts: list[str] = []
    t = (job_title or "").strip()
    d = (job_posting or "").strip()
    o = (organization_info or "").strip()
    if t:
        parts.append(f"Job title: {t}")
    if d:
        parts.append(d)
    if o:
        parts.append(f"Organization / client context:\n{o}")
    return "\n\n".join(parts).strip()


def build_job_prompt_for_llm(job_title: str = "", job_posting: str = "", organization_info: str = "") -> str:
    """
    Markdown sections for cover letter, resume RLM, and stored history snapshots.
    """
    blocks: list[str] = []
    t = (job_title or "").strip()
    d = (job_posting or "").strip()
    o = (organization_info or "").strip()

    if t:
        blocks.append(f"## Job title\n\n{t}\n")
    blocks.append(f"## Job description\n\n{d if d else '(Not provided — infer what you can from the title and organization context, if any.)'}\n")
    if o:
        blocks.append(
            "## Organization / client information\n\n"
            f"{o}\n\n"
            "_Optional context only (e.g. company size, platform spend, engagement patterns on job boards). "
            "Use it to calibrate tone or fit when helpful; do not invent facts not implied here. "
            "Role requirements still come primarily from the job description._\n"
        )
    return "\n".join(blocks).strip()
