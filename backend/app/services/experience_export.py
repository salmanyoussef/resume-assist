"""Export experiences (with testimonials and profile tags) plus career profiles to JSON."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.weaviate_client import (
    enrich_experiences_with_testimonials,
    get_all_experiences,
    get_all_profiles,
    get_client,
    ensure_schema,
)


def build_experience_export_payload() -> dict[str, Any]:
    """
    Full snapshot for backup: profiles + all experiences with nested ``testimonials``.
    Safe to serialize as JSON.
    """
    client = get_client()
    ensure_schema(client)
    profiles = get_all_profiles(client)
    experiences = get_all_experiences(client, profile_id=None)
    enrich_experiences_with_testimonials(client, experiences)
    return {
        "schema_version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "profiles": profiles,
        "experiences": experiences,
    }
