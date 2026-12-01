"""Shared fixtures. Default backend is an on-disk SQLite file; set SD_TEST_DB_URL
to run the very same suite against PostgreSQL 16.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sd_extract.db import Base, build_engine, build_session_factory  # noqa: E402
from sd_extract.models import SdItem  # noqa: E402
from sd_extract.service import ServiceContext  # noqa: E402
from sd_extract.stubs.gateway import GatewayStub  # noqa: E402
from sd_extract.stubs.review_queue import ReviewQueueStub  # noqa: E402
from sd_extract.stubs.taxonomy import SuggestionPoolStub, TaxonomyStub  # noqa: E402

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")

VALID_CODES = ("SUP-PRIVATE-OFFICE", "SUP-MEETING-ROOM", "DEM-EXPANSION", "DEM-BRAND-EVENT")


def _database_url(tmp_path: Path) -> str:
    override = os.getenv("SD_TEST_DB_URL", "").strip()
    if override:
        return override
    return f"sqlite:///{tmp_path / 'sd_extract.db'}"


@pytest.fixture
def engine(tmp_path):
    eng = build_engine(_database_url(tmp_path))
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture
def factory(engine):
    return build_session_factory(engine)


@pytest.fixture
def taxonomy():
    return TaxonomyStub(VALID_CODES)


@pytest.fixture
def suggestions():
    return SuggestionPoolStub()


@pytest.fixture
def review_queue():
    return ReviewQueueStub()


@pytest.fixture
def make_ctx(factory, taxonomy, suggestions, review_queue):
    """Build a ServiceContext wired to the requested gateway responses."""

    def _make(responses=None, *, min_conf: float = 0.5, gateway=None):
        gw = gateway or GatewayStub(responses or [])
        return ServiceContext(
            session_factory=factory,
            gateway=gw,
            taxonomy=taxonomy,
            suggestions=suggestions,
            review_queue=review_queue,
            min_conf=min_conf,
            prompt_version="sd-extract-prompt-v3",
            org_id=ORG_ID,
            site_id=SITE_ID,
            created_by="tester",
        )

    return _make


@pytest.fixture
def make_item(factory):
    """Persist a fictional supply/demand item and return its id."""

    def _make(body_text: str, title: str = "虚构测试条目") -> uuid.UUID:
        session = factory()
        try:
            item = SdItem(
                org_id=ORG_ID,
                site_id=SITE_ID,
                created_by="tester",
                title=title,
                body_text=body_text,
                status="draft",
            )
            session.add(item)
            session.commit()
            return item.id
        finally:
            session.close()

    return _make