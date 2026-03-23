"""Cover letter generation endpoint."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.embeddings import embed_texts
from app.job_context import (
    build_job_prompt_for_llm,
    build_retrieval_query,
    has_any_job_input,
)
from app.services.cover_letter import generate_cover_letter
from app.weaviate_client import (
    get_client,
    ensure_schema,
    index_job_posting,
    index_generated_cover_letter,
)

router = APIRouter(prefix="/cover-letter", tags=["cover-letter"])


class CoverLetterRequest(BaseModel):
    job_posting: str = ""
    job_title: str = ""
    organization_info: str = ""
    top_k: int = 10
    use_tone: bool = True
    profile_id: str = ""


class CoverLetterResponse(BaseModel):
    cover_letter: str
    cover_letter_id: str | None = None
    job_posting_id: str | None = None


@router.post("/generate", response_model=CoverLetterResponse)
async def generate(request: CoverLetterRequest):
    """Generate a tailored cover letter for the given job posting."""
    if not has_any_job_input(request.job_title, request.job_posting):
        raise HTTPException(
            status_code=400,
            detail="Provide a job description and/or a job title.",
        )
    try:
        prof = (request.profile_id or "").strip() or None
        letter = await generate_cover_letter(
            request.job_posting,
            job_title=request.job_title,
            organization_info=request.organization_info,
            top_k=request.top_k,
            use_tone=request.use_tone,
            profile_id=prof,
        )
        client = get_client()
        ensure_schema(client)
        vec = await embed_texts([letter])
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
        letter_id = index_generated_cover_letter(
            client,
            content=letter,
            vector=vec[0],
            job_posting=job_snapshot,
            job_posting_id=job_posting_id,
        )
        return CoverLetterResponse(
            cover_letter=letter,
            cover_letter_id=letter_id,
            job_posting_id=job_posting_id,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
