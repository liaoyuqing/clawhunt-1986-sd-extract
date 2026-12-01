"""Employee review: the only code path allowed to create tag_link rows."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from .models import AiExtract, ReviewL1, SdItem, TagLink


def approve_review(
    session_factory,
    *,
    extract_id: str | uuid.UUID,
    approved_by: str,
    note: str | None = None,
) -> dict[str, Any]:
    """Promote an approved extraction into tag_link rows.

    This is the single write entry for tag_link. The extraction pipeline never
    imports this module, so no extraction run can leak a tag. Soft-deleted or
    not-yet-reviewable extractions are rejected outright.
    """
    session = session_factory()
    try:
        extract = session.get(AiExtract, uuid.UUID(str(extract_id)))
        if extract is None or extract.deleted_at is not None:
            raise LookupError(f"extract not found: {extract_id}")
        if extract.status != "ready_for_review":
            raise ValueError(f"extract {extract_id} is {extract.status}, not ready_for_review")
        if session.get(SdItem, extract.item_id) is None:
            raise LookupError(f"item not found for extract {extract_id}")
        created = 0
        for entry in (extract.payload or {}).get("codes", []):
            session.add(
                TagLink(
                    org_id=extract.org_id,
                    site_id=extract.site_id,
                    created_by=approved_by,
                    item_id=extract.item_id,
                    extract_id=extract.id,
                    tag_code=entry["code"],
                    approved_by=approved_by,
                )
            )
            created += 1
        extract.status = "approved"
        review = session.execute(
            select(ReviewL1).where(ReviewL1.extract_id == extract.id)
        ).scalar_one_or_none()
        if review is not None:
            review.status = "approved"
        session.commit()
        return {"extract_id": str(extract.id), "tag_links_created": created, "note": note}
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()