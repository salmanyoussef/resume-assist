"""Resume generation endpoint (DSPy RLM)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.embeddings import embed_texts
from app.job_context import (
    build_job_prompt_for_llm,
    build_retrieval_query,
    has_any_job_input,
)
from app.services.resume_rlm import generate_resume
from app.weaviate_client import (
    get_client,
    ensure_schema,
    index_job_posting,
    index_generated_resume,
)

router = APIRouter(prefix="/resume", tags=["resume"])


class ResumeRequest(BaseModel):
    job_posting: str = ""
    job_title: str = ""
    organization_info: str = ""
    summary: str = ""
    skills: str = ""
    education: str = ""
    profile_id: str = ""


class ResumeResponse(BaseModel):
    resume_text: str
    resume_id: str | None = None
    job_posting_id: str | None = None


@router.post("/generate", response_model=ResumeResponse)
async def generate(request: ResumeRequest):
    """Generate a tailored resume using RLM (explores full profile, can use top-k RAG)."""
    if not has_any_job_input(request.job_title, request.job_posting):
        raise HTTPException(
            status_code=400,
            detail="Provide a job description and/or a job title.",
        )
    try:
        prof = (request.profile_id or "").strip() or None
        text = await generate_resume(
            request.job_posting,
            job_title=request.job_title,
            organization_info=request.organization_info,
            summary=request.summary,
            skills=request.skills,
            education=request.education,
            profile_id=prof,
        )
        client = get_client()
        ensure_schema(client)
        vec = await embed_texts([text])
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
        vec_job = await embed_texts([rq.strip() or job_snapshot])
        job_posting_id = index_job_posting(
            client,
            vector=vec_job[0],
            job_title=request.job_title,
            job_description=request.job_posting,
            organization_info=request.organization_info,
            snapshot=job_snapshot,
        )
        resume_id = index_generated_resume(
            client,
            content=text,
            vector=vec[0],
            job_posting=job_snapshot,
            job_posting_id=job_posting_id,
        )
        return ResumeResponse(
            resume_text=text,
            resume_id=resume_id,
            job_posting_id=job_posting_id,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
