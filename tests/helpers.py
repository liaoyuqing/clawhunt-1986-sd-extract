"""Fictional fixtures shared by the test modules."""

from __future__ import annotations

ITEM_TEXT = (
    "虚构测试条目：北辰云枢希望入驻虹桥会员空间，需要一间独立办公室"
    "（约 60 平方米），每季度举办一次品牌活动，并使用会议室。具体金额由财务确认。"
)


def field(value, evidence, confidence=0.9):
    return {"value": value, "evidence": evidence, "confidence": confidence}


def code(value, evidence, confidence=0.9):
    return {"code": value, "evidence": evidence, "confidence": confidence}


def payload(**overrides):
    """A schema-valid payload grounded in ITEM_TEXT."""
    base = {
        "sd_type": field("供给", "入驻"),
        "title": field("独立办公室需求", "独立办公室"),
        "summary": field("需要一间独立办公室并每季度办活动", "每季度举办一次品牌活动"),
        "label_phrase": field("品牌活动", "品牌活动"),
        "amount_fen": None,
        "codes": [code("SUP-PRIVATE-OFFICE", "独立办公室")],
    }
    base.update(overrides)
    return base