"""CRUD endpoints for generated resumes and cover letters."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.weaviate_client import (
    get_client,
    ensure_schema,
    get_generated_resumes,
    get_generated_cover_letters,
    update_generated_resume,
    update_generated_cover_letter,
    delete_generated_resume,
    delete_generated_cover_letter,
)

router = APIRouter(prefix="/generated", tags=["generated"])


class UpdateGeneratedBody(BaseModel):
    content: str


@router.get("/resumes")
async def list_resumes():
    client = get_client()
    ensure_schema(client)
    return {"items": get_generated_resumes(client)}


@router.get("/cover-letters")
async def list_cover_letters():
    client = get_client()
    ensure_schema(client)
    return {"items": get_generated_cover_letters(client)}


@router.put("/resume/{resume_id}")
async def update_resume(resume_id: str, body: UpdateGeneratedBody):
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="content is required")
    client = get_client()
    ensure_schema(client)
    ok = update_generated_resume(client, resume_id, body.content)
    if not ok:
        raise HTTPException(status_code=404, detail="Generated resume not found.")
    return {"message": "Generated resume updated."}


@router.put("/cover-letter/{letter_id}")
async def update_cover_letter(letter_id: str, body: UpdateGeneratedBody):
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="content is required")
    client = get_client()
    ensure_schema(client)
    ok = update_generated_cover_letter(client, letter_id, body.content)
    if not ok:
        raise HTTPException(status_code=404, detail="Generated cover letter not found.")
    return {"message": "Generated cover letter updated."}


@router.delete("/resume/{resume_id}")
async def delete_resume(resume_id: str):
    client = get_client()
    ensure_schema(client)
    ok = delete_generated_resume(client, resume_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Generated resume not found.")
    return {"message": "Generated resume deleted."}


@router.delete("/cover-letter/{letter_id}")
async def delete_cover_letter(letter_id: str):
    client = get_client()
    ensure_schema(client)
    ok = delete_generated_cover_letter(client, letter_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Generated cover letter not found.")
    return {"message": "Generated cover letter deleted."}
