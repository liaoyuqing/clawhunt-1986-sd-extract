"""AC4: every extraction produces exactly one L1 record in the review queue stub."""

from __future__ import annotations

from sqlalchemy import select

from sd_extract.models import AiExtract, ReviewL1
from sd_extract.service import extract_item

from helpers import ITEM_TEXT, payload


def test_l1_record_created(make_ctx, make_item, review_queue, factory):
    """AC4: one extraction, exactly one L1 record, linked to the ai_extract row."""
    ctx = make_ctx([payload()])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert review_queue.count() == 1
    record = review_queue.l1[0]
    assert record["level"] == "L1"
    assert record["extract_id"] == result["extract_id"]
    assert record["item_id"] == str(item_id)
    assert record["model_name"] == "s5gw-stub-model"
    assert record["prompt_version"] == "sd-extract-prompt-v3"
    assert result["review_record_id"] == record["id"]

    session = factory()
    try:
        extract = session.execute(select(AiExtract)).scalar_one()
        assert str(extract.record_id) == record["id"]
        review = session.execute(select(ReviewL1)).scalar_one()
        assert review.extract_id == extract.id
        assert review.status == "pending"
    finally:
        session.close()


def test_two_extractions_produce_two_records(make_ctx, make_item, review_queue):
    """The queue grows by one per extraction, never by zero or two."""
    ctx = make_ctx([payload()])
    item_id = make_item(ITEM_TEXT)
    extract_item(ctx, item_id)
    extract_item(ctx, item_id)

    assert review_queue.count() == 2
    assert review_queue.l1[0]["extract_id"] != review_queue.l1[1]["extract_id"]


def test_failed_extraction_also_enqueues_one(make_ctx, make_item, review_queue):
    """A failed run still needs a human: exactly one manual-fill L1 record."""
    ctx = make_ctx(["nonsense", "still nonsense"])
    item_id = make_item(ITEM_TEXT)
    extract_item(ctx, item_id)

    assert review_queue.count() == 1
    assert review_queue.l1[0]["needs_manual_fill"] is True
    assert review_queue.l1[0]["status"] == "pending_manual_fill"


def test_record_carries_model_and_prompt_version(make_ctx, make_item, review_queue):
    """Traceability: the queue record names the model and the prompt version."""
    ctx = make_ctx([payload()])
    ctx.prompt_version = "sd-extract-prompt-v3-rc2"
    item_id = make_item(ITEM_TEXT)
    extract_item(ctx, item_id)

    assert review_queue.l1[0]["prompt_version"] == "sd-extract-prompt-v3-rc2"