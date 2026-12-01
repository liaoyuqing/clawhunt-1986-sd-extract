"""AC3: two consecutive schema failures mark the extraction extract_failed."""

from __future__ import annotations

from sqlalchemy import select

from sd_extract.models import AiExtract, ReviewL1
from sd_extract.schema import SchemaViolation, validate_payload
from sd_extract.service import extract_item
from sd_extract.stubs.gateway import GatewayStub

from helpers import ITEM_TEXT, payload


def test_schema_retry_then_failed(make_ctx, make_item, factory, review_queue):
    """AC3: exactly two gateway calls, then status extract_failed."""
    ctx = make_ctx(["{\"sd_type\": \"\u4f9b\u7ed9\"}", "not json at all"])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert ctx.gateway.calls == 2, "first attempt plus exactly one retry"
    assert result["status"] == "extract_failed"
    assert result["attempts"] == 2
    assert ctx.gateway.error_hints[0] is None
    assert "codes" in (ctx.gateway.error_hints[1] or "")

    session = factory()
    try:
        row = session.execute(select(AiExtract)).scalar_one()
        assert row.status == "extract_failed"
        assert row.attempts == 2
        assert row.error
        assert row.payload == {}
        assert row.model_name == "s5gw-stub-model"
        assert row.prompt_version
        review = session.execute(select(ReviewL1)).scalar_one()
        assert review.status == "pending_manual_fill"
        assert review.level == "L1"
    finally:
        session.close()
    assert review_queue.l1[0]["needs_manual_fill"] is True


def test_retry_recovers_on_second_call(make_ctx, make_item):
    """Positive control: a good answer on the retry yields a ready extraction."""
    ctx = make_ctx(["{\"sd_type\": 1}", payload()])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert ctx.gateway.calls == 2
    assert result["status"] == "ready_for_review"
    assert result["attempts"] == 2


def test_first_call_success_does_not_retry(make_ctx, make_item):
    """No retry when the first answer already validates."""
    ctx = make_ctx([payload()])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert ctx.gateway.calls == 1
    assert result["status"] == "ready_for_review"


def test_validator_reports_path_and_message():
    """The retry hint carries the failing JSON path, not just a boolean."""
    raw = payload()
    del raw["codes"]
    try:
        validate_payload(__import__("json").dumps(raw))
    except SchemaViolation as exc:
        joined = " ".join(exc.errors)
        assert "'codes' is a required property" in joined
    else:
        raise AssertionError("expected SchemaViolation")