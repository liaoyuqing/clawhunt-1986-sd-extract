"""AC2: a field whose evidence is not a substring of the item text is cleared."""

from __future__ import annotations

from sd_extract.postprocess import is_grounded, normalize_for_match
from sd_extract.service import extract_item

from helpers import ITEM_TEXT, code, field, payload


def test_evidence_not_substring_clears_field(make_ctx, make_item):
    """AC2: fabricated evidence blanks the value and flags it for confirmation."""
    bogus = payload(
        title=field("跨国总部中心", "跨国总部中心"),
    )
    ctx = make_ctx([bogus])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert result["payload"]["title"]["value"] == ""
    assert result["payload"]["title"]["evidence"] == "跨国总部中心"
    reasons = {(c["field"], c["reason"]) for c in result["needs_confirm"]}
    assert ("title", "evidence_not_substring") in reasons


def test_evidence_that_is_substring_is_kept(make_ctx, make_item):
    """Positive control: the same field survives when the evidence is real."""
    grounded = payload(
        title=field("独立办公室", "独立办公室"),
    )
    ctx = make_ctx([grounded])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert result["payload"]["title"]["value"] == "独立办公室"
    assert all(c["field"] != "title" for c in result["needs_confirm"])


def test_code_with_ungrounded_evidence_is_dropped(make_ctx, make_item):
    """A dictionary-valid code tied to invented evidence is still dropped."""
    bad = payload(codes=[code("SUP-MEETING-ROOM", "顶层露天酒吧")])
    ctx = make_ctx([bad])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert result["payload"]["codes"] == []
    assert result["dropped"][0]["reason"] == "evidence_not_substring"


def test_fullwidth_space_still_grounds():
    """Width and spacing differences are normalized before the substring test."""
    source = "需要一间独立办公室"
    spaced = "需要一间独立　办公室"
    assert is_grounded(spaced, source) is True
    assert normalize_for_match(spaced) == "需要一间独立办公室"
    assert is_grounded("独立\n办公室", source) is True


def test_low_confidence_field_is_blanked(make_ctx, make_item):
    """Rule 3: confidence below SD_MIN_CONF blanks the value and marks it."""
    unsure = payload(
        summary=field("需要一间独立办公室", "独立办公室", 0.31),
    )
    ctx = make_ctx([unsure], min_conf=0.5)
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert result["payload"]["summary"]["value"] == ""
    assert {"field": "summary", "reason": "low_confidence"} in result["needs_confirm"]


def test_amount_is_never_ai_computed(make_ctx, make_item):
    """AI must not price: any amount_fen is blanked and sent to finance."""
    priced = payload(
        amount_fen=field(120000, "每季度", 0.99),
    )
    ctx = make_ctx([priced])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert result["payload"]["amount_fen"]["value"] is None
    assert {"field": "amount_fen", "reason": "amount_requires_finance"} in result["needs_confirm"]