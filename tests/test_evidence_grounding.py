"""AC2: a field whose evidence is not a substring of the item text is cleared."""

from __future__ import annotations

from sd_extract.postprocess import is_grounded, normalize_for_match
from sd_extract.service import extract_item

from helpers import ITEM_TEXT, code, field, payload


def test_evidence_not_substring_clears_field(make_ctx, make_item):
    """AC2: fabricated evidence clears the whole field (value *and* evidence)."""
    bogus = payload(
        title=field("跨国总部中心", "跨国总部中心"),
    )
    ctx = make_ctx([bogus])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert result["payload"]["title"]["value"] == ""
    assert result["payload"]["title"]["evidence"] == ""
    audit = [c for c in result["needs_confirm"] if c.get("field") == "title"]
    assert audit == [
        {"field": "title", "reason": "evidence_not_substring", "evidence": "跨国总部中心"}
    ]


def test_empty_value_with_fabricated_evidence_is_cleared(make_ctx, make_item):
    """A field with an empty value but invented evidence is still cleared whole.

    This pins the ordering fix: grounding must run before the empty-value
    short-circuit, otherwise the fabricated evidence would ride through.
    """
    bogus = payload(
        label_phrase=field("", "凭空捏造的说法"),
    )
    ctx = make_ctx([bogus])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert result["payload"]["label_phrase"]["value"] == ""
    assert result["payload"]["label_phrase"]["evidence"] == ""
    assert {
        "field": "label_phrase",
        "reason": "evidence_not_substring",
        "evidence": "凭空捏造的说法",
    } in result["needs_confirm"]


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


def test_non_numeric_confidence_never_raises(make_ctx, make_item):
    """A non-numeric confidence is coerced to 0.0 and audited, never a 500.

    The JSON Schema already constrains confidence to a number, so this guard is
    exercised by calling postprocess directly -- exactly the situation a future
    caller or a schema relaxation would hit.
    """
    from sd_extract.postprocess import postprocess

    tax = make_ctx([]).taxonomy
    pool = make_ctx([]).suggestions
    raw = payload(summary=field("需要一间独立办公室", "独立办公室", "high"))

    result = postprocess(
        raw, source_text=ITEM_TEXT, taxonomy=tax, suggestions=pool, min_conf=0.5
    )

    assert result.payload["summary"]["value"] == ""
    assert {"field": "summary", "reason": "confidence_not_numeric"} in result.needs_confirm
    assert result.confidence["summary"] == 0.0


def test_non_numeric_code_confidence_is_dropped_not_crashed(make_ctx, make_item):
    """A code with a non-numeric confidence is dropped and audited, no exception."""
    from sd_extract.postprocess import postprocess

    tax = make_ctx([]).taxonomy
    pool = make_ctx([]).suggestions
    raw = payload(codes=[code("SUP-MEETING-ROOM", "会议室", "not-a-number")])

    result = postprocess(
        raw, source_text=ITEM_TEXT, taxonomy=tax, suggestions=pool, min_conf=0.5
    )

    assert result.payload["codes"] == []
    assert result.dropped[0]["reason"] == "confidence_not_numeric"
    assert {"field": "codes", "code": "SUP-MEETING-ROOM", "reason": "confidence_not_numeric"} in result.needs_confirm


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

def test_ungrounded_field_zeroes_confidence_too(make_ctx, make_item):
    """证据对不上时值与置信度一起清零：不留「空值 + 高置信度」的自相矛盾记录。"""
    bogus = payload(title=field("跨国总部中心", "跨国总部中心", 0.95))
    ctx = make_ctx([bogus])
    result = extract_item(ctx, make_item(ITEM_TEXT))

    assert result["payload"]["title"]["value"] == ""
    assert result["payload"]["title"]["confidence"] == 0.0
    assert result["confidence"]["title"] == 0.0
    assert {
        "field": "title",
        "reason": "evidence_not_substring",
        "evidence": "跨国总部中心",
    } in result["needs_confirm"]


def test_money_field_zeroes_confidence_too(make_ctx, make_item):
    """金额待财务确认：值清空且置信度归零，原因仍留在 needs_confirm 里。"""
    money = payload(amount_fen=field("6000", "约 60 平方米", 0.9))
    ctx = make_ctx([money])
    result = extract_item(ctx, make_item(ITEM_TEXT))

    assert result["payload"]["amount_fen"]["value"] == ""
    assert result["payload"]["amount_fen"]["confidence"] == 0.0
    assert result["confidence"]["amount_fen"] == 0.0
    assert {"field": "amount_fen", "reason": "amount_requires_finance"} in result["needs_confirm"]


def test_low_confidence_zeroes_confidence_too(make_ctx, make_item):
    """低置信度清空值的同时把置信度归零，供人工复核时一眼看出是待确认项。"""
    unsure = payload(summary=field("需要一间独立办公室", "独立办公室", 0.31))
    ctx = make_ctx([unsure], min_conf=0.5)
    result = extract_item(ctx, make_item(ITEM_TEXT))

    assert result["payload"]["summary"]["value"] == ""
    assert result["payload"]["summary"]["confidence"] == 0.0
    assert result["confidence"]["summary"] == 0.0
