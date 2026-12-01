"""AC1: codes outside the effective dictionary are dropped and recorded."""

from __future__ import annotations

from sqlalchemy import select

from sd_extract.models import AiExtract
from sd_extract.service import extract_item

from helpers import ITEM_TEXT, code, field, payload


def test_dropped_codes(make_ctx, make_item, taxonomy, suggestions, factory, review_queue):
    """AC1: an out-of-dictionary code never reaches the payload, but is audited."""
    bad = payload(
        codes=[
            code("SUP-PRIVATE-OFFICE", "独立办公室"),
            code("SUP-ROOFTOP-TERRACE", "季度活动"),
        ]
    )
    ctx = make_ctx([bad])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert result["status"] == "ready_for_review"
    delivered = [c["code"] for c in result["payload"]["codes"]]
    assert delivered == ["SUP-PRIVATE-OFFICE"]

    dropped = {d["code"]: d for d in result["dropped"]}
    assert list(dropped) == ["SUP-ROOFTOP-TERRACE"]
    assert dropped["SUP-ROOFTOP-TERRACE"]["reason"] == "code_not_in_dictionary"
    assert dropped["SUP-ROOFTOP-TERRACE"]["evidence"] == "季度活动"

    session = factory()
    try:
        row = session.execute(select(AiExtract)).scalar_one()
        stored = [c["code"] for c in row.payload["codes"]]
        assert "SUP-ROOFTOP-TERRACE" not in stored
        assert row.dropped[0]["code"] == "SUP-ROOFTOP-TERRACE"
    finally:
        session.close()


def test_dropped_code_is_also_proposed_as_new_label(make_ctx, make_item, suggestions):
    """Rule 4 is separate from rule 1: drop the code, still propose the phrasing."""
    bad = payload(codes=[code("SUP-ROOFTOP-TERRACE", "季度活动")])
    ctx = make_ctx([bad])
    item_id = make_item(ITEM_TEXT)
    extract_item(ctx, item_id)

    assert len(suggestions.suggestions) >= 1
    proposal = suggestions.suggestions[0]
    assert proposal["raw_code"] == "SUP-ROOFTOP-TERRACE"
    assert proposal["phrase"] == "季度活动"
    assert proposal["reason"] == "code_not_in_dictionary"


def test_valid_code_survives(make_ctx, make_item):
    """Positive control: an in-dictionary, grounded, confident code is kept."""
    good = payload(codes=[code("SUP-MEETING-ROOM", "会议室")])
    ctx = make_ctx([good])
    item_id = make_item(ITEM_TEXT)
    result = extract_item(ctx, item_id)

    assert [c["code"] for c in result["payload"]["codes"]] == ["SUP-MEETING-ROOM"]
    assert result["dropped"] == []