"""Weaviate client: schema, index experience/cover letters, hybrid search."""

from __future__ import annotations

import threading
import uuid
from typing import Any
from urllib.parse import urlparse
from datetime import datetime, timezone

import weaviate
from weaviate.classes.config import Configure, DataType, Property
from weaviate.classes.query import HybridFusion

from app.config import settings

# Class names
CLASS_EXPERIENCE = "Experience"
CLASS_PROFILE = "CareerProfile"
CLASS_TESTIMONIAL = "Testimonial"
CLASS_COVER_LETTER_SAMPLE = "CoverLetterSample"
CLASS_JOB_POSTING = "JobPosting"
CLASS_GENERATED_RESUME = "GeneratedResume"
CLASS_GENERATED_COVER_LETTER = "GeneratedCoverLetter"

# Experience types for the unified experience DB
EXPERIENCE_TYPES = ("job", "project", "competition", "certificate", "education", "other")


def _normalize_profile_ids(raw: list[str] | None) -> list[str]:
    """Deduplicated non-empty profile UUID strings."""
    if not raw:
        return []
    out: list[str] = []
    for x in raw:
        s = str(x).strip()
        if s and s not in out:
            out.append(s)
    return out


def experience_matches_profile(ex: dict[str, Any], profile_id: str | None) -> bool:
    """If ``profile_id`` is set, keep rows with that id in ``profile_ids`` or global rows (no / empty tags)."""
    if not profile_id or not str(profile_id).strip():
        return True
    pid = str(profile_id).strip()
    pids = ex.get("profile_ids")
    if not isinstance(pids, list) or len(pids) == 0:
        return True
    return pid in {str(x).strip() for x in pids if str(x).strip()}


def _retrieval_type_weight(exp_type: str | None) -> float:
    """Higher weight → more likely to rank highly after hybrid search (see config)."""
    t = (exp_type or "job").lower().strip()
    s = settings
    weights = {
        "job": s.retrieval_weight_job,
        "project": s.retrieval_weight_project,
        "education": s.retrieval_weight_education,
        "competition": s.retrieval_weight_competition,
        "certificate": s.retrieval_weight_certificate,
        "other": s.retrieval_weight_other,
    }
    return float(weights.get(t, s.retrieval_weight_other))


def _rerank_hybrid_by_experience_type(
    rows: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    """Apply type multipliers to hybrid scores and keep top `limit`."""
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for i, row in enumerate(rows):
        raw = row.get("score")
        if raw is not None:
            try:
                base = float(raw)
            except (TypeError, ValueError):
                base = 1.0 / (i + 1)
        else:
            base = 1.0 / (i + 1)
        w = _retrieval_type_weight(row.get("type"))
        adjusted = base * w
        row = {**row, "adjusted_score": adjusted, "type_weight": w}
        scored.append((adjusted, -i, row))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [t[2] for t in scored[:limit]]


def _ensure_profile_ids_on_experience(client: weaviate.WeaviateClient) -> None:
    """Add profile_ids TEXT_ARRAY to Experience (many-to-many link to CareerProfile)."""
    if not client.collections.exists(CLASS_EXPERIENCE):
        return
    coll = client.collections.get(CLASS_EXPERIENCE)
    try:
        coll.config.add_property(Property(name="profile_ids", data_type=DataType.TEXT_ARRAY))
    except Exception:
        pass


def _ensure_job_posting_id_on_generated_collections(client: weaviate.WeaviateClient) -> None:
    """Add job_posting_id to existing Generated* classes (Schema evolution for older DBs)."""
    for class_name in (CLASS_GENERATED_RESUME, CLASS_GENERATED_COVER_LETTER):
        if not client.collections.exists(class_name):
            continue
        coll = client.collections.get(class_name)
        try:
            coll.config.add_property(Property(name="job_posting_id", data_type=DataType.TEXT))
        except Exception:
            pass


_weaviate_singleton: weaviate.WeaviateClient | None = None
_weaviate_lock = threading.Lock()


def _connect_weaviate() -> weaviate.WeaviateClient:
    url = getattr(settings, "weaviate_url", None) or "http://localhost:18080"
    parsed = urlparse(url)
    host = parsed.hostname or "localhost"
    port = parsed.port or 18080
    grpc_port = int(getattr(settings, "weaviate_grpc_port", 15051) or 15051)
    return weaviate.connect_to_custom(
        http_host=host,
        http_port=port,
        http_secure=parsed.scheme == "https",
        grpc_host=host,
        grpc_port=grpc_port,
        grpc_secure=False,
    )


def get_client() -> weaviate.WeaviateClient:
    """Return a shared Weaviate client (default). Avoid calling ``client.close()`` per request."""
    global _weaviate_singleton
    if not settings.weaviate_reuse_connection:
        return _connect_weaviate()
    with _weaviate_lock:
        if _weaviate_singleton is None:
            _weaviate_singleton = _connect_weaviate()
        return _weaviate_singleton


def shutdown_weaviate() -> None:
    """Close the shared client (call from app shutdown / tests)."""
    global _weaviate_singleton
    with _weaviate_lock:
        if _weaviate_singleton is not None:
            try:
                _weaviate_singleton.close()
            except Exception:
                pass
            _weaviate_singleton = None


def ensure_schema(client: weaviate.WeaviateClient) -> None:
    """Create Experience and CoverLetterSample classes if they don't exist. Vectors supplied by app."""
    import weaviate.classes as wvc

    if not client.collections.exists(CLASS_EXPERIENCE):
        client.collections.create(
            name=CLASS_EXPERIENCE,
            properties=[
                Property(name="content", data_type=DataType.TEXT),
                Property(name="title", data_type=DataType.TEXT),
                Property(name="company", data_type=DataType.TEXT),
                Property(name="dates", data_type=DataType.TEXT),
                Property(name="type", data_type=DataType.TEXT),  # job | project | competition | certificate | education | other
                Property(name="skills", data_type=DataType.TEXT_ARRAY),  # list of tags: tools, languages, concepts, etc.
                Property(name="profile_ids", data_type=DataType.TEXT_ARRAY),
            ],
            vector_config=wvc.config.Configure.Vectors.self_provided(),
        )
    if not client.collections.exists(CLASS_PROFILE):
        client.collections.create(
            name=CLASS_PROFILE,
            properties=[
                Property(name="name", data_type=DataType.TEXT),
                Property(name="description", data_type=DataType.TEXT),
                Property(name="created_at", data_type=DataType.TEXT),
            ],
            vector_config=wvc.config.Configure.Vectors.self_provided(),
        )
    if not client.collections.exists(CLASS_TESTIMONIAL):
        client.collections.create(
            name=CLASS_TESTIMONIAL,
            properties=[
                Property(name="content", data_type=DataType.TEXT),
                Property(name="author", data_type=DataType.TEXT),
                Property(name="author_title", data_type=DataType.TEXT),
                Property(name="experience_id", data_type=DataType.TEXT),
            ],
            vector_config=wvc.config.Configure.Vectors.self_provided(),
        )
    if not client.collections.exists(CLASS_COVER_LETTER_SAMPLE):
        client.collections.create(
            name=CLASS_COVER_LETTER_SAMPLE,
            properties=[
                Property(name="content", data_type=DataType.TEXT),
            ],
            vector_config=wvc.config.Configure.Vectors.self_provided(),
        )
    if not client.collections.exists(CLASS_JOB_POSTING):
        client.collections.create(
            name=CLASS_JOB_POSTING,
            properties=[
                Property(name="job_title", data_type=DataType.TEXT),
                Property(name="job_description", data_type=DataType.TEXT),
                Property(name="organization_info", data_type=DataType.TEXT),
                Property(name="snapshot", data_type=DataType.TEXT),
                Property(name="created_at", data_type=DataType.TEXT),
            ],
            vector_config=wvc.config.Configure.Vectors.self_provided(),
        )
    if not client.collections.exists(CLASS_GENERATED_RESUME):
        client.collections.create(
            name=CLASS_GENERATED_RESUME,
            properties=[
                Property(name="content", data_type=DataType.TEXT),
                Property(name="job_posting", data_type=DataType.TEXT),
                Property(name="job_posting_id", data_type=DataType.TEXT),
                Property(name="created_at", data_type=DataType.TEXT),
            ],
            vector_config=wvc.config.Configure.Vectors.self_provided(),
        )
    if not client.collections.exists(CLASS_GENERATED_COVER_LETTER):
        client.collections.create(
            name=CLASS_GENERATED_COVER_LETTER,
            properties=[
                Property(name="content", data_type=DataType.TEXT),
                Property(name="job_posting", data_type=DataType.TEXT),
                Property(name="job_posting_id", data_type=DataType.TEXT),
                Property(name="created_at", data_type=DataType.TEXT),
            ],
            vector_config=wvc.config.Configure.Vectors.self_provided(),
        )

    _ensure_profile_ids_on_experience(client)
    _ensure_job_posting_id_on_generated_collections(client)


def index_experience(
    client: weaviate.WeaviateClient,
    content: str,
    vector: list[float],
    title: str = "",
    company: str = "",
    dates: str = "",
    experience_type: str = "job",
    skills: list[str] | None = None,
    profile_ids: list[str] | None = None,
) -> str:
    """Index one experience entry. skills: list of tags; profile_ids: CareerProfile UUIDs (empty = global)."""
    if experience_type not in EXPERIENCE_TYPES:
        experience_type = "other"
    skill_list = [s.strip() for s in (skills or []) if s and str(s).strip()]
    pid_list = _normalize_profile_ids(profile_ids)
    coll = client.collections.get(CLASS_EXPERIENCE)
    uid = str(uuid.uuid4())
    props = {
        "content": content,
        "title": title or "",
        "company": company or "",
        "dates": dates or "",
        "type": experience_type,
        "skills": skill_list,
        "profile_ids": pid_list,
    }
    for attempt in [
        props,
        {k: v for k, v in props.items() if k != "profile_ids"},
        {k: v for k, v in props.items() if k != "skills"},
        {k: v for k, v in props.items() if k not in ("skills", "type")},
        {k: v for k, v in props.items() if k not in ("skills", "type", "profile_ids")},
    ]:
        try:
            coll.data.insert(uuid=uid, properties=attempt, vector=vector)
            return uid
        except Exception:
            continue
    # Last resort: only required fields
    coll.data.insert(
        uuid=uid,
        properties={"content": content, "title": title or "", "company": company or "", "dates": dates or ""},
        vector=vector,
    )
    return uid


def update_experience(
    client: weaviate.WeaviateClient,
    experience_id: str,
    content: str,
    vector: list[float],
    title: str = "",
    company: str = "",
    dates: str = "",
    experience_type: str = "job",
    skills: list[str] | None = None,
    profile_ids: list[str] | None = None,
) -> bool:
    """Update an existing experience (properties + embedding). Returns True on success."""
    from uuid import UUID

    if experience_type not in EXPERIENCE_TYPES:
        experience_type = "other"
    skill_list = [s.strip() for s in (skills or []) if s and str(s).strip()]
    pid_list = _normalize_profile_ids(profile_ids)
    coll = client.collections.get(CLASS_EXPERIENCE)
    try:
        juuid = UUID(experience_id)
    except ValueError:
        return False

    props_full = {
        "content": content,
        "title": title or "",
        "company": company or "",
        "dates": dates or "",
        "type": experience_type,
        "skills": skill_list,
        "profile_ids": pid_list,
    }
    attempts = [
        props_full,
        {k: v for k, v in props_full.items() if k != "profile_ids"},
        {k: v for k, v in props_full.items() if k != "skills"},
        {k: v for k, v in props_full.items() if k not in ("skills", "type")},
        {k: v for k, v in props_full.items() if k not in ("skills", "type", "profile_ids")},
        {
            "content": content,
            "title": title or "",
            "company": company or "",
            "dates": dates or "",
        },
    ]
    for attempt in attempts:
        try:
            coll.data.update(juuid, properties=attempt, vector=vector)
            return True
        except Exception:
            continue
    return False


def index_cover_letter_sample(client: weaviate.WeaviateClient, content: str, vector: list[float]) -> str:
    """Index one cover letter sample. Returns UUID."""
    coll = client.collections.get(CLASS_COVER_LETTER_SAMPLE)
    uid = str(uuid.uuid4())
    coll.data.insert(uuid=uid, properties={"content": content}, vector=vector)
    return uid


def hybrid_search_experience(
    client: weaviate.WeaviateClient,
    query_text: str,
    query_vector: list[float],
    limit: int = 10,
    alpha: float = 0.7,
    apply_type_boost: bool | None = None,
    profile_id: str | None = None,
) -> list[dict[str, Any]]:
    """Hybrid (BM25 + vector) search. alpha=0.7 → 70% vector similarity, 30% BM25.

    When ``apply_type_boost`` is True (default from settings), Weaviate returns more
    candidates than ``limit``, results are re-ranked by hybrid_score × type_weight
    (jobs/projects favored vs. certificates), then trimmed to ``limit``.
    """
    coll = client.collections.get(CLASS_EXPERIENCE)
    if apply_type_boost is None:
        apply_type_boost = settings.retrieval_type_boost

    fetch_limit = limit
    if apply_type_boost and limit > 0:
        mult = max(2, int(settings.retrieval_overfetch_multiplier))
        hard_cap = min(limit * mult, int(settings.retrieval_max_candidates))
        # Prefer ~1.65× + slack over full mult× (fewer objects scored when k is already large)
        soft = max(limit + 12, int(limit * 1.65))
        fetch_limit = max(limit, min(soft, hard_cap))

    if profile_id and str(profile_id).strip():
        # Post-filter drops rows; fetch more so we can still fill ``limit``.
        fetch_limit = min(max(fetch_limit * 5, limit + 40), int(settings.retrieval_max_candidates))

    # Some weaviate-client versions expose different fusion enums.
    # Try relative score fusion first; fall back to default hybrid behavior.
    try:
        results = coll.query.hybrid(
            query=query_text,
            vector=query_vector,
            limit=fetch_limit,
            alpha=alpha,
            fusion_type=HybridFusion.RELATIVE_SCORE_FUSION,
        )
    except Exception:
        results = coll.query.hybrid(
            query=query_text,
            vector=query_vector,
            limit=fetch_limit,
            alpha=alpha,
        )
    out = []
    for o in results.objects:
        props = o.properties
        pids = props.get("profile_ids") if isinstance(props.get("profile_ids"), list) else []
        row = {
            "uuid": str(o.uuid),
            "content": props.get("content", ""),
            "title": props.get("title", ""),
            "company": props.get("company", ""),
            "dates": props.get("dates", ""),
            "type": props.get("type") or "job",
            "skills": props.get("skills") if isinstance(props.get("skills"), list) else [],
            "profile_ids": pids,
            "score": o.metadata.score if o.metadata and hasattr(o.metadata, "score") else None,
        }
        if not experience_matches_profile(row, profile_id):
            continue
        out.append(row)
    if apply_type_boost and out and limit > 0:
        out = _rerank_hybrid_by_experience_type(out, limit)
    elif len(out) > limit:
        out = out[:limit]
    if out:
        enrich_experiences_with_testimonials(client, out)
    return out


def get_all_experiences(
    client: weaviate.WeaviateClient,
    profile_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return experience entries (for RLM context and dashboard). Optionally filter by career profile."""
    coll = client.collections.get(CLASS_EXPERIENCE)
    out = []
    for o in coll.iterator(include_vector=False):
        p = o.properties
        pids = p.get("profile_ids") if isinstance(p.get("profile_ids"), list) else []
        row = {
            "uuid": str(o.uuid),
            "content": p.get("content", ""),
            "title": p.get("title", ""),
            "company": p.get("company", ""),
            "dates": p.get("dates", ""),
            "type": p.get("type") or "job",
            "skills": p.get("skills") if isinstance(p.get("skills"), list) else [],
            "profile_ids": pids,
        }
        if experience_matches_profile(row, profile_id):
            out.append(row)
    return out


def get_testimonials_indexed_by_experience(client: weaviate.WeaviateClient) -> dict[str, list[dict[str, Any]]]:
    """Map experience UUID -> list of testimonial dicts (uuid, content, author, author_title)."""
    if not client.collections.exists(CLASS_TESTIMONIAL):
        return {}
    coll = client.collections.get(CLASS_TESTIMONIAL)
    by_exp: dict[str, list[dict[str, Any]]] = {}
    for o in coll.iterator(include_vector=False):
        p = o.properties
        eid = (p.get("experience_id") or "").strip()
        if not eid:
            continue
        rec = {
            "uuid": str(o.uuid),
            "content": p.get("content", ""),
            "author": p.get("author", ""),
            "author_title": p.get("author_title", ""),
        }
        by_exp.setdefault(eid, []).append(rec)
    return by_exp


def enrich_experiences_with_testimonials(
    client: weaviate.WeaviateClient,
    experiences: list[dict[str, Any]],
) -> None:
    """Attach ``testimonials`` list to each experience dict (mutates in place)."""
    idx = get_testimonials_indexed_by_experience(client)
    for ex in experiences:
        ex["testimonials"] = idx.get(ex.get("uuid", ""), [])


def experience_exists(client: weaviate.WeaviateClient, experience_id: str) -> bool:
    """Return True if an Experience object with this UUID exists."""
    from uuid import UUID

    from weaviate.classes.query import Filter

    try:
        juuid = UUID(experience_id)
    except ValueError:
        return False
    coll = client.collections.get(CLASS_EXPERIENCE)
    try:
        res = coll.query.fetch_objects(filters=Filter.by_id().equal(juuid), limit=1)
        return bool(getattr(res, "objects", None))
    except Exception:
        return False


def index_testimonial(
    client: weaviate.WeaviateClient,
    experience_id: str,
    quote: str,
    vector: list[float],
    author: str = "",
    author_title: str = "",
) -> str:
    """Store one testimonial linked to an experience. Returns testimonial UUID."""
    coll = client.collections.get(CLASS_TESTIMONIAL)
    uid = str(uuid.uuid4())
    coll.data.insert(
        uuid=uid,
        properties={
            "content": quote,
            "author": author or "",
            "author_title": author_title or "",
            "experience_id": experience_id,
        },
        vector=vector,
    )
    return uid


def fetch_testimonial(client: weaviate.WeaviateClient, testimonial_id: str) -> dict[str, Any] | None:
    """Return testimonial properties + uuid, or None."""
    from uuid import UUID

    from weaviate.classes.query import Filter

    try:
        juuid = UUID(testimonial_id)
    except ValueError:
        return None
    if not client.collections.exists(CLASS_TESTIMONIAL):
        return None
    coll = client.collections.get(CLASS_TESTIMONIAL)
    try:
        res = coll.query.fetch_objects(filters=Filter.by_id().equal(juuid), limit=1)
        if not res.objects:
            return None
        o = res.objects[0]
        p = o.properties
        return {
            "uuid": str(o.uuid),
            "content": p.get("content", ""),
            "author": p.get("author", ""),
            "author_title": p.get("author_title", ""),
            "experience_id": (p.get("experience_id") or "").strip(),
        }
    except Exception:
        return None


def delete_testimonial(client: weaviate.WeaviateClient, testimonial_id: str) -> bool:
    """Delete one testimonial by UUID."""
    from uuid import UUID

    if not client.collections.exists(CLASS_TESTIMONIAL):
        return False
    coll = client.collections.get(CLASS_TESTIMONIAL)
    try:
        coll.data.delete_by_id(UUID(testimonial_id))
        return True
    except (ValueError, Exception):
        return False


def delete_testimonials_for_experience(client: weaviate.WeaviateClient, experience_id: str) -> None:
    """Remove all testimonials linked to an experience (best-effort)."""
    if not client.collections.exists(CLASS_TESTIMONIAL):
        return
    from weaviate.classes.query import Filter

    coll = client.collections.get(CLASS_TESTIMONIAL)
    try:
        coll.data.delete_many(where=Filter.by_property("experience_id").equal(experience_id))
        return
    except Exception:
        pass
    from uuid import UUID

    to_delete: list = []
    for o in coll.iterator(include_vector=False):
        if (o.properties.get("experience_id") or "") == experience_id:
            to_delete.append(o.uuid)
    for uid in to_delete:
        try:
            coll.data.delete_by_id(uid if isinstance(uid, UUID) else UUID(str(uid)))
        except Exception:
            continue


def delete_experience(client: weaviate.WeaviateClient, experience_id: str) -> bool:
    """Delete one experience by UUID and its linked testimonials. Returns True if deleted."""
    from uuid import UUID

    delete_testimonials_for_experience(client, experience_id)
    coll = client.collections.get(CLASS_EXPERIENCE)
    try:
        coll.data.delete_by_id(UUID(experience_id))
        return True
    except (ValueError, Exception):
        return False


def index_profile(
    client: weaviate.WeaviateClient,
    name: str,
    description: str,
    vector: list[float],
) -> str:
    """Create a career profile (persona / target lane). Returns UUID."""
    coll = client.collections.get(CLASS_PROFILE)
    uid = str(uuid.uuid4())
    coll.data.insert(
        uuid=uid,
        properties={
            "name": (name or "").strip(),
            "description": (description or "").strip(),
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
        vector=vector,
    )
    return uid


def get_all_profiles(client: weaviate.WeaviateClient) -> list[dict[str, Any]]:
    """List career profiles (sorted by name)."""
    if not client.collections.exists(CLASS_PROFILE):
        return []
    coll = client.collections.get(CLASS_PROFILE)
    out: list[dict[str, Any]] = []
    for o in coll.iterator(include_vector=False):
        p = o.properties
        out.append({
            "uuid": str(o.uuid),
            "name": p.get("name", ""),
            "description": p.get("description", ""),
            "created_at": p.get("created_at", ""),
        })
    return sorted(out, key=lambda x: (x.get("name") or "").lower())


def fetch_profile(client: weaviate.WeaviateClient, profile_id: str) -> dict[str, Any] | None:
    """Return one profile by UUID, or None."""
    from uuid import UUID

    from weaviate.classes.query import Filter

    try:
        juuid = UUID(profile_id)
    except ValueError:
        return None
    if not client.collections.exists(CLASS_PROFILE):
        return None
    coll = client.collections.get(CLASS_PROFILE)
    try:
        res = coll.query.fetch_objects(filters=Filter.by_id().equal(juuid), limit=1)
        if not res.objects:
            return None
        o = res.objects[0]
        p = o.properties
        return {
            "uuid": str(o.uuid),
            "name": p.get("name", ""),
            "description": p.get("description", ""),
            "created_at": p.get("created_at", ""),
        }
    except Exception:
        return None


def update_profile_record(
    client: weaviate.WeaviateClient,
    profile_id: str,
    name: str,
    description: str,
    vector: list[float],
) -> bool:
    """Update profile text + embedding. Returns True on success."""
    from uuid import UUID

    coll = client.collections.get(CLASS_PROFILE)
    try:
        juuid = UUID(profile_id)
    except ValueError:
        return False
    try:
        coll.data.update(
            juuid,
            properties={
                "name": (name or "").strip(),
                "description": (description or "").strip(),
            },
            vector=vector,
        )
        return True
    except Exception:
        return False


def strip_profile_id_from_all_experiences(client: weaviate.WeaviateClient, removed_profile_id: str) -> None:
    """Remove a profile UUID from every experience's profile_ids (best-effort, property-only updates)."""
    rid = removed_profile_id.strip()
    if not rid:
        return
    from uuid import UUID

    coll = client.collections.get(CLASS_EXPERIENCE)
    for o in coll.iterator(include_vector=False):
        p = o.properties
        pids = p.get("profile_ids") if isinstance(p.get("profile_ids"), list) else []
        if not pids:
            continue
        str_ids = [str(x).strip() for x in pids if str(x).strip()]
        if rid not in str_ids:
            continue
        new_pids = [x for x in str_ids if x != rid]
        try:
            coll.data.update(UUID(str(o.uuid)), properties={"profile_ids": new_pids})
        except Exception:
            pass


def delete_profile(client: weaviate.WeaviateClient, profile_id: str) -> bool:
    """Delete a career profile and remove it from all experiences."""
    from uuid import UUID

    if not client.collections.exists(CLASS_PROFILE):
        return False
    try:
        juuid = UUID(profile_id)
    except ValueError:
        return False
    strip_profile_id_from_all_experiences(client, profile_id)
    coll = client.collections.get(CLASS_PROFILE)
    try:
        coll.data.delete_by_id(juuid)
        return True
    except Exception:
        return False


def get_all_cover_letter_samples(client: weaviate.WeaviateClient) -> list[str]:
    """Return all cover letter sample contents (for tone)."""
    coll = client.collections.get(CLASS_COVER_LETTER_SAMPLE)
    return [o.properties.get("content", "") for o in coll.iterator(include_vector=False)]


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def index_job_posting(
    client: weaviate.WeaviateClient,
    vector: list[float],
    job_title: str = "",
    job_description: str = "",
    organization_info: str = "",
    snapshot: str = "",
) -> str:
    """Store one job application context (linked from generated resume/cover letter). Returns UUID."""
    coll = client.collections.get(CLASS_JOB_POSTING)
    uid = str(uuid.uuid4())
    coll.data.insert(
        uuid=uid,
        properties={
            "job_title": (job_title or "").strip(),
            "job_description": (job_description or "").strip(),
            "organization_info": (organization_info or "").strip(),
            "snapshot": snapshot or "",
            "created_at": _utcnow_iso(),
        },
        vector=vector,
    )
    return uid


def index_generated_resume(
    client: weaviate.WeaviateClient,
    content: str,
    vector: list[float],
    job_posting: str = "",
    job_posting_id: str = "",
) -> str:
    """Store one generated resume. Returns UUID."""
    coll = client.collections.get(CLASS_GENERATED_RESUME)
    uid = str(uuid.uuid4())
    ts = _utcnow_iso()
    jid = (job_posting_id or "").strip()
    attempts = [
        {
            "content": content,
            "job_posting": job_posting or "",
            "job_posting_id": jid,
            "created_at": ts,
        },
        {
            "content": content,
            "job_posting": job_posting or "",
            "created_at": ts,
        },
    ]
    for props in attempts:
        try:
            coll.data.insert(uuid=uid, properties=props, vector=vector)
            return uid
        except Exception:
            continue
    coll.data.insert(
        uuid=uid,
        properties={"content": content, "job_posting": job_posting or "", "created_at": ts},
        vector=vector,
    )
    return uid


def index_generated_cover_letter(
    client: weaviate.WeaviateClient,
    content: str,
    vector: list[float],
    job_posting: str = "",
    job_posting_id: str = "",
) -> str:
    """Store one generated cover letter. Returns UUID."""
    coll = client.collections.get(CLASS_GENERATED_COVER_LETTER)
    uid = str(uuid.uuid4())
    ts = _utcnow_iso()
    jid = (job_posting_id or "").strip()
    attempts = [
        {
            "content": content,
            "job_posting": job_posting or "",
            "job_posting_id": jid,
            "created_at": ts,
        },
        {
            "content": content,
            "job_posting": job_posting or "",
            "created_at": ts,
        },
    ]
    for props in attempts:
        try:
            coll.data.insert(uuid=uid, properties=props, vector=vector)
            return uid
        except Exception:
            continue
    coll.data.insert(
        uuid=uid,
        properties={"content": content, "job_posting": job_posting or "", "created_at": ts},
        vector=vector,
    )
    return uid


def get_generated_resumes(client: weaviate.WeaviateClient) -> list[dict[str, str]]:
    """List generated resumes with IDs."""
    coll = client.collections.get(CLASS_GENERATED_RESUME)
    out: list[dict[str, str]] = []
    for o in coll.iterator(include_vector=False):
        p = o.properties
        out.append({
            "uuid": str(o.uuid),
            "content": p.get("content", ""),
            "job_posting": p.get("job_posting", ""),
            "job_posting_id": (p.get("job_posting_id") or "").strip(),
            "created_at": p.get("created_at", ""),
        })
    return out


def get_generated_cover_letters(client: weaviate.WeaviateClient) -> list[dict[str, str]]:
    """List generated cover letters with IDs."""
    coll = client.collections.get(CLASS_GENERATED_COVER_LETTER)
    out: list[dict[str, str]] = []
    for o in coll.iterator(include_vector=False):
        p = o.properties
        out.append({
            "uuid": str(o.uuid),
            "content": p.get("content", ""),
            "job_posting": p.get("job_posting", ""),
            "job_posting_id": (p.get("job_posting_id") or "").strip(),
            "created_at": p.get("created_at", ""),
        })
    return out


def get_job_applications_tree(client: weaviate.WeaviateClient) -> dict[str, Any]:
    """
    Job postings with nested generated resumes and cover letters.
    Documents without a valid job_posting_id appear under ungrouped.
    """
    jobs: dict[str, dict[str, Any]] = {}
    if client.collections.exists(CLASS_JOB_POSTING):
        coll_j = client.collections.get(CLASS_JOB_POSTING)
        for o in coll_j.iterator(include_vector=False):
            p = o.properties
            jid = str(o.uuid)
            jobs[jid] = {
                "uuid": jid,
                "job_title": p.get("job_title", "") or "",
                "job_description": p.get("job_description", "") or "",
                "organization_info": p.get("organization_info", "") or "",
                "snapshot": p.get("snapshot", "") or "",
                "created_at": p.get("created_at", "") or "",
                "resumes": [],
                "cover_letters": [],
            }

    ungrouped: dict[str, list[dict[str, str]]] = {"resumes": [], "cover_letters": []}

    coll_r = client.collections.get(CLASS_GENERATED_RESUME)
    for o in coll_r.iterator(include_vector=False):
        p = o.properties
        item = {
            "uuid": str(o.uuid),
            "content": p.get("content", ""),
            "job_posting": p.get("job_posting", ""),
            "created_at": p.get("created_at", "") or "",
        }
        link = (p.get("job_posting_id") or "").strip()
        if link and link in jobs:
            jobs[link]["resumes"].append(item)
        else:
            ungrouped["resumes"].append(item)

    coll_l = client.collections.get(CLASS_GENERATED_COVER_LETTER)
    for o in coll_l.iterator(include_vector=False):
        p = o.properties
        item = {
            "uuid": str(o.uuid),
            "content": p.get("content", ""),
            "job_posting": p.get("job_posting", ""),
            "created_at": p.get("created_at", "") or "",
        }
        link = (p.get("job_posting_id") or "").strip()
        if link and link in jobs:
            jobs[link]["cover_letters"].append(item)
        else:
            ungrouped["cover_letters"].append(item)

    def sort_key(x: dict) -> str:
        return x.get("created_at") or ""

    job_list = sorted(jobs.values(), key=lambda x: x["created_at"], reverse=True)
    for j in job_list:
        j["resumes"].sort(key=sort_key, reverse=True)
        j["cover_letters"].sort(key=sort_key, reverse=True)
    ungrouped["resumes"].sort(key=sort_key, reverse=True)
    ungrouped["cover_letters"].sort(key=sort_key, reverse=True)

    return {"jobs": job_list, "ungrouped": ungrouped}


def delete_job_posting_cascade(client: weaviate.WeaviateClient, job_posting_id: str) -> bool:
    """Delete a JobPosting and all generated resumes/cover letters that reference it."""
    from uuid import UUID

    jid = (job_posting_id or "").strip()
    if not jid:
        return False
    try:
        juuid = UUID(jid)
    except ValueError:
        return False

    coll_r = client.collections.get(CLASS_GENERATED_RESUME)
    for o in coll_r.iterator(include_vector=False):
        if (o.properties.get("job_posting_id") or "").strip() == jid:
            try:
                coll_r.data.delete_by_id(o.uuid)
            except Exception:
                pass

    coll_l = client.collections.get(CLASS_GENERATED_COVER_LETTER)
    for o in coll_l.iterator(include_vector=False):
        if (o.properties.get("job_posting_id") or "").strip() == jid:
            try:
                coll_l.data.delete_by_id(o.uuid)
            except Exception:
                pass

    coll_j = client.collections.get(CLASS_JOB_POSTING)
    try:
        coll_j.data.delete_by_id(juuid)
        return True
    except Exception:
        return False


def update_generated_resume(client: weaviate.WeaviateClient, resume_id: str, content: str) -> bool:
    """Update generated resume content by UUID."""
    from uuid import UUID

    coll = client.collections.get(CLASS_GENERATED_RESUME)
    try:
        coll.data.update(UUID(resume_id), properties={"content": content})
        return True
    except Exception:
        return False


def update_generated_cover_letter(client: weaviate.WeaviateClient, letter_id: str, content: str) -> bool:
    """Update generated cover letter content by UUID."""
    from uuid import UUID

    coll = client.collections.get(CLASS_GENERATED_COVER_LETTER)
    try:
        coll.data.update(UUID(letter_id), properties={"content": content})
        return True
    except Exception:
        return False


def delete_generated_resume(client: weaviate.WeaviateClient, resume_id: str) -> bool:
    """Delete generated resume by UUID."""
    from uuid import UUID

    coll = client.collections.get(CLASS_GENERATED_RESUME)
    try:
        coll.data.delete_by_id(UUID(resume_id))
        return True
    except Exception:
        return False


def delete_generated_cover_letter(client: weaviate.WeaviateClient, letter_id: str) -> bool:
    """Delete generated cover letter by UUID."""
    from uuid import UUID

    coll = client.collections.get(CLASS_GENERATED_COVER_LETTER)
    try:
        coll.data.delete_by_id(UUID(letter_id))
        return True
    except Exception:
        return False


def get_cover_letter_samples_with_ids(client: weaviate.WeaviateClient) -> list[dict[str, str]]:
    """Return all cover letter samples with UUID for dashboard management."""
    coll = client.collections.get(CLASS_COVER_LETTER_SAMPLE)
    out: list[dict[str, str]] = []
    for o in coll.iterator(include_vector=False):
        out.append({
            "uuid": str(o.uuid),
            "content": o.properties.get("content", ""),
        })
    return out


def delete_cover_letter_sample(client: weaviate.WeaviateClient, sample_id: str) -> bool:
    """Delete one cover letter sample by UUID. Returns True if deleted."""
    from uuid import UUID

    coll = client.collections.get(CLASS_COVER_LETTER_SAMPLE)
    try:
        coll.data.delete_by_id(UUID(sample_id))
        return True
    except (ValueError, Exception):
        return False
