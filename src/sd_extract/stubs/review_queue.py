"""S5-GW AI review queue stub: exactly one L1 record per persisted extraction."""

from __future__ import annotations

import uuid


class ReviewQueueStub:
    """In-memory L1 queue. ``l1`` is the assertion surface used by the tests."""

    def __init__(self) -> None:
        self.l1: list[dict] = []

    def enqueue_l1(
        self,
        *,
        extract_id: str,
        item_id: str,
        model_name: str,
        prompt_version: str,
        status: str = "pending",
        needs_manual_fill: bool = False,
    ) -> dict:
        record = {
            "id": str(uuid.uuid4()),
            "level": "L1",
            "status": status,
            "source": "ai_extract",
            "extract_id": extract_id,
            "item_id": item_id,
            "model_name": model_name,
            "prompt_version": prompt_version,
            "needs_manual_fill": needs_manual_fill,
        }
        self.l1.append(record)
        return record

    def count(self) -> int:
        return len(self.l1)