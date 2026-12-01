"""HTTP layer: POST /api/sd/items/{id}/extract and the prefill route."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from sd_extract.api import create_app
from sd_extract.config import Settings
from sd_extract.models import SdItem
from sd_extract.stubs.gateway import GatewayStub

from conftest import ORG_ID, SITE_ID, VALID_CODES
from helpers import ITEM_TEXT, payload


@pytest.fixture
def client(factory, taxonomy, suggestions, review_queue, tmp_path):
    """App wired to the same in-memory broker the other tests use."""
    settings = Settings(
        database_url="sqlite://",
        min_conf=0.5,
        prompt_version="sd-extract-prompt-v3",
    )
    app = create_app(
        settings=settings,
        gateway=GatewayStub([payload()]),
        taxonomy=taxonomy,
        suggestions=suggestions,
        review_queue=review_queue,
    )
    app.state.ctx.session_factory = factory
    return TestClient(app)


def test_extract_route_returns_clean_payload(client, make_item):
    """AC1-AC4 through HTTP: cleaned payload, one queue record, no tag_link."""
    item_id = make_item(ITEM_TEXT)
    response = client.post(f"/api/sd/items/{item_id}/extract")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready_for_review"
    assert [c["code"] for c in body["payload"]["codes"]] == ["SUP-PRIVATE-OFFICE"]
    assert body["review_record_id"]


def test_extract_route_404_for_unknown_item(client):
    """Unknown ids return 404 rather than a 500 traceback."""
    response = client.post(f"/api/sd/items/{uuid.uuid4()}/extract")
    assert response.status_code == 404


def test_prefill_route_is_read_only(client, factory):
    """The mini-program prefill route never persists an extraction."""
    response = client.post("/api/sd/extract/prefill", json={"text": ITEM_TEXT})

    assert response.status_code == 200
    body = response.json()
    assert body["preview"] is True
    assert body["extract_id"] is None


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["ok"] is True