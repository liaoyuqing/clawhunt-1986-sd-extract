"""End-to-end demo on fictional data: one extraction printed as JSON.

Run with PYTHONPATH=src. It uses an in-memory SQLite database and the stubs, so
it needs no network and no PostgreSQL. Real deployments run the same pipeline
against PostgreSQL 16 through SD_DB_URL.
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sqlalchemy import func, select

from sd_extract.db import Base, build_engine, build_session_factory
from sd_extract.models import SdItem, TagLink
from sd_extract.postprocess import is_grounded, normalize_for_match
from sd_extract.review import approve_review
from sd_extract.service import ServiceContext, extract_item
from sd_extract.stubs.gateway import GatewayStub
from sd_extract.stubs.review_queue import ReviewQueueStub
from sd_extract.stubs.taxonomy import SuggestionPoolStub, TaxonomyStub

HERE = Path(__file__).resolve().parent
ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE = uuid.UUID("22222222-2222-4222-8222-222222222222")


def main() -> int:
    item = json.loads((HERE / "item-001.json").read_text(encoding="utf-8"))
    answer = json.loads((HERE / "model-answer-good.json").read_text(encoding="utf-8"))

    engine = build_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = build_session_factory(engine)

    session = factory()
    try:
        row = SdItem(
            org_id=ORG,
            site_id=SITE,
            created_by="demo",
            title=item["title"],
            body_text=item["body_text"],
        )
        session.add(row)
        session.commit()
        item_id = row.id
    finally:
        session.close()

    queue = ReviewQueueStub()
    pool = SuggestionPoolStub()
    taxonomy = TaxonomyStub(
        ("SUP-PRIVATE-OFFICE", "SUP-MEETING-ROOM", "DEM-EXPANSION", "DEM-BRAND-EVENT")
    )
    ctx = ServiceContext(
        session_factory=factory,
        gateway=GatewayStub([answer]),
        taxonomy=taxonomy,
        suggestions=pool,
        review_queue=queue,
        min_conf=0.5,
        prompt_version="sd-extract-prompt-v3",
        org_id=ORG,
        site_id=SITE,
        created_by="demo",
    )

    result = extract_item(ctx, item_id)
    print("== extract result ==")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("== suggestion pool ==")
    print(json.dumps(pool.suggestions, ensure_ascii=False, indent=2))
    print("== L1 queue ==")
    print(json.dumps(queue.l1, ensure_ascii=False, indent=2))
    print("== grounding check ==")
    print("normalize:", normalize_for_match("需要一间独立　办公室"))
    print("grounded:", is_grounded("独立办公室", item["body_text"]))

    approved = approve_review(factory, extract_id=result["extract_id"], approved_by="reviewer-demo")
    print("== approval ==")
    print(json.dumps(approved, ensure_ascii=False))

    session = factory()
    try:
        count = session.execute(select(func.count()).select_from(TagLink)).scalar_one()
    finally:
        session.close()
    print("tag_link rows after approval:", count)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())