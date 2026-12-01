"""AC5: no tag_link row exists before an employee approves the extraction."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from sd_extract.models import TagLink
from sd_extract.review import approve_review
from sd_extract.service import extract_for_prefill, extract_item, extract_text

from helpers import ITEM_TEXT, code, payload


def _tag_link_count(factory) -> int:
    session = factory()
    try:
        return session.execute(select(func.count()).select_from(TagLink)).scalar_one()
    finally:
        session.close()


def test_no_tag_link_before_review(make_ctx, make_item, factory):
    """AC5: extraction writes zero tag_link rows; approval writes them."""
    ctx = make_ctx([payload(codes=[code("SUP-PRIVATE-OFFICE", "独立办公室")])])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert result["status"] == "ready_for_review"
    assert _tag_link_count(factory) == 0

    approved = approve_review(factory, extract_id=result["extract_id"], approved_by="reviewer-01")
    assert approved["tag_links_created"] >= 1
    assert _tag_link_count(factory) == approved["tag_links_created"]


def test_reverse_control_approval_adds_exactly_one(make_ctx, make_item, factory):
    """Reverse control: before approval 0 rows, after approval exactly 1 more."""
    ctx = make_ctx([payload(codes=[code("SUP-MEETING-ROOM", "会议室")])])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    before = _tag_link_count(factory)
    approve_review(factory, extract_id=result["extract_id"], approved_by="reviewer-02")
    after = _tag_link_count(factory)

    assert before == 0
    assert after == before + 1


def test_prefill_export_writes_nothing(make_ctx, make_item, factory, review_queue):
    """The S3-MINI prefill export must not persist data or queue a review."""
    ctx = make_ctx([payload()])
    result = extract_for_prefill(ctx, ITEM_TEXT)

    assert result["preview"] is True
    assert result["extract_id"] is None
    assert review_queue.count() == 0
    assert _tag_link_count(factory) == 0


def test_review_rejects_failed_extraction(make_ctx, make_item, factory):
    """A failed extraction cannot be approved into tags."""
    ctx = make_ctx(["bad", "still bad"])
    item_id = make_item(ITEM_TEXT)
    failed = extract_item(ctx, item_id)

    with pytest.raises(ValueError):
        approve_review(factory, extract_id=failed["extract_id"], approved_by="reviewer-03")
    assert _tag_link_count(factory) == 0


def test_double_approval_is_rejected(make_ctx, make_item, factory):
    """Approving twice must not duplicate tags."""
    ctx = make_ctx([payload()])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)
    approve_review(factory, extract_id=result["extract_id"], approved_by="reviewer-04")

    with pytest.raises(ValueError):
        approve_review(factory, extract_id=result["extract_id"], approved_by="reviewer-04")