"""Experience and cover letter sample upload + retrieval."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.embeddings import embed_query, embed_texts
from app.services.experience_export import build_experience_export_payload
from app.weaviate_client import (
    get_client,
    ensure_schema,
    index_experience,
    update_experience,
    index_cover_letter_sample,
    hybrid_search_experience,
    get_all_experiences,
    enrich_experiences_with_testimonials,
    experience_exists,
    index_testimonial,
    fetch_testimonial,
    delete_testimonial,
    get_all_cover_letter_samples,
    get_cover_letter_samples_with_ids,
    delete_experience,
    delete_cover_letter_sample,
    EXPERIENCE_TYPES,
)

router = APIRouter(prefix="/experience", tags=["experience"])


class AddExperienceBody(BaseModel):
    content: str
    title: str = ""
    company: str = ""
    dates: str = ""
    type: str = "job"  # job | project | competition | certificate | education | other
    skills: list[str] = []  # list of tags: tools, languages, concepts
    profile_ids: list[str] = []  # CareerProfile UUIDs; empty = global (all profiles)


@router.get("/types")
async def list_experience_types():
    """Return allowed experience types for the dropdown."""
    return {"types": list(EXPERIENCE_TYPES)}


@router.post("/add")
async def add_experience(body: AddExperienceBody):
    """Add one experience entry. Content is embedded and stored in Weaviate."""
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="content is required")
    exp_type = body.type.lower() if body.type else "job"
    if exp_type not in EXPERIENCE_TYPES:
        exp_type = "other"
    client = get_client()
    ensure_schema(client)
    vectors = await embed_texts([body.content])
    uid = index_experience(
        client,
        body.content,
        vectors[0],
        title=body.title,
        company=body.company,
        dates=body.dates,
        experience_type=exp_type,
        skills=body.skills,
        profile_ids=body.profile_ids,
    )
    return {"id": uid, "message": "Experience added."}


class AddFromTextBody(BaseModel):
    raw_text: str
    profile_ids: list[str] = []


class AddManyFromTextBody(BaseModel):
    raw_text: str
    profile_ids: list[str] = []


@router.post("/add-many-from-text")
async def add_many_experiences_from_text(body: AddManyFromTextBody):
    """Detect how many experiences are in the text, segment it, extract each with the single-experience agent, and add all to the dataset."""
    if not body.raw_text.strip():
        raise HTTPException(status_code=400, detail="raw_text is required")
    import asyncio
    from app.services.experience_multi import segment_and_extract_many

    loop = asyncio.get_event_loop()
    extracted_list = await loop.run_in_executor(None, lambda: segment_and_extract_many(body.raw_text))
    if not extracted_list:
        return {"added": 0, "message": "No experiences found.", "experiences": []}

    client = get_client()
    ensure_schema(client)
    added = []
    for ex in extracted_list:
        content = ex.pop("_content_for_embed", None) or ex.get("content", "") or body.raw_text[:10000]
        vectors = await embed_texts([content])
        uid = index_experience(
            client,
            content,
            vectors[0],
            title=ex.get("title", ""),
            company=ex.get("company", ""),
            dates=ex.get("dates", ""),
            experience_type=ex.get("type", "job"),
            skills=ex.get("skills", []),
            profile_ids=body.profile_ids,
        )
        added.append({"id": uid, "extracted": ex})
    return {
        "added": len(added),
        "message": f"Added {len(added)} experience(s).",
        "experiences": added,
    }


@router.post("/add-from-text")
async def add_experience_from_text(body: AddFromTextBody):
    """Parse free-form experience text with a DSPy agent, then store the extracted fields (including skills)."""
    if not body.raw_text.strip():
        raise HTTPException(status_code=400, detail="raw_text is required")
    import asyncio
    from app.services.experience_extractor import extract_experience

    loop = asyncio.get_event_loop()
    extracted = await loop.run_in_executor(None, lambda: extract_experience(body.raw_text))
    client = get_client()
    ensure_schema(client)
    vectors = await embed_texts([extracted["content"] or body.raw_text[:10000]])
    uid = index_experience(
        client,
        extracted["content"] or body.raw_text[:10000],
        vectors[0],
        title=extracted["title"],
        company=extracted["company"],
        dates=extracted["dates"],
        experience_type=extracted["type"],
        skills=extracted["skills"],
        profile_ids=body.profile_ids,
    )
    return {
        "id": uid,
        "message": "Experience added from free-form text.",
        "extracted": extracted,
    }


@router.put("/{experience_id}")
async def replace_experience(experience_id: str, body: AddExperienceBody):
    """Update an existing experience in place (re-embeds content for search)."""
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="content is required")
    exp_type = body.type.lower() if body.type else "job"
    if exp_type not in EXPERIENCE_TYPES:
        exp_type = "other"
    client = get_client()
    ensure_schema(client)
    vectors = await embed_texts([body.content])
    ok = update_experience(
        client,
        experience_id,
        body.content,
        vectors[0],
        title=body.title,
        company=body.company,
        dates=body.dates,
        experience_type=exp_type,
        skills=body.skills,
        profile_ids=body.profile_ids,
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Experience not found or could not be updated.")
    return {"id": experience_id, "message": "Experience updated."}


@router.delete("/{experience_id}")
async def remove_experience(experience_id: str):
    """Delete one experience by ID."""
    client = get_client()
    ensure_schema(client)
    ok = delete_experience(client, experience_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Experience not found or already deleted.")
    return {"message": "Experience deleted."}


class AddTestimonialBody(BaseModel):
    """Recommendation or quote tied to one experience (e.g. manager, client, professor)."""

    quote: str
    author: str = ""
    author_title: str = ""  # e.g. "Engineering Manager", "PI"


@router.post("/{experience_id}/testimonials")
async def add_testimonial(experience_id: str, body: AddTestimonialBody):
    """Attach a testimonial to an experience."""
    if not body.quote.strip():
        raise HTTPException(status_code=400, detail="quote is required")
    client = get_client()
    ensure_schema(client)
    if not experience_exists(client, experience_id):
        raise HTTPException(status_code=404, detail="Experience not found.")
    embed_parts = [body.quote.strip()]
    if body.author.strip():
        embed_parts.append(f"— {body.author.strip()}")
    if body.author_title.strip():
        embed_parts.append(f"({body.author_title.strip()})")
    embed_text = "\n".join(embed_parts)
    vectors = await embed_texts([embed_text])
    tid = index_testimonial(
        client,
        experience_id,
        body.quote.strip(),
        vectors[0],
        author=body.author.strip(),
        author_title=body.author_title.strip(),
    )
    return {"id": tid, "message": "Testimonial added."}


@router.delete("/{experience_id}/testimonials/{testimonial_id}")
async def remove_testimonial(experience_id: str, testimonial_id: str):
    """Delete a testimonial; must belong to the given experience."""
    client = get_client()
    ensure_schema(client)
    row = fetch_testimonial(client, testimonial_id)
    if not row:
        raise HTTPException(status_code=404, detail="Testimonial not found.")
    if row.get("experience_id") != experience_id:
        raise HTTPException(status_code=404, detail="Testimonial not found for this experience.")
    ok = delete_testimonial(client, testimonial_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Testimonial could not be deleted.")
    return {"message": "Testimonial deleted."}


class AddCoverLetterSampleBody(BaseModel):
    content: str


@router.post("/cover-letter-sample/add")
async def add_cover_letter_sample(body: AddCoverLetterSampleBody):
    """Add a past cover letter for tone-of-voice cloning (optional)."""
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="content is required")
    client = get_client()
    ensure_schema(client)
    vectors = await embed_texts([body.content])
    uid = index_cover_letter_sample(client, body.content, vectors[0])
    return {"id": uid, "message": "Cover letter sample added."}


@router.get("/search")
async def search_experience(
    query: str,
    top_k: int = 10,
    alpha: float = 0.7,
    profile_id: Optional[str] = None,
):
    """Hybrid (70% vector, 30% BM25) search over experiences."""
    if not query.strip():
        raise HTTPException(status_code=400, detail="query is required")
    client = get_client()
    ensure_schema(client)
    query_vector = await embed_query(query)
    results = hybrid_search_experience(
        client,
        query,
        query_vector,
        limit=top_k,
        alpha=alpha,
        profile_id=profile_id,
    )
    return {"results": results}


@router.get("/export")
async def export_experiences_json():
    """Download a JSON backup of all career profiles, experiences, and linked testimonials."""
    payload = build_experience_export_payload()
    return JSONResponse(
        content=payload,
        headers={
            "Content-Disposition": 'attachment; filename="ressist-experiences-backup.json"',
        },
    )


@router.get("/all")
async def list_all_experiences(profile_id: Optional[str] = None):
    """Return experience entries (optional ``profile_id`` filters the list for dashboards)."""
    client = get_client()
    ensure_schema(client)
    items = get_all_experiences(client, profile_id=profile_id)
    enrich_experiences_with_testimonials(client, items)
    return {"experiences": items}


@router.get("/cover-letter-samples")
async def list_cover_letter_samples():
    """Return all cover letter samples (for tone)."""
    client = get_client()
    ensure_schema(client)
    samples = get_all_cover_letter_samples(client)
    return {"samples": samples}


@router.get("/cover-letter-samples/full")
async def list_cover_letter_samples_full():
    """Return all cover letter samples with IDs for dashboard view/delete."""
    client = get_client()
    ensure_schema(client)
    samples = get_cover_letter_samples_with_ids(client)
    return {"samples": samples}


@router.delete("/cover-letter-sample/{sample_id}")
async def remove_cover_letter_sample(sample_id: str):
    """Delete one cover letter sample by ID."""
    client = get_client()
    ensure_schema(client)
    ok = delete_cover_letter_sample(client, sample_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Cover letter sample not found or already deleted.")
    return {"message": "Cover letter sample deleted."}
