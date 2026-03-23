"""Job postings saved per application context; grouped view of generated docs."""

from fastapi import APIRouter, HTTPException

from app.weaviate_client import (
    get_client,
    ensure_schema,
    get_job_applications_tree,
    delete_job_posting_cascade,
)

router = APIRouter(prefix="/job-postings", tags=["job-postings"])


@router.get("/tree")
async def job_applications_tree():
    """All job postings with nested generated resumes and cover letters."""
    client = get_client()
    ensure_schema(client)
    return get_job_applications_tree(client)


@router.delete("/{job_id}")
async def delete_job_posting(job_id: str):
    """Delete one job posting and all resumes/cover letters linked to it."""
    client = get_client()
    ensure_schema(client)
    ok = delete_job_posting_cascade(client, job_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Job posting not found.")
    return {"message": "Job posting and linked generated documents deleted."}
