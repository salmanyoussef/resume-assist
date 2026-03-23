"""Unified generate: job posting in → resume and/or cover letter out."""

import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.embeddings import embed_texts
from app.job_context import (
    build_job_prompt_for_llm,
    build_retrieval_query,
    has_any_job_input,
)
from app.services.cover_letter import generate_cover_letter
from app.services.resume_rlm import generate_resume
from app.weaviate_client import (
    get_client,
    ensure_schema,
    index_job_posting,
    index_generated_resume,
    index_generated_cover_letter,
)

router = APIRouter(prefix="/generate", tags=["generate"])


class GenerateRequest(BaseModel):
    job_posting: str = ""
    job_title: str = ""
    organization_info: str = ""
    want_resume: bool = True
    want_cover_letter: bool = True
    top_k: int = 10
    use_tone: bool = True
    summary: str = ""
    skills: str = ""
    education: str = ""
    profile_id: str = ""  # CareerProfile UUID; empty = all experiences / global


class GenerateResponse(BaseModel):
    resume_text: str | None = None
    cover_letter: str | None = None
    resume_id: str | None = None
    cover_letter_id: str | None = None
    job_posting_id: str | None = None


@router.post("", response_model=GenerateResponse)
async def generate(request: GenerateRequest):
    """Generate resume and/or cover letter for the given job posting. Choose one or both."""
    if not has_any_job_input(request.job_title, request.job_posting):
        raise HTTPException(
            status_code=400,
            detail="Provide a job description and/or a job title.",
        )
    if not request.want_resume and not request.want_cover_letter:
        raise HTTPException(
            status_code=400,
            detail="At least one of want_resume or want_cover_letter must be true.",
        )
    resume_text = None
    cover_letter = None
    resume_id = None
    cover_letter_id = None
    job_posting_id: str | None = None
    prof = (request.profile_id or "").strip() or None
    try:
        if request.want_cover_letter and request.want_resume:
            cover_letter, resume_text = await asyncio.gather(
                generate_cover_letter(
                    request.job_posting,
                    job_title=request.job_title,
                    organization_info=request.organization_info,
                    top_k=request.top_k,
                    use_tone=request.use_tone,
                    profile_id=prof,
                ),
                generate_resume(
                    request.job_posting,
                    job_title=request.job_title,
                    organization_info=request.organization_info,
                    summary=request.summary,
                    skills=request.skills,
                    education=request.education,
                    profile_id=prof,
                ),
            )
        elif request.want_cover_letter:
            cover_letter = await generate_cover_letter(
                request.job_posting,
                job_title=request.job_title,
                organization_info=request.organization_info,
                top_k=request.top_k,
                use_tone=request.use_tone,
                profile_id=prof,
            )
        else:
            resume_text = await generate_resume(
                request.job_posting,
                job_title=request.job_title,
                organization_info=request.organization_info,
                summary=request.summary,
                skills=request.skills,
                education=request.education,
                profile_id=prof,
            )
        # Persist job context + generated outputs (linked by job_posting_id)
        if cover_letter or resume_text:
            client = get_client()
            ensure_schema(client)
            job_snapshot = build_job_prompt_for_llm(
                job_title=request.job_title,
                job_posting=request.job_posting,
                organization_info=request.organization_info,
            )
            rq = build_retrieval_query(
                job_title=request.job_title,
                job_posting=request.job_posting,
                organization_info=request.organization_info,
            )
            vec_job_source = rq.strip() or job_snapshot
            vec_job = await embed_texts([vec_job_source])
            job_posting_id = index_job_posting(
                client,
                vector=vec_job[0],
                job_title=request.job_title,
                job_description=request.job_posting,
                organization_info=request.organization_info,
                snapshot=job_snapshot,
            )
            if cover_letter:
                v = await embed_texts([cover_letter])
                cover_letter_id = index_generated_cover_letter(
                    client,
                    content=cover_letter,
                    vector=v[0],
                    job_posting=job_snapshot,
                    job_posting_id=job_posting_id,
                )
            if resume_text:
                v = await embed_texts([resume_text])
                resume_id = index_generated_resume(
                    client,
                    content=resume_text,
                    vector=v[0],
                    job_posting=job_snapshot,
                    job_posting_id=job_posting_id,
                )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return GenerateResponse(
        resume_text=resume_text,
        cover_letter=cover_letter,
        resume_id=resume_id,
        cover_letter_id=cover_letter_id,
        job_posting_id=job_posting_id,
    )
