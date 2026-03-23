"""Career profiles (personas): AI engineer vs cybersecurity vs tutor, etc."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.embeddings import embed_texts
from app.weaviate_client import (
    get_client,
    ensure_schema,
    index_profile,
    get_all_profiles,
    fetch_profile,
    update_profile_record,
    delete_profile,
)

router = APIRouter(prefix="/profiles", tags=["profiles"])


class ProfileBody(BaseModel):
    name: str
    description: str = ""


class ProfileUpdateBody(BaseModel):
    name: str = ""
    description: str = ""


@router.get("")
async def list_profiles():
    client = get_client()
    ensure_schema(client)
    return {"profiles": get_all_profiles(client)}


@router.post("")
async def create_profile(body: ProfileBody):
    if not body.name.strip():
        raise HTTPException(status_code=400, detail="name is required")
    client = get_client()
    ensure_schema(client)
    embed_src = body.name.strip() + "\n" + (body.description or "").strip()
    vectors = await embed_texts([embed_src or body.name.strip()])
    uid = index_profile(
        client,
        name=body.name.strip(),
        description=(body.description or "").strip(),
        vector=vectors[0],
    )
    return {"id": uid, "message": "Profile created."}


@router.put("/{profile_id}")
async def update_profile(profile_id: str, body: ProfileUpdateBody):
    row = fetch_profile(get_client(), profile_id)
    if not row:
        raise HTTPException(status_code=404, detail="Profile not found.")
    name = body.name.strip() if body.name.strip() else row.get("name", "")
    if not name:
        raise HTTPException(status_code=400, detail="name is required")
    desc = body.description if body.description is not None else row.get("description", "")
    client = get_client()
    ensure_schema(client)
    vectors = await embed_texts([name + "\n" + (desc or "")])
    ok = update_profile_record(client, profile_id, name=name, description=desc or "", vector=vectors[0])
    if not ok:
        raise HTTPException(status_code=400, detail="Could not update profile.")
    return {"id": profile_id, "message": "Profile updated."}


@router.delete("/{profile_id}")
async def remove_profile(profile_id: str):
    client = get_client()
    ensure_schema(client)
    ok = delete_profile(client, profile_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Profile not found or could not be deleted.")
    return {"message": "Profile deleted."}
